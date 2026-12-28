"""`mcc sync pull` (E06-REQ-03, 06): plan, and with `execute` copy from the cloud to here.

Only what changed there alone travels. Each file arrives in `.mcc/incoming/`, has its hash
and content checked there and only then takes its place. Before a file is replaced, its
bytes are copied to `_versions/` of the store, and it is left alone if they are not the ones
of the plan. Nothing is deleted, no original and no log of this machine is replaced, and the
cloud is only read. Where there is a doubt, nothing is copied.
"""

import re
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    MANIFEST_INVALID,
    REVISION_CONFLICT,
    SYNC_CONFLICT,
    SYNC_REMOTE_ABSENT,
    SYNC_SECRET_FOUND,
    SYNC_VERIFY_FAILED,
    WRITE_LOCKED,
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
    BaseFiles,
    Book,
    freezes,
    held,
    not_writable,
    rank,
    video_key,
    video_of,
    waiting_manifests,
    withheld_manifests,
)
from mcc.storage.application.push import Staged
from mcc.storage.application.report import render_notes, warnings
from mcc.storage.application.sensitive import changed_fields, is_watched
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
_PUBLICATION = re.compile(r"videos/[^/]+/publications/[^/]+\.json")
# How a manifest is spelled, matched against the key of a path: `Video.json` is one too.
_SHAPES = (
    re.compile(r"project\.yaml"),
    re.compile(r"videos/[^/]+/video\.json"),
    _PUBLICATION,
    re.compile(r"accounts/[^/]+/account\.yaml"),
)
# What `mcc` writes in `events/` and `spend/`; anything else there is not a log of its.
_LOG_FILE = re.compile(r"(events|spend)/[0-9]{6}([0-9]{2})?-[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.jsonl")
_DOCUMENT_LIMIT = 2 * 1024 * 1024
_LOG_LIMIT = 64 * 1024 * 1024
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
        "invalid_publication",
        ErrorInfo(
            MANIFEST_INVALID,
            "Alguna publicación de la nube no es válida: no se ha bajado.",
            "Corrige el archivo en Drive; aquí no se ha cambiado.",
        ),
    ),
    (
        "locked",
        ErrorInfo(
            WRITE_LOCKED,
            "Otra orden de esta máquina está trabajando con un vídeo: no se ha tocado.",
            "Espera a que termine y repite la orden.",
            retryable=True,
        ),
    ),
    (
        "unterminated_line",
        LINE_UNFINISHED,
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
    # A project that is brought for the first time: it has to end with its `project.yaml`.
    first: bool = False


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
    # Raises if that content is not a valid publication document.
    publication: Callable[[str, bytes], object] = lambda path, content: None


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
        # The permissions, caps, remote or accounts that this changes, by path.
        self.permissions: dict[str, list[str]] = {}
        self.locked_videos: set[str] = set()
        self.waiting: dict[str, str] = {}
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
            elif unexpected(path):
                self._conflict(difference, "unexpected_file")
            elif difference.local and own_log(path, order.host_id):
                self._conflict(difference, "own_log")
            # An original that is here is never replaced (INV-4).
            elif difference.local and path_key(path).startswith("library/raw/"):
                self.originals.append(path)
            else:
                self.plan.append(difference)
        # A video with a file in conflict waits whole (E06-REQ-04.3).
        self.conflicting = [p for c in self.conflicts for p in (c["path"], *c["spellings"])]
        aside = {video_key(p) for p in self.conflicting} - {None}
        self.set_aside = [d.path for d in self.plan if video_key(d.path) in aside]
        self.plan = [d for d in self.plan if video_key(d.path) not in aside]
        self.plan.sort(key=lambda d: (rank(d.path), d.path))
        self.book = Book(local, order.unit, order.remote)

    def run(self) -> CommandResult:
        self._refuse()
        local_only = [p for p in self.withheld if p not in self.looked.remote_secrets]
        self.pending |= withheld_manifests([d.path for d in self.plan], local_only)
        self.waiting = waiting_manifests([d.path for d in self.plan], self.conflicting)
        self.pending |= self.waiting
        # A key in a file of the cloud: the same outcome as when it is found on arrival.
        self.pending |= dict.fromkeys(self.looked.remote_secrets, "secret_content")
        if not self.order.execute:
            self._preview()
            return self._outcome()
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
        failure = next((found for reason, found in _FAILURES if reason in reasons), None)
        # With conflicts the code is theirs (E06-REQ-04.1): a key is told as a warning.
        if self.conflicts and (failure is None or failure.code == SYNC_SECRET_FOUND):
            failure = PARTLY_IN_CONFLICT
        if self.order.first and MANIFEST not in self.downloaded:
            raise self._failed(_unfinished_first(failure))
        if failure:
            raise self._failed(failure)
        return self._outcome()

    def _preview(self) -> None:
        """For a plan: the same is read into memory, and nothing is written."""
        for difference in self.plan:
            path = difference.path
            if path in self.pending or not is_watched(path):
                continue
            part, name = locate(self.order.parts, path)
            after = bytearray()
            for chunk in self.cloud.download(part.folder, name):
                after += chunk
                if len(after) > _LOG_LIMIT:
                    break
            self._note_permissions(path, self._permissions_of(difference, bytes(after)))

    def _permissions_of(self, difference: Difference, after: bytes) -> list[str]:
        path, before = difference.path, None
        if difference.local is not None:
            part, name = locate(self.order.parts, path)
            try:
                before = b"".join(self.local.read((*part.local, *name.split("/"))))
            except FileNotFoundError:
                before = None
        return changed_fields(path, before, after, self.hooks.check, self.order.host_id)

    def _note_permissions(self, path: str, fields: list[str]) -> None:
        if fields:
            self.permissions[path] = fields

    def _conflict(self, difference: Difference, change: str) -> None:
        self.conflicts.append(
            {"path": difference.path, "change": change, "spellings": list(difference.spellings)}
        )

    def _outcome(self) -> CommandResult:
        """The rest is copied, but conflicts are never a success (E06-REQ-04.1, 04.2)."""
        if self.conflicts:
            raise self._failed(PARTLY_IN_CONFLICT)
        return self._result()

    def _refuse(self) -> None:
        """Nothing at all is copied over a conflict in what rules the project, over a name
        that Drive repeats, or from a folder that has gone."""
        whole = (Change.REMOTE_DUPLICATE.value, Reason.CONFLICT_COPY.value, "own_log")
        if freezes(self.conflicting) or any(c["change"] in whole for c in self.conflicts):
            raise self._blocked(ALL_IN_CONFLICT)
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
                self.hooks.check(path, self.local.content(staged.source, _DOCUMENT_LIMIT))

    def _copy(self) -> None:
        for difference in self.plan:
            path = difference.path
            if path in self.pending:
                continue
            if video_of(path) in self.locked_videos:
                self.pending[path] = "locked"
                continue
            if held(path, self.pending, self.withheld):
                self.pending[path] = "held"
                continue
            staged = self.staged.pop(path, None) or self._download(difference)
            if isinstance(staged, str):
                self.pending[path] = staged
                continue
            try:
                fields = []
                if is_watched(path):
                    limit = _LOG_LIMIT if path.endswith(".jsonl") else _DOCUMENT_LIMIT
                    content = self.local.content(staged.source, limit)
                    fields = self._permissions_of(difference, content)
                reason = self._place(difference, staged)
                if path in self.downloaded:
                    self._note_permissions(path, fields)
                if reason:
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
            self.withheld.append(path)
        # A voice is never replaced, so an empty one would stay for good.
        elif path_key(path).startswith(VOICE_CACHE) and not staged.state.size_bytes:
            reason = "verify_failed"
        elif path.endswith(".jsonl") and not self.local.complete_lines(staged.source):
            reason = "unterminated_line"
        elif _PUBLICATION.fullmatch(path):
            try:
                content = self.local.content(staged.source, _DOCUMENT_LIMIT)
                self.hooks.publication(path, content)
            except CommandError:
                reason = "invalid_publication"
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
        try:
            with self.hooks.turn(path):
                placed = self.local.place(staged.source, parts, expected, kept)
        except CommandError as error:
            if error.code != WRITE_LOCKED:
                raise
            if folder := video_of(path):
                self.locked_videos.add(folder)
            return "locked"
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
        planned |= set(self.set_aside)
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
            "set_aside": self.set_aside,
            "not_pulled": [
                {"path": d.path, "change": d.change.value}
                for d in comparison.differences
                if d.path not in planned and d.path not in self.originals
            ],
            "conflicts": self.conflicts,
            "excluded": [{"path": e.path, "reason": e.reason.value} for e in comparison.excluded],
            "kept": self.kept_in,
            "permission_changes": [
                {"path": shown_path(path), "fields": fields}
                for path, fields in sorted(self.permissions.items())
            ],
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = warnings(self.looked)
        planned = [d.path for d in self.plan]
        travelling = [p for p in planned if p not in self.pending]
        found += render_notes(self.looked, planned, [*travelling, *self.downloaded])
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
        if self.permissions:
            found.append(
                WarningInfo(
                    "SYNC_PERMISSIONS_CHANGE",
                    "La nube cambia permisos, topes, remoto o cuentas: revisa "
                    "`data.permission_changes`. Quien pueda escribir en la carpeta de Drive "
                    "puede cambiarlos.",
                )
            )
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
        if data["set_aside"]:
            lines.append("Esperan, su vídeo tiene un conflicto:")
            lines += [f"  {printable(shown_path(path))}" for path in data["set_aside"]]
        if data["permission_changes"]:
            lines.append("Cambian permisos, topes, remoto o cuentas:")
            lines += [
                f"  {printable(c['path'])} ({', '.join(c['fields'])})"
                for c in data["permission_changes"]
            ]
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


def own_log(path: str, host_id: str | None) -> bool:
    """Whether it is a log that this machine writes on its own: it is never replaced."""
    key = path_key(path)
    return (
        host_id is not None
        and key.startswith(_OWN_LOGS)
        and key.endswith(path_key(f"-{host_id}.jsonl"))
    )


def unexpected(path: str) -> bool:
    """A file that `mcc` does not write where it matters: a log or a manifest misspelled."""
    key = path_key(path)
    if key.startswith(_OWN_LOGS):
        return _LOG_FILE.fullmatch(path) is None
    return any(shape.fullmatch(key) and not shape.fullmatch(path) for shape in _SHAPES)


def _unfinished_first(failure: ErrorInfo | None) -> ErrorInfo:
    cause = failure or ErrorInfo(
        REVISION_CONFLICT, "Algún archivo no ha llegado.", "", retryable=True
    )
    return ErrorInfo(
        cause.code,
        "La primera bajada no ha terminado: falta `project.yaml`, así que el proyecto no "
        f"existe aquí todavía. {cause.message}",
        "Repite la misma orden con `--remote` cuando esté resuelto; lo ya bajado no se pierde. "
        f"{cause.hint}".strip(),
        cause.retryable,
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
