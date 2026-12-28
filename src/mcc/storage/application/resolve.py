"""`mcc sync resolve` (E06-REQ-04.6 to 04.14): see both versions, and keep the chosen one.

Nothing is chosen here: without `--keep` only the two versions are shown. What is applied is
what was seen (`--plan`), both sides are looked at again just before, and the discarded bytes
are in the `_versions/` of their side before the chosen ones take their place. Logs, paid
voices and originals are never resolved, and nothing is deleted. What is applied is noted
under `.mcc/` first: cut short, it can only be finished with the same side. A plan writes only
the copies of the cloud under `MCC_SCRATCH_DIR/sync/`.
"""

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    AUTHORIZATION_REQUIRED,
    PATH_OUTSIDE_PROJECT,
    RESOLVE_REFUSED,
    REVISION_CONFLICT,
    SYNC_REMOTE_ABSENT,
    SYNC_SECRET_FOUND,
    SYNC_VERIFY_FAILED,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
    printable,
)
from mcc.storage.application.book import (
    MANIFEST,
    SECRETS,
    WRITE_NOT_SYNCED,
    Book,
    is_manifest,
    not_writable,
    rank,
    video_key,
)
from mcc.storage.application.book import video_of as folder_of
from mcc.storage.application.pull import Inbox, own_log, unexpected
from mcc.storage.application.push import Outbox, Staged
from mcc.storage.application.report import render_notes
from mcc.storage.application.status import (
    CloudBackend,
    Looked,
    Part,
    locate,
    look,
    remote_state,
)
from mcc.storage.domain.choice import (
    differing_fields,
    missing_lines,
    permits_more,
    revives,
    schedules_more,
    sends,
)
from mcc.storage.domain.compare import Change, Difference, FileState
from mcc.storage.domain.exclusions import VOICE_CACHE, Reason, path_key, shown_path

_LIMIT = 64 * 1024 * 1024
_LOGS = ("events/", "spend/")
_NEVER = ("library/raw/", VOICE_CACHE)
_UNIT_HINT = "Elige uno de los conflictos que nombran `push` y `pull`."


class Store(Inbox, Outbox, Protocol):
    """What `resolve` reads and writes on this machine."""

    def sweep(self, unit: str, folder: str = "outgoing") -> None: ...

    def location(self, parts: tuple[str, ...]) -> str:
        """The absolute path of that file."""
        ...

    def resolving(self, unit: str) -> Mapping[str, Any] | None:
        """The resolutions that were started and not finished; None if they cannot be read."""
        ...

    def write_resolving(self, unit: str, resolving: Mapping[str, Any]) -> None: ...


class Scratch(Protocol):
    def clear(self, unit: str) -> None:
        """Removes what earlier plans of that unit brought."""
        ...

    def keep(self, unit: str, path: str, chunks: Iterable[bytes], limit: int) -> Staged:
        """A copy to be opened, hashed and searched for keys; its `source` is where it is."""
        ...

    def discard(self, source: str) -> None: ...


@dataclass(frozen=True)
class ResolveOrder:
    unit: str
    parts: tuple[Part, ...]
    remote: str
    include_raw: bool
    path: str
    # `local`, `remote` or None: nothing is chosen.
    keep: str | None
    plan_id: str | None
    execute: bool
    # The message in which the owner said it, if there is one.
    source: str | None
    run_id: str
    # The identifier of this machine; None if it has never written anything.
    host_id: str | None


@dataclass(frozen=True)
class Resolved:
    """What goes to the history of the project."""

    path: str
    keep: str
    local_sha256: str
    remote_sha256: str
    files: tuple[str, ...]
    source: str | None


@dataclass(frozen=True)
class ResolveHooks:
    turn: Callable[[str], AbstractContextManager[None]]
    # The manifest that the content is at a path; raises if it is not a valid one.
    check: Callable[[str, bytes], object]
    publication: Callable[[str, bytes], object]
    record: Callable[[Resolved], tuple[WarningInfo, ...]]


def resolve(
    order: ResolveOrder, cloud: CloudBackend, local: Store, scratch: Scratch, hooks: ResolveHooks
) -> CommandResult:
    """The caller has already checked the type of the remote."""
    path = _clean(order)
    if order.execute and (order.keep is None or order.plan_id is None):
        raise CommandError(
            USAGE_ERROR,
            "`--execute` necesita `--keep` y `--plan`: se elige sobre lo que se ha visto.",
            "Ejecuta antes sin `--execute` y usa su `data.plan.plan_id`.",
        )
    if order.source is not None and (not order.source.strip() or looks_secret(order.source)):
        raise CommandError(
            USAGE_ERROR,
            "`--source` es la referencia al mensaje de Miguel, sin claves y no en blanco.",
            "Repite con la referencia del mensaje.",
        )
    looked = look(
        order.parts,
        order.unit,
        cloud=cloud,
        local=local,
        remote=order.remote,
        include_raw=order.include_raw,
    )
    if looked.absent and Book(local, order.unit, order.remote).gone(order.parts, looked):
        raise CommandError(
            SYNC_REMOTE_ABSENT,
            "La nube no tiene la carpeta, y ya se había sincronizado: no se resuelve nada.",
            "Revisa la cuenta y la carpeta del remoto.",
        )
    try:
        return _Run(order, path, looked, cloud, local, scratch, hooks).run()
    except OSError as error:
        raise not_writable() from error


def _clean(order: ResolveOrder) -> str:
    """The path inside the unit, or a refusal: nothing outside it is ever named."""
    path = order.path.removesuffix("/")
    pieces = path.split("/")
    inside = any(path.startswith(part.prefix) for part in order.parts)
    if any(piece in ("", ".", "..") for piece in pieces) or "\\" in path or not inside:
        raise _outside()
    key = f"{path_key(path)}/"
    if key.startswith(_NEVER):
        raise _refused(
            "Los originales y las voces pagadas no se resuelven: no se reemplazan nunca.",
            "Guarda con otro nombre la versión que quieras conservar.",
        )
    return path


class _Run:
    def __init__(
        self,
        order: ResolveOrder,
        path: str,
        looked: Looked,
        cloud: CloudBackend,
        local: Store,
        scratch: Scratch,
        hooks: ResolveHooks,
    ) -> None:
        self.order, self.path, self.looked = order, path, looked
        self.cloud, self.local, self.scratch, self.hooks = cloud, local, scratch, hooks
        self.folder = folder_of(f"{path}/_") == path
        for excluded in looked.comparison.excluded:
            if excluded.reason is Reason.LINK and f"{path}/".startswith(f"{excluded.path}/"):
                raise _outside()
        differences = looked.comparison.differences
        if self.folder:
            self.found = [d for d in differences if d.path.startswith(f"{path}/")]
        else:
            self.found = [d for d in differences if d.path == path]
        self.book = Book(local, order.unit, order.remote)
        self.views: dict[str, dict[str, Any]] = {}
        self.fields: dict[str, list[str]] = {}
        self.needs_source: list[str] = []
        self.resolved: list[str] = []
        self.kept: dict[str, str] = {}
        self.history: tuple[WarningInfo, ...] = ()
        self.synced = True
        self.writes: list[Difference] = []
        self.history_files: list[Difference] = []
        started = local.resolving(order.unit)
        if started is None:
            raise _refused(
                "No se puede leer qué resoluciones quedaron a medias.",
                f"Revisa `.mcc/sync/{order.unit}.resolving.json` del almacén.",
            )
        self.started = dict(started)
        # The sides of those that reach this path and are still half done.
        self.cut = {
            str(entry["keep"])
            for where, entry in self.started.items()
            if (_inside(where, path) or _inside(path, where)) and self._half_done(where, entry)
        }

    def _half_done(self, where: str, entry: Mapping[str, Any]) -> bool:
        """While something still differs there and the base of a file of the order has not
        moved: once both sides agree on it, by whatever means, the base does."""
        return any(
            _inside(d.path, where) and d.change is not Change.CLOUD_CLEANED
            for d in self.looked.comparison.differences
        ) and any(_sha(self.book.files.get(f)) == sha for f, sha in entry["files"].items())

    def _start(self) -> None:
        """Before the first file of the choice is replaced."""
        entry = {
            "keep": self.order.keep,
            "files": {d.path: _sha(self.book.files.get(d.path)) for d in self.writes},
        }
        if any(d.path in self.resolved for d in self.writes):
            return
        self.started[self.path] = entry
        self.local.write_resolving(self.order.unit, self.started)

    def _finish(self) -> None:
        left = {p: e for p, e in self.started.items() if not _inside(p, self.path)}
        if left != self.started:
            self.local.write_resolving(self.order.unit, left)

    def run(self) -> CommandResult:
        self._resolvable()
        self.plan_id = self._plan_id()
        if self.order.plan_id is not None and self.order.plan_id != self.plan_id:
            raise CommandError(
                REVISION_CONFLICT,
                "Alguna de las dos versiones ha cambiado desde el plan: no se ha cambiado nada.",
                "Vuelve a ejecutar sin `--execute` y míralas otra vez.",
            )
        if not self.order.execute:
            self.scratch.clear(self.order.unit)
        self._show()
        if self.order.keep is not None:
            self._check_choice()
        if not self.order.execute:
            return self._result()
        if self.needs_source and not self.order.source:
            raise CommandError(
                AUTHORIZATION_REQUIRED,
                "La versión elegida permite más que la otra: hace falta el permiso de Miguel.",
                "Pregúntale y repite con `--source <su mensaje>`.",
                details={"fields": self.needs_source},
                data=self._data(),
            )
        try:
            self._apply()
            self._finish()
        except CommandError as error:
            self._note()
            # What was already copied is told: a failure half way is never silent.
            data = self._data()
            data["warnings"] = [{"code": w.code, "message": w.message} for w in self.history]
            raise CommandError(
                error.code,
                error.message,
                error.hint,
                retryable=error.retryable,
                details=error.details,
                data=data,
            ) from error
        except OSError:
            self._note()
            raise
        self._note()
        self.scratch.clear(self.order.unit)
        return self._result()

    def _resolvable(self) -> None:
        """Raises unless the path is a conflict that can be chosen at all."""
        if any(d.change is Change.REMOTE_DUPLICATE or d.spellings for d in self.found):
            raise _refused(
                "Hay nombres repetidos o que un Mac toma por el mismo: no se puede elegir.",
                "Cambia el nombre o quita el repetido a mano, aquí o en Drive.",
            )
        logs = [
            d
            for d in self.found
            if path_key(d.path).startswith(_LOGS)
            or (
                path_key(d.path).endswith(".jsonl")
                and (d.change is Change.CONFLICT or not self.folder)
            )
        ]
        if logs:
            raise self._logs(logs)
        if not self.folder and self.found:
            parts = self.path.split("/")
            video = folder_of(self.path)
            if video and (parts[2:] == ["video.json"] or parts[2] == "renders"):
                raise CommandError(
                    USAGE_ERROR,
                    "`video.json` y los renders se resuelven con la carpeta del vídeo entera.",
                    f"Usa `mcc sync resolve {shown_path(video)}`.",
                )
        if not self.cut and not any(d.change is Change.CONFLICT for d in self.found):
            raise _refused("Esa ruta no está en conflicto.", _UNIT_HINT)

    def _logs(self, logs: list[Difference]) -> CommandError:
        lines = []
        for difference in logs:
            here = self._content(difference.path, "local") if difference.local else b""
            there = self._content(difference.path, "remote") if difference.remote else b""
            lines.append(
                {
                    "path": difference.path,
                    "missing_local": missing_lines(here, there),
                    "missing_remote": missing_lines(there, here),
                }
            )
        return CommandError(
            RESOLVE_REFUSED,
            "Un registro no se resuelve eligiendo: se perderían líneas.",
            "Junta a mano las líneas en el archivo de aquí, para que continúe al de la nube, "
            "y usa `mcc sync push`.",
            data={"configured": True, "unit": self.order.unit, "lines": lines},
        )

    def _plan_id(self) -> str:
        seen = [
            [d.path, _sha(d.local), _sha(d.remote)]
            for d in sorted(self.found, key=lambda d: d.path)
        ]
        whole = json.dumps([self.order.unit, self.path, seen])
        return "plan_" + hashlib.sha256(whole.encode()).hexdigest()[:32]

    def _parts(self, path: str) -> tuple[str, ...]:
        part, name = locate(self.order.parts, path)
        return (*part.local, *name.split("/"))

    def _content(self, path: str, side: str) -> bytes:
        """What that side has at the path, which has to be what was compared."""
        part, name = locate(self.order.parts, path)
        chunks = (
            self.local.read(self._parts(path))
            if side == "local"
            else self.cloud.download(part.folder, name)
        )
        content = bytearray()
        for chunk in chunks:
            content += chunk
            if len(content) > _LIMIT:
                break
        difference = next(d for d in self.found if d.path == path)
        state = difference.local if side == "local" else difference.remote
        if state is None or hashlib.sha256(content).hexdigest() != state.sha256:
            raise _changed_meanwhile(path)
        return bytes(content)

    def _show(self) -> None:
        """Each version with its hash, size and where it can be opened (E06-REQ-04.6)."""
        for difference in self.found:
            path = difference.path
            view: dict[str, Any] = {"path": path, "change": difference.change.value}
            view["local"] = self._view(difference.local)
            view["remote"] = self._view(difference.remote)
            if difference.local:
                view["local"]["path"] = self.local.location(self._parts(path))
            if difference.remote and not self.order.execute:
                part, name = locate(self.order.parts, path)
                chunks = self.cloud.download(part.folder, name)
                limit = difference.remote.size_bytes
                copy = self.scratch.keep(self.order.unit, path, chunks, limit)
                if copy.state != difference.remote or copy.secret:
                    self.scratch.discard(copy.source)
                if copy.state != difference.remote:
                    raise _changed_meanwhile(path)
                view["remote"]["path"] = None if copy.secret else copy.source
                view["remote"]["secret"] = copy.secret
            self.views[path] = view
            if path.endswith(("project.yaml", "video.json", "account.yaml")):
                both = [self._manifest(difference, side) for side in ("local", "remote")]
                if both[0] is not None and both[1] is not None:
                    self.fields[path] = differing_fields(both[0], both[1])

    def _render_notes(self) -> list[WarningInfo]:
        """Of the video that is being resolved; its `video.json` travels only if written."""
        manifests = [f"{self.path}/video.json"] if self.folder else []
        return render_notes(self.looked, manifests, (d.path for d in self.writes))

    def _view(self, state: FileState | None) -> Any:
        return None if state is None else {"sha256": state.sha256, "size_bytes": state.size_bytes}

    def _manifest(self, difference: Difference, side: str) -> Mapping[str, Any] | None:
        """None if that side has none, or it is not a valid one."""
        if (difference.local if side == "local" else difference.remote) is None:
            return None
        try:
            document = self.hooks.check(difference.path, self._content(difference.path, side))
        except CommandError:
            return None
        return document if isinstance(document, Mapping) else None

    def _check_choice(self) -> None:
        keep = self.order.keep
        assert keep is not None
        other = "remote" if keep == "local" else "local"
        if other in self.cut:
            raise _refused(
                f"Una resolución con `--keep {other}` quedó a medias: con el otro lado se "
                "mezclarían las dos versiones.",
                f"Termínala antes, repitiendo su orden con `--keep {other}`.",
            )
        for difference in self.found:
            chosen = difference.local if keep == "local" else difference.remote
            # What a cleanup took out is not uploaded again (E06-REQ-11.8).
            if difference.change is Change.CLOUD_CLEANED:
                continue
            if difference.path.endswith(".jsonl"):
                continue
            if chosen is None:
                if difference.change is Change.CONFLICT:
                    raise _refused(
                        "En el lado elegido el archivo está borrado, y resolver no borra.",
                        f"Elige `--keep {other}`.",
                    )
                # Only on the other side: it stays where it is.
                continue
            if difference.local != difference.remote:
                self.writes.append(difference)
        self.writes.sort(
            key=lambda d: (d.change is Change.CONFLICT, rank(d.path), d.path),
        )
        excluded = self.looked.comparison.excluded
        if self.folder and any(
            e.reason in SECRETS and e.path.startswith(f"{self.path}/") for e in excluded
        ):
            raise _secret("Algún archivo del vídeo parece llevar una clave: no se resuelve.")
        if keep == "remote" and any(
            (self.views[d.path]["remote"] or {}).get("secret") for d in self.writes
        ):
            raise _secret("La versión de la nube parece llevar una clave: no se trae.")
        for difference in self.writes:
            self._check_file(difference, keep, other)
        if any(d.path == MANIFEST for d in self.writes):
            self._check_withdrawals()
        if any(is_manifest(d.path) for d in self.writes):
            self.history_files = self._history()

    def _check_withdrawals(self) -> None:
        """`project.yaml` does not pass what may withdraw a send and lives only in a video
        (INV-6): not while a video is in conflict, as in `push` and `pull`, and not a wider
        one ahead of a `video.json` that the other side lacks."""
        comparison = self.looked.comparison
        conflicting = [
            path
            for d in comparison.differences
            if d.change in (Change.CONFLICT, Change.REMOTE_DUPLICATE)
            for path in (d.path, *d.spellings)
        ]
        conflicting += [e.path for e in comparison.excluded if e.reason is Reason.CONFLICT_COPY]
        if any(video_key(path) is not None for path in conflicting):
            raise _refused(
                "Hay un vídeo en conflicto: `project.yaml` no viaja antes que lo que se decida "
                "en él.",
                "Resuelve primero la carpeta de cada vídeo en conflicto.",
            )
        if not self.needs_source:
            return
        coming = (
            (Change.PUSH, Change.DELETED_REMOTE)
            if self.order.keep == "local"
            else (Change.PULL, Change.DELETED_LOCAL)
        )
        for difference in comparison.differences:
            folder = video_key(difference.path)
            if difference.change in coming and path_key(difference.path) == f"{folder}/video.json":
                raise _refused(
                    "La versión elegida permite más, y hay vídeos cuyos cambios aún no han "
                    "llegado al otro lado: podría enviarse uno ya retirado.",
                    "Quédate con la otra versión, sincroniza y vuelve a permitirlo después.",
                )

    def _history(self) -> list[Difference]:
        """The logs that the side being written lacks, and that travel with the manifest: a
        withdrawal arrives before or with what it affects (INV-6.5). Only what `push` or
        `pull` would copy; `push` and `pull` cannot while a conflict freezes the project."""
        local = self.order.keep == "local"
        wanted = (
            (Change.PUSH, Change.DELETED_REMOTE) if local else (Change.PULL, Change.DELETED_LOCAL)
        )
        broken = (Change.CONFLICT, Change.REMOTE_DUPLICATE)
        found = []
        comparison = self.looked.comparison
        stuck = any(
            path_key(e.path).startswith(_LOGS) and e.reason in (*SECRETS, Reason.CONFLICT_COPY)
            for e in comparison.excluded
        )
        for difference in comparison.differences:
            path = difference.path
            if not path_key(path).startswith(_LOGS) or difference.change not in (*wanted, *broken):
                continue
            replaces_own = (
                not local and difference.local is not None and own_log(path, self.order.host_id)
            )
            cut = local and difference.local and not self.local.ends_line(self._parts(path))
            if difference.change in broken or unexpected(path) or replaces_own or cut:
                stuck = True
            else:
                found.append(difference)
        if stuck:
            raise _refused(
                "El historial o el gasto del otro lado no se puede completar: un manifiesto no "
                "viaja antes que él.",
                "Arregla a mano los registros que nombran `push` y `pull` y vuelve a ver el plan.",
            )
        return found

    def _check_file(self, difference: Difference, keep: str, other: str) -> None:
        """The chosen version is valid, loses no send and gives nothing back unasked."""
        path = difference.path
        parts = path.split("/")
        publication = len(parts) == 4 and parts[0] == "videos" and parts[2] == "publications"
        if not is_manifest(path):
            return
        content = self._content(path, keep)
        if publication:
            self.hooks.publication(path, content)
        else:
            self.hooks.check(path, content)
        replaced = difference.local if other == "local" else difference.remote
        if replaced is None:
            return
        discarded = self._content(path, other)
        if publication or parts[-1] == "video.json":
            old, new_one = _json(discarded), _json(content) or {}
            if old is None or not sends(old) <= sends(new_one):
                raise _refused(
                    "La versión elegida pierde un envío que consta en la otra: podría volver a "
                    "publicarse.",
                    "Compruébalo con `mcc publish reconcile` y elige la que lo tiene.",
                )
            if publication:
                self.needs_source += schedules_more(new_one, old)
            if not publication and revives(new_one, old):
                raise _refused(
                    "La versión elegida devolvería una aprobación o un vídeo retirado en la "
                    "otra: podría volver a enviarse.",
                    f"Elige `--keep {other}`; para enviarlo hay que aprobarlo de nuevo.",
                )
            return
        try:
            narrower = self.hooks.check(path, discarded)
        except CommandError:
            narrower = None
        new = self.hooks.check(path, content)
        assert isinstance(new, Mapping)
        previous = narrower if isinstance(narrower, Mapping) else None
        self.needs_source += permits_more(parts[-1], new, previous)

    def _apply(self) -> None:
        for difference in (*self.history_files, *self.writes):
            if self.order.keep == "local":
                self._upload(difference)
            else:
                self._download(difference)

    def _upload(self, difference: Difference) -> None:
        """Local wins: the cloud keeps what it had in its `_versions/`."""
        path, expected = difference.path, difference.remote
        part, inside = locate(self.order.parts, path)
        name = path.rsplit("/", 1)[-1]
        versions = f"_versions/{self.order.run_id}/{part.folder}/{inside}".rsplit("/", 1)[0]
        with self.hooks.turn(path):
            staged = self.local.stage(self._parts(path), path, self.order.unit)
        try:
            if staged.secret:
                raise _secret("La versión de aquí parece llevar una clave: no se sube.")
            if staged.state != difference.local:
                raise _changed_meanwhile(path)
            if remote_state(self.cloud, part.folder, inside) != expected:
                raise _changed_meanwhile(path)
            if expected is not None and path in self.book.files:
                # Cut between the backup and the upload, its absence is ours.
                replacing = dict(self.local.replacing(self.order.unit))
                replacing[path] = self.book.files[path].sha256
                self.local.write_replacing(self.order.unit, replacing)
            replace = expected is not None
            if difference in self.writes:
                self._start()
            try:
                self.cloud.upload(staged.source, part.folder, inside, versions, replace=replace)
                arrived = remote_state(self.cloud, part.folder, inside)
                kept = remote_state(self.cloud, versions, name)
            except CommandError:
                if replace:
                    self._may_be_kept(path, versions, name)
                raise
        finally:
            self.local.discard(staged.source)
        if kept is not None:
            self.kept[path] = f"{versions}/{name}"
        if arrived != staged.state or (kept != expected and kept != staged.state):
            raise CommandError(
                SYNC_VERIFY_FAILED,
                "La nube no tiene lo que se esperaba después de subir. No se da por bueno.",
                "Míralo con `mcc sync status`; lo que había antes está en `_versions/`.",
                data=self._data(),
            )
        self._done(path, staged.state)
        replacing = dict(self.local.replacing(self.order.unit))
        if replacing.pop(path, None) is not None:
            self.local.write_replacing(self.order.unit, replacing)

    def _may_be_kept(self, path: str, versions: str, name: str) -> None:
        """After a failed upload the old copy may already be in `_versions/`: it is named,
        also when the cloud cannot be asked."""
        try:
            if remote_state(self.cloud, versions, name) is None:
                return
        except CommandError:
            pass
        self.kept[path] = f"{versions}/{name}"

    def _download(self, difference: Difference) -> None:
        """The cloud wins: the store keeps what it had in its `_versions/`."""
        path, expected = difference.path, difference.remote
        assert expected is not None  # the chosen side has the file
        part, name = locate(self.order.parts, path)
        chunks = self.cloud.download(part.folder, name)
        staged = self.local.receive(self.order.unit, path, chunks, expected.size_bytes)
        try:
            if staged.state != expected or remote_state(self.cloud, part.folder, name) != expected:
                raise _changed_meanwhile(path)
            if path.endswith(".jsonl") and not (
                self.local.complete_lines(staged.source)
                and (
                    difference.local is None
                    or self.local.continues(staged.source, difference.local)
                )
            ):
                raise _changed_meanwhile(path)
            if staged.secret:
                raise _secret("La versión de la nube parece llevar una clave: no se trae.")
            parts = self._parts(path)
            kept = ("_versions", self.order.run_id, *parts)
            with self.hooks.turn(path):
                if difference in self.writes:
                    self._start()
                placed = self.local.place(staged.source, parts, difference.local, kept)
        finally:
            self.local.discard(staged.source)
        if placed.refusal:
            raise _changed_meanwhile(path)
        if difference.local is not None:
            self.kept[path] = "/".join(kept)
        if placed.synced:
            self._done(path, expected)
        else:
            self.synced = False
            self.resolved.append(path)

    def _done(self, path: str, state: FileState) -> None:
        """Only what was verified goes into the base."""
        self.resolved.append(path)
        self.book.files[path] = state
        self.book.save()

    def _note(self) -> None:
        done = [d for d in self.writes if d.path in self.resolved]
        if not done:
            return
        assert self.order.keep is not None
        single = None if self.folder else done[0]
        both = [
            _sha(single.local) if single else _digest(_sha(d.local) for d in done),
            _sha(single.remote) if single else _digest(_sha(d.remote) for d in done),
        ]
        self.history = self.hooks.record(
            Resolved(
                self.path,
                self.order.keep,
                both[0] or "-",
                both[1] or "-",
                tuple(f"{d.path} local={_sha(d.local)} remote={_sha(d.remote)}" for d in done),
                self.order.source,
            )
        )

    def _data(self) -> dict[str, Any]:
        files = []
        for path, view in sorted(self.views.items()):
            item = dict(view, path=shown_path(path))
            if path in self.fields:
                item["fields"] = self.fields[path]
            files.append(item)
        others = [
            d.path
            for d in self.looked.comparison.differences
            if d.change in (Change.CONFLICT, Change.REMOTE_DUPLICATE) and d not in self.found
        ]
        return {
            "configured": True,
            "unit": self.order.unit,
            "changed": bool(self.resolved),
            "path": self.path,
            "keep": self.order.keep,
            "plan": {"plan_id": self.plan_id, "files": files},
            "needs_source": self.needs_source,
            "history": [d.path for d in self.history_files],
            "resolved": self.resolved,
            "kept": self.kept,
            "remaining_conflicts": others,
        }

    def _result(self) -> CommandResult:
        warnings = [*self.history, *self._render_notes()]
        if not (self.synced and self.book.synced):
            warnings.append(
                WarningInfo(
                    WRITE_NOT_SYNCED, "Hay archivos escritos que no se han asegurado en disco."
                )
            )
        data = self._data()
        lines = [f"Plan {self.plan_id}: {printable(self.path)}"]
        if self.order.execute:
            lines = [f"Resueltos {len(self.resolved)} archivos con la versión `{self.order.keep}`."]
        for item in data["plan"]["files"]:
            lines.append(f"  {printable(item['path'])} ({item['change']})")
            for side, title in (("local", "aquí"), ("remote", "nube")):
                if version := item[side]:
                    where = version.get("path")
                    lines.append(
                        f"    {title}: {version['sha256']}, {version['size_bytes']} bytes"
                        + (f", {printable(where)}" if where else "")
                    )
                else:
                    lines.append(f"    {title}: no está")
            if item.get("fields"):
                lines.append(f"    Campos distintos: {printable(', '.join(item['fields']))}")
        if self.history_files:
            lines.append("Con ello viaja el historial o gasto que falta en ese lado:")
            lines += [f"  {printable(shown_path(d.path))}" for d in self.history_files]
        if self.needs_source:
            lines.append("La versión elegida permite más: hará falta `--source`.")
        if self.kept:
            lines.append("La versión descartada está en:")
            lines += [f"  {printable(shown_path(where))}" for where in self.kept.values()]
        return CommandResult(
            data=data,
            text="\n".join(lines),
            warnings=tuple(warnings),
            executed=self.order.execute,
        )


def _inside(path: str, where: str) -> bool:
    """Whether the path is that one or is in it, as a Mac tells them apart."""
    return f"{path_key(path)}/".startswith(f"{path_key(where)}/")


def _sha(state: FileState | None) -> str | None:
    return None if state is None else state.sha256


def _digest(hashes: Iterable[str | None]) -> str:
    return hashlib.sha256("\n".join(h or "-" for h in hashes).encode()).hexdigest()


def _json(content: bytes) -> Mapping[str, Any] | None:
    try:
        document = json.loads(content)
    except (ValueError, RecursionError):
        return None
    return document if isinstance(document, Mapping) else None


def _outside() -> CommandError:
    return CommandError(
        PATH_OUTSIDE_PROJECT,
        "La ruta no es de dentro del proyecto, o pasa por un enlace.",
        "Usa la ruta tal como la nombran `push` y `pull`.",
    )


def _refused(message: str, hint: str) -> CommandError:
    return CommandError(RESOLVE_REFUSED, message, hint)


def _secret(message: str) -> CommandError:
    return CommandError(
        SYNC_SECRET_FOUND, message, "Quita la clave, cámbiala en su servicio y repite."
    )


def _changed_meanwhile(path: str) -> CommandError:
    return CommandError(
        REVISION_CONFLICT,
        "Una versión ha cambiado mientras se resolvía: ese archivo se ha dejado como estaba.",
        "Vuelve a ver el plan; lo ya copiado está guardado en `_versions/`.",
        retryable=True,
        details={"paths": [shown_path(path)]},
    )
