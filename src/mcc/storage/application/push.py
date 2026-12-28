"""`mcc sync push` (E06-REQ-03, 06): plan, and with `execute` copy from here to the cloud.

Only what changed here alone travels. Before a file is replaced, the cloud is asked again for
what it has, and rclone keeps that in `_versions/`. Each file is uploaded from a copy whose
hash and content were just checked, and is written in the base only once the cloud lists it
with that hash. Every upload, also an add, says where to keep what it finds at its path.
Nothing is deleted, and no file of a project is ever written here.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    REVISION_CONFLICT,
    SYNC_CONFLICT,
    SYNC_REMOTE_ABSENT,
    SYNC_SECRET_FOUND,
    SYNC_VERIFY_FAILED,
    CommandError,
    CommandResult,
    ErrorInfo,
    WarningInfo,
    printable,
)
from mcc.storage.application.book import (
    ALL_IN_CONFLICT,
    LINE_UNFINISHED,
    MANIFEST,
    MANIFEST_WAITS,
    PARTLY_IN_CONFLICT,
    SECRETS,
    WRITE_NOT_SYNCED,
    Book,
    freezes,
    held,
    not_writable,
    rank,
    video_key,
    waiting_manifests,
    withheld_manifests,
)
from mcc.storage.application.report import left_behind, render_notes, warnings
from mcc.storage.application.status import (
    CloudBackend,
    LocalFiles,
    Looked,
    Part,
    locate,
    look,
    remote_state,
)
from mcc.storage.domain.compare import Base, Change, Difference, FileState
from mcc.storage.domain.exclusions import VOICE_CACHE, path_key, shown_path

_CONFLICTS = (Change.CONFLICT, Change.REMOTE_DUPLICATE)
# Why a file of the plan did not arrive, and what the order says about it, the worst first.
FAILURES = (
    (
        ("verify_failed", "version_not_kept"),
        ErrorInfo(
            SYNC_VERIFY_FAILED,
            "La nube no tiene lo que se esperaba después de subir. No se da por bueno.",
            "Míralo con `mcc sync status`; lo que había antes está en `_versions/`.",
        ),
    ),
    (
        ("cloud_conflict",),
        ErrorInfo(
            SYNC_CONFLICT,
            "En la nube había otro archivo donde se iba a subir: es un conflicto.",
            "Nada se ha perdido: está en su sitio o donde diga `kept_in`. Compáralos antes de "
            "seguir.",
        ),
    ),
    (
        ("changed_local", "changed_remote"),
        ErrorInfo(
            REVISION_CONFLICT,
            "Algún archivo ha cambiado después del plan y se ha dejado como estaba.",
            "Espera a que termine lo que lo está escribiendo y repite la orden.",
            retryable=True,
        ),
    ),
    (
        ("unterminated_line",),
        LINE_UNFINISHED,
    ),
    (
        ("secret_content",),
        ErrorInfo(
            SYNC_SECRET_FOUND,
            "Algún archivo que se iba a subir contiene algo con forma de clave: no se ha subido.",
            "Quita la clave del archivo, cámbiala en su servicio y repite la orden.",
        ),
    ),
)


@dataclass(frozen=True)
class Staged:
    """A copy of a local file, set apart to be uploaded."""

    source: str
    state: FileState
    # Whether there is a key in it.
    secret: bool


class Outbox(LocalFiles, Protocol):
    """What `push` writes on this machine: only under `.mcc/` of the store."""

    def stage(self, parts: tuple[str, ...], path: str, unit: str) -> Staged:
        """A new copy of that file, hashed and searched for keys. `OSError` if it cannot."""
        ...

    def discard(self, source: str) -> None: ...

    def sweep(self, unit: str) -> None:
        """Removes the copies that cut runs left; only with the push lock of that unit."""
        ...

    def state(self, parts: tuple[str, ...]) -> FileState | None: ...

    def ends_line(self, parts: tuple[str, ...]) -> bool: ...

    def write_base(self, unit: str, base: Base) -> bool:
        """Replaces it whole; False if it could not be secured on disk."""
        ...

    def write_replacing(self, unit: str, replacing: dict[str, str]) -> None:
        """Notes the files that are about to be replaced, with the hash of what they had."""
        ...


@dataclass(frozen=True)
class Order:
    unit: str
    # One folder for a project; `accounts/` and `shared/` for what is common.
    parts: tuple[Part, ...]
    remote: str
    include_raw: bool
    execute: bool
    new_folder: bool
    # `<yyyymmddThhmmssZ>-<request_id>`, the folder of `_versions/` for this run.
    run_id: str


def push(
    order: Order,
    cloud: CloudBackend,
    local: Outbox,
    turn: Callable[[], AbstractContextManager[None]],
) -> CommandResult:
    """`turn` holds back, on this machine, whatever writes in the project. The caller has
    already checked the type of the remote."""
    looked = look(
        order.parts,
        order.unit,
        cloud=cloud,
        local=local,
        remote=order.remote,
        include_raw=order.include_raw,
    )
    return Run(order, looked, cloud, local, turn).run()


class Run:
    """One `push`. `restore` uploads each of its files through `upload`, as `push` does."""

    def __init__(
        self,
        order: Order,
        looked: Looked,
        cloud: CloudBackend,
        local: Outbox,
        turn: Callable[[], AbstractContextManager[None]],
    ) -> None:
        self.order, self.looked = order, looked
        self.cloud, self.local, self.turn = cloud, local, turn
        self.pending: dict[str, str] = {}
        self.uploaded: list[str] = []
        self.kept: list[str] = []
        # Where other bytes are kept, by path; and whether the cloud changed without a success.
        self.kept_in: dict[str, str] = {}
        self.altered = False
        self.withheld = sorted(e.path for e in looked.comparison.excluded if e.reason in SECRETS)
        self.plan: list[Difference] = []
        self.waiting: dict[str, str] = {}
        self.conflicts = [d for d in looked.comparison.differences if d.change in _CONFLICTS]
        # A video with a file in conflict waits whole (E06-REQ-04.3).
        self.conflicting = [p for d in self.conflicts for p in (d.path, *d.spellings)]
        aside = {video_key(p) for p in self.conflicting} - {None}
        self.set_aside: list[str] = []
        for difference in looked.comparison.differences:
            # A paid voice is copied back also if it was deleted (E06-REQ-03.16).
            restored = (
                difference.change is Change.DELETED_REMOTE
                and path_key(difference.path).startswith(VOICE_CACHE)
                and difference.local is not None
            )
            if difference.change is not Change.PUSH and not restored:
                continue
            # An original in the cloud is never replaced (INV-4).
            if difference.remote and path_key(difference.path).startswith("library/raw/"):
                self.kept.append(difference.path)
            elif video_key(difference.path) in aside:
                self.set_aside.append(difference.path)
            else:
                self.plan.append(difference)
        self.plan.sort(key=lambda d: (rank(d.path), d.path))
        self.book = Book(local, order.unit, order.remote)
        # What an earlier run was replacing stays noted until it arrives.
        self.replacing = dict(local.replacing(order.unit))

    def run(self) -> CommandResult:
        self._refuse()
        for difference in self.plan:
            if difference.path.endswith(".jsonl") and not self.local.ends_line(
                self._parts(difference.path)
            ):
                self.pending[difference.path] = "unterminated_line"
        self.pending |= withheld_manifests([d.path for d in self.plan], self.withheld)
        self.waiting = waiting_manifests([d.path for d in self.plan], self.conflicting)
        self.pending |= self.waiting
        if not self.order.execute:
            return self._outcome()
        try:
            self.local.sweep(self.order.unit)
            self._record_equal()
            self._copy()
        except (CommandError, OSError) as cause:
            error = cause if isinstance(cause, CommandError) else not_writable()
            for difference in self.plan:
                if difference.path not in self.uploaded:
                    self.pending.setdefault(difference.path, "not_attempted")
            hint = error.hint
            for path, kept in self.kept_in.items():
                hint += f" La versión anterior de «{printable(shown_path(path))}» está en `{kept}`."
            stopped = ErrorInfo(error.code, error.message, hint, error.retryable)
            raise self._failed(stopped) from cause
        self.book.save()
        for reasons, failure in FAILURES:
            # With conflicts the code is theirs (E06-REQ-04.1): the key is told as a warning.
            if self.conflicts and failure.code == SYNC_SECRET_FOUND:
                continue
            if set(reasons) & set(self.pending.values()):
                raise self._failed(failure)
        return self._outcome()

    def _outcome(self) -> CommandResult:
        """The rest is copied, but conflicts are never a success (E06-REQ-04.1, 04.2)."""
        if self.conflicts:
            raise self._failed(PARTLY_IN_CONFLICT)
        return self._result()

    def _refuse(self) -> None:
        """Nothing at all is copied over a conflict in what rules the project, over a name
        that Drive repeats, or into a folder that has gone."""
        if freezes(self.conflicting) or any(
            d.change is Change.REMOTE_DUPLICATE for d in self.conflicts
        ):
            raise self._blocked(ALL_IN_CONFLICT)
        if not self.looked.absent:
            return
        if self.book.gone(self.order.parts, self.looked):
            raise self._blocked(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube no tiene la carpeta, y ya se había sincronizado: no se copia nada.",
                    "Revisa la cuenta y la carpeta del remoto. Si es a propósito, conecta el "
                    "proyecto a una carpeta nueva con `mcc project set-sync`.",
                )
            )
        absent = tuple(p.prefix for p in self.order.parts if p.folder in self.looked.absent)
        # A project's folder is confirmed even with nothing to put in it.
        needed = len(self.order.parts) == 1 or any(d.path.startswith(absent) for d in self.plan)
        if needed and self.order.execute and not self.order.new_folder:
            raise self._blocked(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube aún no tiene la carpeta del proyecto: no se ha copiado nada.",
                    "Comprueba la cuenta y la carpeta, y confirma que es nueva con `--new-folder`.",
                )
            )

    def _record_equal(self) -> None:
        self.book.record_equal(self.looked)
        # What the cloud still has was never moved away: nothing to remember about it.
        stale = self.replacing.keys() & self.looked.remote.keys()
        if stale:
            self.replacing = {p: s for p, s in self.replacing.items() if p not in stale}
            self.local.write_replacing(self.order.unit, self.replacing)

    def _copy(self) -> None:
        for difference in self.plan:
            path = difference.path
            if path in self.pending:
                continue
            if held(path, self.pending, self.withheld):
                self.pending[path] = "held"
                continue
            reason = self.upload(difference)
            if reason:
                self.pending[path] = reason
            # A replacement whose old version cannot be found: nothing else is replaced.
            if reason == "version_not_kept":
                for other in self.plan:
                    if other.path not in self.uploaded:
                        self.pending.setdefault(other.path, "not_attempted")
                return

    def upload(self, difference: Difference) -> str | None:
        """Why that file did not arrive; None if the cloud has it, verified."""
        path, expected = difference.path, difference.remote
        parts = self._parts(path)
        part, name = locate(self.order.parts, path)
        folder = part.folder
        # Only what is rewritten or added to in place needs the turn: a render may take long.
        written = path.endswith((".yaml", ".yml", ".json", ".jsonl"))
        try:
            with self.turn() if written else nullcontext():
                staged = self.local.stage(parts, path, self.order.unit)
        except FileNotFoundError:
            return "changed_local"
        try:
            if staged.secret:
                return "secret_content"
            if staged.state != difference.local:
                return "changed_local"
            now = remote_state(self.cloud, folder, name)
            if now != staged.state:
                if now != expected:
                    return "changed_remote"
                if reason := self._send(staged, path, expected):
                    return reason
        finally:
            self.local.discard(staged.source)
        self.uploaded.append(path)
        self.book.files[path] = staged.state
        self.book.save()
        if self.replacing.pop(path, None) is not None:
            self.local.write_replacing(self.order.unit, self.replacing)
        # A log may have grown meanwhile; that travels the next time.
        if not path.endswith(".jsonl") and self.local.state(parts) != staged.state:
            return "changed_local"
        return None

    def _send(self, staged: Staged, path: str, expected: FileState | None) -> str | None:
        """Upload, and look at what the cloud has at the path and what it moved away.

        Also an add says where to keep what it may find: `--immutable` alone is not trusted.
        """
        part, inside = locate(self.order.parts, path)
        folder, name = part.folder, path.rsplit("/", 1)[-1]
        versions = _parent(f"_versions/{self.order.run_id}/{folder}/{inside}")
        if expected is not None and path in self.book.files:
            # Cut between the backup and the upload, its absence is ours.
            self.replacing[path] = self.book.files[path].sha256
            self.local.write_replacing(self.order.unit, self.replacing)
        try:
            add = expected is None
            self.cloud.upload(staged.source, folder, inside, versions, replace=not add)
            arrived = remote_state(self.cloud, folder, inside)
            kept = remote_state(self.cloud, versions, name)
        except CommandError:
            if self._after_failure(staged, path, versions, expected):
                return "cloud_conflict"
            raise
        if kept not in (None, expected, staged.state):
            reason = "cloud_conflict"
        elif arrived != staged.state:
            reason = "verify_failed"
        elif expected is not None and kept is None:
            reason = "version_not_kept"
        else:
            return None
        self.altered = True
        if kept is not None:
            self.kept_in[path] = f"{versions}/{name}"
        return reason

    def _after_failure(
        self, staged: Staged, path: str, versions: str, expected: FileState | None
    ) -> bool:
        """Notes what a failed upload did to the cloud. True if it failed because someone
        else's file is there, untouched; otherwise the failure is to be told as it is."""
        name = path.rsplit("/", 1)[-1]
        part, inside = locate(self.order.parts, path)
        try:
            now = remote_state(self.cloud, part.folder, inside)
            kept = remote_state(self.cloud, versions, name)
        except CommandError:
            # It cannot be told: it is taken to have changed.
            self.pending[path] = "attempted_failed"
            self.altered = True
            if expected is not None:
                self.kept_in[path] = f"{versions}/{name}"
            return False
        if kept is None and now not in (None, expected, staged.state):
            return True
        self.pending[path] = "attempted_failed"
        self.altered = self.altered or kept is not None or now != expected
        if kept is not None:
            self.kept_in[path] = f"{versions}/{name}"
        return False

    def _parts(self, path: str) -> tuple[str, ...]:
        part, name = locate(self.order.parts, path)
        return (*part.local, *name.split("/"))

    def _data(self) -> dict[str, Any]:
        comparison = self.looked.comparison
        files = [
            {
                "path": d.path,
                "action": "add" if d.remote is None else "replace",
                "size_bytes": d.local.size_bytes if d.local else 0,
            }
            for d in self.plan
        ]
        conflicts = [
            {"path": d.path, "change": d.change.value, "spellings": list(d.spellings)}
            for d in comparison.differences
            if d.change in _CONFLICTS
        ]
        others = [
            {"path": d.path, "change": d.change.value}
            for d in comparison.differences
            if d not in self.plan and d.change not in (Change.PUSH, *_CONFLICTS)
        ]
        return {
            "configured": True,
            "unit": self.order.unit,
            "changed": bool(self.uploaded) or self.altered,
            "plan": {
                "files": files,
                "total_bytes": sum(d.local.size_bytes for d in self.plan if d.local),
            },
            "uploaded": self.uploaded,
            "pending": [
                {"path": p, "reason": r}
                | ({"kept_in": self.kept_in[p]} if p in self.kept_in else {})
                for p, r in sorted(self.pending.items())
            ],
            "withheld": [shown_path(path) for path in self.withheld],
            "kept_originals": self.kept,
            "set_aside": self.set_aside,
            "not_pushed": others,
            "conflicts": conflicts,
            "excluded": [{"path": e.path, "reason": e.reason.value} for e in comparison.excluded],
            "versions": f"_versions/{self.order.run_id}"
            if self.kept_in or any(d.remote for d in self.plan)
            else None,
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = warnings(self.looked)
        found += left_behind(self.looked)
        planned = [d.path for d in self.plan]
        travelling = [p for p in planned if p not in self.pending]
        found += render_notes(self.looked, planned, [*travelling, *self.uploaded])
        if self.waiting and self.pending.get(MANIFEST) == "held":
            found.append(MANIFEST_WAITS)
        if self.conflicts and "secret_content" in self.pending.values():
            found.append(
                WarningInfo(
                    "SYNC_SECRET_FOUND",
                    "Además de los conflictos, algún archivo contiene algo con forma de clave: "
                    "no se ha copiado. Quita la clave y cámbiala en su servicio.",
                )
            )
        if "unterminated_line" in self.pending.values():
            found.append(
                WarningInfo(
                    "SYNC_LINE_PENDING",
                    "Hay registros que no acaban en fin de línea: no se suben, ni los "
                    "manifiestos que dependen de ellos, hasta que estén enteros.",
                )
            )
        if self.withheld:
            found.append(
                WarningInfo(
                    "SYNC_FILE_WITHHELD",
                    "Hay archivos que no viajan porque parecen llevar una clave (`data.withheld`), "
                    "ni el `video.json` de sus vídeos.",
                )
            )
        if self.kept:
            found.append(
                WarningInfo(
                    "ORIGINAL_NOT_REPLACED",
                    "Hay originales distintos de los de la nube: nunca se reemplazan.",
                )
            )
        if not self.book.synced:
            found.append(
                WarningInfo(
                    WRITE_NOT_SYNCED,
                    "La base está escrita, pero no se ha podido asegurar en disco.",
                )
            )
        return tuple(found)

    def _text(self) -> str:
        data = self._data()
        files, total = data["plan"]["files"], data["plan"]["total_bytes"]
        lines = []
        if not files:
            lines.append("No hay nada que subir.")
        else:
            verb = "Plan (no se copia nada sin `--execute`)"
            if self.order.execute:
                verb = f"Subidos {len(self.uploaded)} de {len(files)}"
            lines.append(f"{verb}: {len(files)} archivos, {total} bytes.")
        lines += [
            f"  {f['action']} {printable(f['path'])} ({f['size_bytes']} bytes)" for f in files
        ]
        for title, key, field in (
            ("Sin subir", "pending", "reason"),
            ("Conflictos", "conflicts", "change"),
            ("No son de `push`", "not_pushed", "change"),
        ):
            if data[key]:
                lines.append(f"{title}:")
                for item in data[key]:
                    kept = item.get("kept_in")
                    where = f", guardado en {printable(shown_path(kept))}" if kept else ""
                    lines.append(f"  {printable(shown_path(item['path']))} ({item[field]}{where})")
        if data["set_aside"]:
            lines.append("Esperan, su vídeo tiene un conflicto:")
            lines += [f"  {printable(shown_path(path))}" for path in data["set_aside"]]
        if data["withheld"]:
            lines.append("No viajan, parecen llevar una clave:")
            lines += [f"  {printable(path)}" for path in data["withheld"]]
        return "\n".join(lines)

    def _result(self) -> CommandResult:
        return CommandResult(
            data=self._data(),
            text=self._text(),
            warnings=self._warnings(),
            executed=self.order.execute,
        )

    def _blocked(self, error: ErrorInfo) -> CommandError:
        self.pending = {d.path: "not_attempted" for d in self.plan}
        return self._failed(error)

    def _failed(self, error: ErrorInfo) -> CommandError:
        data = self._data()
        data["warnings"] = [{"code": w.code, "message": w.message} for w in self._warnings()]
        paths = [item["path"] for item in (*data["pending"], *data["conflicts"])]
        return CommandError(
            error.code,
            error.message,
            error.hint,
            retryable=error.retryable,
            details={"paths": paths[:20]},
            data=data,
            text=self._text(),
        )


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0]
