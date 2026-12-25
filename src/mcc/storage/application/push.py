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
    CONTENT_ROOT_NOT_WRITABLE,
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
from mcc.storage.application.report import warnings
from mcc.storage.application.status import (
    CloudBackend,
    LocalFiles,
    Looked,
    Part,
    look,
    remote_state,
)
from mcc.storage.domain.compare import Base, Change, Difference, FileState
from mcc.storage.domain.exclusions import Reason, path_key, shown_path

_CONFLICTS = (Change.CONFLICT, Change.REMOTE_DUPLICATE)
# The same code of a warning as for the manifests.
WRITE_NOT_SYNCED = "WRITE_NOT_SYNCED"
_MANIFEST = "project.yaml"
_LOGS = ("events/", "spend/")
_SECRETS = (Reason.SECRET_CONTENT, Reason.SECRET_NAME)
# The `video.json` of a video with a file left out: it does not hold the rest of the project.
_WITHHELD = "withheld_reference"
# Why a file of the plan did not arrive, and what the order says about it, the worst first.
_FAILURES = (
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
    part: Part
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
        (order.part,),
        order.unit,
        cloud=cloud,
        local=local,
        remote=order.remote,
        include_raw=order.include_raw,
    )
    return _Run(order, looked, cloud, local, turn).run()


class _Run:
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
        self.withheld = sorted(e.path for e in looked.comparison.excluded if e.reason in _SECRETS)
        self.plan: list[Difference] = []
        for difference in looked.comparison.differences:
            if difference.change is not Change.PUSH:
                continue
            # An original in the cloud is never replaced (INV-4).
            if difference.remote and path_key(difference.path).startswith("library/raw/"):
                self.kept.append(difference.path)
            else:
                self.plan.append(difference)
        self.plan.sort(key=lambda d: (_rank(d.path), d.path))
        old, _ = local.base(order.unit)
        self.base = old if old is not None and old.remote == order.remote else None
        self.files = dict(self.base.files) if self.base else {}
        self.stored = dict(self.files)
        self.revision = old.revision if old else 0
        # What an earlier run was replacing stays noted until it arrives.
        self.replacing = dict(local.replacing(order.unit))
        self.synced = True

    def run(self) -> CommandResult:
        self._refuse()
        for difference in self.plan:
            if difference.path.endswith(".jsonl") and not self.local.ends_line(
                self._parts(difference.path)
            ):
                self.pending[difference.path] = "unterminated_line"
        videos = {_video(path) for path in self.withheld} - {None}
        for difference in self.plan:
            video = _video(difference.path)
            if video in videos and difference.path == f"{video}/video.json":
                self.pending[difference.path] = _WITHHELD
        if not self.order.execute:
            return self._result()
        try:
            self.local.sweep(self.order.unit)
            self._record_equal()
            self._copy()
        except (CommandError, OSError) as cause:
            error = cause if isinstance(cause, CommandError) else _not_writable()
            for difference in self.plan:
                if difference.path not in self.uploaded:
                    self.pending.setdefault(difference.path, "not_attempted")
            hint = error.hint
            for path, kept in self.kept_in.items():
                hint += f" La versión anterior de «{printable(shown_path(path))}» está en `{kept}`."
            stopped = ErrorInfo(error.code, error.message, hint, error.retryable)
            raise self._failed(stopped) from cause
        self._save()
        for reasons, failure in _FAILURES:
            if set(reasons) & set(self.pending.values()):
                raise self._failed(failure)
        return self._result()

    def _refuse(self) -> None:
        """Nothing at all is copied over a conflict or into a folder that has gone."""
        differences = self.looked.comparison.differences
        if any(d.change in _CONFLICTS for d in differences):
            raise self._blocked(
                ErrorInfo(
                    SYNC_CONFLICT,
                    "Hay conflictos entre el proyecto y la nube: no se ha copiado nada.",
                    "Míralos en `data.conflicts` o con `mcc sync status`.",
                )
            )
        if not self.looked.absent:
            return
        if self.base is not None or self.looked.base_ignored:
            raise self._blocked(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube no tiene la carpeta, y ya se había sincronizado: no se copia nada.",
                    "Revisa la cuenta y la carpeta del remoto. Si es a propósito, conecta el "
                    "proyecto a una carpeta nueva con `mcc project set-sync`.",
                )
            )
        if self.order.execute and not self.order.new_folder:
            raise self._blocked(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube aún no tiene la carpeta del proyecto: no se ha copiado nada.",
                    "Comprueba la cuenta y la carpeta, y confirma que es nueva con `--new-folder`.",
                )
            )

    def _record_equal(self) -> None:
        """What both sides have with one hash is verified, also after a run that was cut."""
        differing = {d.path for d in self.looked.comparison.differences}
        for path, state in self.looked.local.items():
            if path not in differing and self.looked.remote.get(path) == state:
                self.files[path] = state
        self._save()
        # What the cloud still has was never moved away: nothing to remember about it.
        stale = self.replacing.keys() & self.looked.remote.keys()
        if stale:
            self.replacing = {p: s for p, s in self.replacing.items() if p not in stale}
            self.local.write_replacing(self.order.unit, self.replacing)

    def _save(self) -> None:
        if self.files == self.stored:
            return
        self.revision += 1
        try:
            synced = self.local.write_base(
                self.order.unit, Base(self.order.remote, self.revision, self.files)
            )
        except OSError as error:
            raise _not_writable() from error
        self.synced = self.synced and synced
        self.stored = dict(self.files)

    def _copy(self) -> None:
        for difference in self.plan:
            path = difference.path
            if path in self.pending:
                continue
            if self._held(path):
                self.pending[path] = "held"
                continue
            reason = self._upload(difference)
            if reason:
                self.pending[path] = reason
            # A replacement whose old version cannot be found: nothing else is replaced.
            if reason == "version_not_kept":
                for other in self.plan:
                    if other.path not in self.uploaded:
                        self.pending.setdefault(other.path, "not_attempted")
                return

    def _held(self, path: str) -> bool:
        """A manifest does not travel without what it speaks of (E06-REQ-03.4, 03.5)."""
        if path == _MANIFEST:
            return any(reason != _WITHHELD for reason in self.pending.values())
        video = _video(path)
        return (
            video is not None
            and path == f"{video}/video.json"
            and any(_video(other) == video for other in self.pending)
        )

    def _upload(self, difference: Difference) -> str | None:
        """Why that file did not arrive; None if the cloud has it, verified."""
        path, expected = difference.path, difference.remote
        parts, folder = self._parts(path), self.order.part.folder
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
            now = remote_state(self.cloud, folder, path)
            if now != staged.state:
                if now != expected:
                    return "changed_remote"
                if reason := self._send(staged, path, expected):
                    return reason
        finally:
            self.local.discard(staged.source)
        self.uploaded.append(path)
        self.files[path] = staged.state
        self._save()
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
        folder, name = self.order.part.folder, path.rsplit("/", 1)[-1]
        versions = _parent(f"_versions/{self.order.run_id}/{folder}/{path}")
        if expected is not None and path in self.files:
            # Cut between the backup and the upload, its absence is ours.
            self.replacing[path] = self.files[path].sha256
            self.local.write_replacing(self.order.unit, self.replacing)
        try:
            self.cloud.upload(staged.source, folder, path, versions, replace=expected is not None)
            arrived = remote_state(self.cloud, folder, path)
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
        try:
            now = remote_state(self.cloud, self.order.part.folder, path)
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
        return (*self.order.part.local, *path.split("/"))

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
            if d.change not in (Change.PUSH, *_CONFLICTS)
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
            "not_pushed": others,
            "conflicts": conflicts,
            "excluded": [{"path": e.path, "reason": e.reason.value} for e in comparison.excluded],
            "versions": f"_versions/{self.order.run_id}"
            if self.kept_in or any(d.remote for d in self.plan)
            else None,
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = warnings(self.looked)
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
        if not self.synced:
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
        return CommandError(
            error.code,
            error.message,
            error.hint,
            retryable=error.retryable,
            details={"paths": [item["path"] for item in data["pending"]][:20]},
            data=data,
            text=self._text(),
        )


def _not_writable() -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        "No se puede escribir en `.mcc/` del almacén: la base o la copia que se va a subir.",
        "Revisa el disco, su espacio libre y los permisos, y repite la orden.",
    )


def _rank(path: str) -> int:
    """History and spend first, then the files, then each `video.json`, then the project."""
    if path == _MANIFEST:
        return 3
    if path.startswith(_LOGS):
        return 0
    return 2 if path == f"{_video(path)}/video.json" else 1


def _video(path: str) -> str | None:
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 and parts[0] == "videos" else None


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0]
