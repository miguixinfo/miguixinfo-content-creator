"""`mcc sync pull` (E06-REQ-03, 06): plan, and with `execute` copy from the cloud to here.

Only what changed there alone travels. Each file arrives in `.mcc/incoming/`, has its hash
and content checked there and only then takes its place. Before a file is replaced, its
bytes are copied to `_versions/` of the store, and it is left alone if they are not the ones
of the plan. Nothing is deleted, no original and no log of this machine is replaced, and the
cloud is only read. Where there is a doubt, nothing is copied.
"""

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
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
    MANIFEST,
    SECRETS,
    WRITE_NOT_SYNCED,
    BaseFiles,
    Book,
    held,
    not_writable,
    rank,
    withheld_manifests,
)
from mcc.storage.application.push import Staged
from mcc.storage.application.report import warnings
from mcc.storage.application.status import (
    CloudBackend,
    LocalFiles,
    Looked,
    Part,
    locate,
    look,
    remote_state,
)
from mcc.storage.domain.compare import Change, Difference, FileState
from mcc.storage.domain.exclusions import VOICE_CACHE, Reason, path_key, shown_path

# The files whose schema is checked before anything is copied (E06-REQ-03.9).
_MANIFESTS = ("project.yaml", "video.json", "account.yaml")
# The logs that each machine writes on its own, named `<date>-<host_id>.jsonl`.
_OWN_LOGS = ("events/", "spend/")
_FAILURES = (
    (
        "in_the_way",
        ErrorInfo(
            SYNC_CONFLICT,
            "En el almacén hay un enlace o un nombre casi igual donde iba un archivo.",
            "Míralo y quítalo de en medio; nada se ha cambiado ahí.",
        ),
    ),
    (
        "verify_failed",
        ErrorInfo(
            SYNC_VERIFY_FAILED,
            "Lo que ha llegado de la nube no es lo que ella dice tener. No se da por bueno.",
            "Repite la orden; si sigue igual, mira el archivo en Drive.",
        ),
    ),
    (
        "changed",
        ErrorInfo(
            REVISION_CONFLICT,
            "Algún archivo ha cambiado después del plan y se ha dejado como estaba.",
            "Espera a que termine lo que lo está escribiendo y repite la orden.",
            retryable=True,
        ),
    ),
    (
        "secret_content",
        ErrorInfo(
            SYNC_SECRET_FOUND,
            "Algún archivo de la nube contiene algo con forma de clave: no se ha bajado.",
            "Quita la clave del archivo en Drive, cámbiala en su servicio y repite la orden.",
        ),
    ),
)


@dataclass(frozen=True)
class Placed:
    """Whether a file took its place."""

    # Why not; None if it did.
    refusal: str | None = None
    # False if it is there but its folder could not be secured on disk.
    synced: bool = True


class Inbox(LocalFiles, BaseFiles, Protocol):
    """What `pull` writes on this machine."""

    def receive(self, unit: str, path: str, chunks: Iterable[bytes], limit: int) -> Staged:
        """A new file in `.mcc/incoming/` with what arrives, hashed and searched for keys;
        no more than one piece past `limit` is kept."""
        ...

    def content(self, source: str, limit: int) -> bytes: ...

    def complete_lines(self, source: str) -> bool: ...

    def continues(self, source: str, previous: FileState) -> bool:
        """Whether what arrived begins with all the bytes of `previous`."""
        ...

    def place(
        self,
        source: str,
        parts: tuple[str, ...],
        expected: FileState | None,
        kept: tuple[str, ...],
    ) -> Placed:
        """Put it at `parts` whole, only if what is there is still `expected` (None: nothing),
        following no link. What is replaced is first copied to `kept`."""
        ...

    def discard(self, source: str) -> None: ...

    def sweep(self, unit: str, folder: str) -> None: ...

    def state(self, parts: tuple[str, ...]) -> FileState | None: ...


@dataclass(frozen=True)
class PullOrder:
    unit: str
    parts: tuple[Part, ...]
    remote: str
    include_raw: bool
    execute: bool
    # The identifier of this machine; None if it has never written anything.
    host_id: str | None
    # `<yyyymmddThhmmssZ>-<request_id>`, the folder of `_versions/` for this run.
    run_id: str


@dataclass(frozen=True)
class Hooks:
    """What the modules below `mcc.storage` do for a pull."""

    # The turn of whoever writes that path, held while it is put in place.
    turn: Callable[[str], AbstractContextManager[None]]
    # Raises if that content is not a valid manifest for that path.
    check: Callable[[str, bytes], object]
    # Before the first file is placed.
    prepare: Callable[[], None]
    # What was placed, to be noted in the history.
    record: Callable[[list[str]], tuple[WarningInfo, ...]]


def pull(order: PullOrder, cloud: CloudBackend, local: Inbox, hooks: Hooks) -> CommandResult:
    """The caller has already checked the type of the remote."""
    looked = look(
        order.parts,
        order.unit,
        cloud=cloud,
        local=local,
        remote=order.remote,
        include_raw=order.include_raw,
    )
    return _Run(order, looked, cloud, local, hooks).run()


class _Run:
    def __init__(
        self, order: PullOrder, looked: Looked, cloud: CloudBackend, local: Inbox, hooks: Hooks
    ) -> None:
        self.order, self.looked = order, looked
        self.cloud, self.local, self.hooks = cloud, local, hooks
        self.pending: dict[str, str] = {}
        self.downloaded: list[str] = []
        # The files that were replaced, with where their previous bytes are kept.
        self.kept_in: dict[str, str] = {}
        self.originals: list[str] = []
        self.staged: dict[str, Staged] = {}
        self.history: tuple[WarningInfo, ...] = ()
        self.synced = True
        comparison = looked.comparison
        self.withheld = sorted(e.path for e in comparison.excluded if e.reason in SECRETS)
        self.plan: list[Difference] = []
        self.conflicts: list[dict[str, Any]] = [
            {"path": e.path, "change": e.reason.value, "spellings": []}
            for e in comparison.excluded
            if e.reason is Reason.CONFLICT_COPY
        ]
        for difference in comparison.differences:
            path, change = difference.path, difference.change
            # A paid voice is copied back also if it was deleted (E06-REQ-03.16).
            restored = (
                change is Change.DELETED_LOCAL
                and path_key(path).startswith(VOICE_CACHE)
                and difference.remote is not None
            )
            if change in (Change.CONFLICT, Change.REMOTE_DUPLICATE):
                self._conflict(difference, change.value)
            elif change is not Change.PULL and not restored:
                continue
            elif difference.local and self._own_log(path):
                self._conflict(difference, "own_log")
            # An original that is here is never replaced (INV-4).
            elif difference.local and path_key(path).startswith("library/raw/"):
                self.originals.append(path)
            else:
                self.plan.append(difference)
        self.plan.sort(key=lambda d: (rank(d.path), d.path))
        self.book = Book(local, order.unit, order.remote)

    def run(self) -> CommandResult:
        self._refuse()
        self.pending |= withheld_manifests([d.path for d in self.plan], self.withheld)
        if not self.order.execute:
            return self._result()
        try:
            self.local.sweep(self.order.unit, "incoming")
            self._check_manifests()
            if self.plan:
                self.hooks.prepare()
            self.book.record_equal(self.looked)
            self._copy()
        except (CommandError, OSError) as cause:
            error = cause if isinstance(cause, CommandError) else not_writable()
            for difference in self.plan:
                if difference.path not in self.downloaded:
                    self.pending.setdefault(difference.path, "not_attempted")
            self._note()
            stopped = ErrorInfo(error.code, error.message, error.hint, error.retryable)
            raise self._failed(stopped) from cause
        finally:
            for staged in self.staged.values():
                self.local.discard(staged.source)
        self._note()
        reasons = {_kind(reason) for reason in self.pending.values()}
        for reason, failure in _FAILURES:
            if reason in reasons:
                raise self._failed(failure)
        return self._result()

    def _conflict(self, difference: Difference, change: str) -> None:
        self.conflicts.append(
            {"path": difference.path, "change": change, "spellings": list(difference.spellings)}
        )

    def _own_log(self, path: str) -> bool:
        key, host = path_key(path), self.order.host_id
        return (
            host is not None
            and key.startswith(_OWN_LOGS)
            and key.endswith(path_key(f"-{host}.jsonl"))
        )

    def _refuse(self) -> None:
        """Nothing at all is copied over a conflict or from a folder that has gone."""
        if self.conflicts:
            raise self._blocked(
                ErrorInfo(
                    SYNC_CONFLICT,
                    "Hay conflictos entre el proyecto y la nube: no se ha copiado nada.",
                    "Míralos en `data.conflicts` o con `mcc sync status`.",
                )
            )
        if not self.looked.absent:
            return
        # A project has nothing to bring from a folder that is not there.
        nothing = self.order.execute and len(self.order.parts) == 1
        if nothing or self.book.gone(self.order.parts, self.looked):
            raise self._blocked(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube no tiene la carpeta: no se copia nada.",
                    "Revisa la cuenta y la carpeta del remoto.",
                )
            )

    def _check_manifests(self) -> None:
        """Every manifest is downloaded and checked before the first file is placed."""
        for difference in self.plan:
            path = difference.path
            if path.rsplit("/", 1)[-1] in _MANIFESTS and path not in self.pending:
                staged = self._download(difference)
                if isinstance(staged, str):
                    self.pending[path] = staged
                    continue
                self.staged[path] = staged
                self.hooks.check(path, self.local.content(staged.source, 2 * 1024 * 1024))

    def _copy(self) -> None:
        for difference in self.plan:
            path = difference.path
            if path in self.pending:
                continue
            if held(path, self.pending):
                self.pending[path] = "held"
                continue
            staged = self.staged.pop(path, None) or self._download(difference)
            if isinstance(staged, str):
                self.pending[path] = staged
                continue
            try:
                if reason := self._place(difference, staged):
                    self.pending[path] = reason
            finally:
                self.local.discard(staged.source)

    def _download(self, difference: Difference) -> Staged | str:
        """The checked copy of that file, or why it cannot be trusted."""
        path, expected = difference.path, difference.remote
        assert expected is not None  # only what the cloud has is in the plan
        part, name = locate(self.order.parts, path)
        chunks = self.cloud.download(part.folder, name)
        staged = self.local.receive(self.order.unit, path, chunks, expected.size_bytes)
        reason = None
        if staged.state != expected:
            now = remote_state(self.cloud, part.folder, name)
            reason = "verify_failed" if now == expected else "changed_remote"
        elif staged.secret:
            reason = "secret_content"
        elif path.endswith(".jsonl") and not self.local.complete_lines(staged.source):
            reason = "unterminated_line"
        if reason is None:
            return staged
        self.local.discard(staged.source)
        return reason

    def _place(self, difference: Difference, staged: Staged) -> str | None:
        path, expected = difference.path, difference.local
        part, name = locate(self.order.parts, path)
        parts = (*part.local, *name.split("/"))
        kept = ("_versions", self.order.run_id, *parts)
        if remote_state(self.cloud, part.folder, name) != staged.state:
            return "changed_remote"
        # A log is replaced only by its own continuation (E06-REQ-03.12).
        if (
            expected is not None
            and path.endswith(".jsonl")
            and not self.local.continues(staged.source, expected)
        ):
            return "changed_remote"
        with self.hooks.turn(path):
            placed = self.local.place(staged.source, parts, expected, kept)
        if placed.refusal:
            return placed.refusal
        self.downloaded.append(path)
        if expected is not None:
            self.kept_in[path] = "/".join(kept)
        if self.local.state(parts) != staged.state:
            return "changed_local"
        # What is not secured on disk is not remembered: the next look sees it again.
        if placed.synced:
            self.book.files[path] = staged.state
            self.book.save()
        else:
            self.synced = False
        return None

    def _note(self) -> None:
        # Logs alone are not noted: two machines would pass each other notes for ever.
        if any(not path.endswith(".jsonl") for path in self.downloaded):
            self.history = self.hooks.record(self.downloaded)

    def _data(self) -> dict[str, Any]:
        comparison = self.looked.comparison
        planned = {d.path for d in self.plan} | {c["path"] for c in self.conflicts}
        return {
            "configured": True,
            "unit": self.order.unit,
            "changed": bool(self.downloaded),
            "plan": {
                "files": [
                    {
                        "path": d.path,
                        "action": "add" if d.local is None else "replace",
                        "size_bytes": d.remote.size_bytes if d.remote else 0,
                    }
                    for d in self.plan
                ],
                "total_bytes": sum(d.remote.size_bytes for d in self.plan if d.remote),
            },
            "downloaded": self.downloaded,
            "pending": [{"path": p, "reason": r} for p, r in sorted(self.pending.items())],
            "withheld": [shown_path(path) for path in self.withheld],
            "kept_originals": self.originals,
            "not_pulled": [
                {"path": d.path, "change": d.change.value}
                for d in comparison.differences
                if d.path not in planned and d.path not in self.originals
            ],
            "conflicts": self.conflicts,
            "excluded": [{"path": e.path, "reason": e.reason.value} for e in comparison.excluded],
            "kept": self.kept_in,
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = warnings(self.looked)
        if "unterminated_line" in self.pending.values():
            found.append(
                WarningInfo(
                    "SYNC_LINE_PENDING",
                    "Hay registros en la nube que no acaban en fin de línea: no se bajan, ni "
                    "los manifiestos que dependen de ellos, hasta que estén enteros.",
                )
            )
        if self.withheld or "secret_content" in self.pending.values():
            found.append(
                WarningInfo(
                    "SYNC_FILE_WITHHELD",
                    "Hay archivos que no viajan porque parecen llevar una clave, ni el "
                    "`video.json` de sus vídeos.",
                )
            )
        if self.originals:
            found.append(
                WarningInfo(
                    "ORIGINAL_NOT_REPLACED",
                    "Hay originales distintos de los de la nube: nunca se reemplazan.",
                )
            )
        if not (self.synced and self.book.synced):
            found.append(
                WarningInfo(
                    WRITE_NOT_SYNCED,
                    "Hay archivos escritos que no se han podido asegurar en disco.",
                )
            )
        return (*found, *self.history)

    def _text(self) -> str:
        data = self._data()
        files, total = data["plan"]["files"], data["plan"]["total_bytes"]
        if not files:
            lines = ["No hay nada que bajar."]
        else:
            verb = "Plan (no se copia nada sin `--execute`)"
            if self.order.execute:
                verb = f"Bajados {len(self.downloaded)} de {len(files)}"
            lines = [f"{verb}: {len(files)} archivos, {total} bytes."]
        lines += [
            f"  {f['action']} {printable(f['path'])} ({f['size_bytes']} bytes)" for f in files
        ]
        for title, key, field in (
            ("Sin bajar", "pending", "reason"),
            ("Conflictos", "conflicts", "change"),
            ("No son de `pull`", "not_pulled", "change"),
        ):
            if data[key]:
                lines.append(f"{title}:")
                lines += [f"  {printable(shown_path(i['path']))} ({i[field]})" for i in data[key]]
        if self.kept_in:
            lines.append(f"Las versiones anteriores están en `_versions/{self.order.run_id}`.")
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
        paths = [item["path"] for item in (*data["pending"], *self.conflicts)]
        return CommandError(
            error.code,
            error.message,
            error.hint,
            retryable=error.retryable,
            details={"paths": paths[:20]},
            data=data,
            text=self._text(),
        )


def _kind(reason: str) -> str:
    """The failure that a reason of `pending` is, if any."""
    if reason.startswith("changed_"):
        return "changed"
    return "in_the_way" if reason in ("name_clash", "linked_path") else reason


def cloud_manifest(cloud: CloudBackend, part: Part, limit: int = 2 * 1024 * 1024) -> bytes:
    """The `project.yaml` of the cloud, in memory: a first pull reads it before anything."""
    if remote_state(cloud, part.folder, MANIFEST) is None:
        raise CommandError(
            SYNC_REMOTE_ABSENT,
            "La nube no tiene un proyecto en esa carpeta: no se crea nada.",
            "Comprueba el remoto, la carpeta y el identificador del proyecto.",
        )
    content = bytearray()
    for chunk in cloud.download(part.folder, MANIFEST):
        content += chunk
        if len(content) > limit:
            break
    return bytes(content)
