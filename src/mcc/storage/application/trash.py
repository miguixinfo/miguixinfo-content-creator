"""`mcc sync cleanup --video` (E06-REQ-11): take published renders out of the cloud, to the trash.

The only order that takes anything out of the cloud (INV-12). Without `--execute` it gives the
exact list, with a `plan_id` of it, and writes nothing. With `--execute` it needs that
`plan_id` and Miguel's message of this run, on a machine declared `local`, and takes nothing out
if the list is not the one that was seen. Nothing here is ever written or removed on this side,
but for the history and the base.

Every file is noted and the history uploaded (`sync.cloud_cleanup_started`). Both sides are then
looked at again: the list has to be judged the same and every file has to have a mark that stands.
Then, for each one: the local copy is hashed and the cloud listed again, the file is sent to the
trash, and the cloud is listed once more. Only then is it noted as gone (`sync.cloud_cleaned`),
and the local copy is hashed once more. Cut anywhere, a file that left the cloud is marked and
one that did not is as it was: the order is repeated with the new plan, which also notes as gone
what was not.
"""

import unicodedata
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from mcc.shared.api import (
    AUTHORIZATION_REQUIRED,
    CLEANUP_NOT_ALLOWED,
    CONTENT_ROOT_NOT_WRITABLE,
    LOCAL_ONLY,
    RENDER_CHANGED,
    REVISION_CONFLICT,
    SYNC_VERIFY_FAILED,
    USAGE_ERROR,
    VIDEO_NOT_FOUND,
    Actor,
    CommandError,
    CommandResult,
    ErrorInfo,
    WarningInfo,
    printable,
)
from mcc.storage.application.book import not_writable
from mcc.storage.application.cleanup import PublicationCheck, Source, SourceVideo, recommend
from mcc.storage.application.push import Order, Outbox, Run
from mcc.storage.application.report import warnings
from mcc.storage.application.source import check_source
from mcc.storage.application.status import CloudBackend, Looked, locate, look, remote_state
from mcc.storage.domain.cleanup import Verdict, Why, is_removable, plan_id_of
from mcc.storage.domain.compare import Change, FileState
from mcc.storage.domain.exclusions import path_key, shown_path
from mcc.storage.domain.marks import CLEANED, STARTED

_SPACE = (
    "Lo que va a la papelera sigue ocupando espacio: no se libera hasta que Miguel la vacíe o "
    "Drive borre lo que contiene. `mcc` no la vacía."
)
_ONE_COPY = (
    "Tras limpiar puede quedar una sola copia de cada vídeo, la de esta máquina: Drive no es "
    "una copia de seguridad."
)
_CHANGED_PLAN = ErrorInfo(
    REVISION_CONFLICT,
    "La lista o alguna huella ha cambiado desde el plan: no se ha quitado nada.",
    "Vuelve a pedir el plan sin `--execute` y enséñaselo a Miguel antes de confirmar.",
)


class Trash(CloudBackend, Protocol):
    def trash(self, folder: str, path: str) -> None:
        """Send one file to the trash, by name. `CommandError` if the cloud says it failed:
        it may or may not be there."""
        ...


@dataclass(frozen=True)
class CleanupOrder:
    # What `push` would be given for this project: the history goes up as it sends it.
    push: Order
    videos: tuple[str, ...]
    plan_id: str | None
    # The message in which Miguel confirmed this list, if there is one.
    source: str | None
    actor: Actor
    # The one that the events of this run say.
    request_id: str


@dataclass(frozen=True)
class File:
    path: str
    video_id: str
    state: FileState


@dataclass(frozen=True)
class Marking:
    """One event to add to the history."""

    kind: str
    file: File
    # It has to say a later moment than this.
    after: datetime | None


@dataclass(frozen=True)
class Hooks:
    # What is read of the project, to judge it; read again before each file.
    source: Callable[[], Source]
    # Holds back whatever writes on this machine in the video of that path.
    hold: Callable[[str], AbstractContextManager[None]]
    # And in the project, while its history is copied.
    project: Callable[[], AbstractContextManager[None]]
    record: Callable[[Marking], tuple[WarningInfo, ...]]
    publication: PublicationCheck


# The list of what is to go out as both sides are now, what was already out, and what to warn.
Judge = Callable[[Source, Looked], tuple[tuple[File, ...], list[str], list[WarningInfo]]]


def check_request(order: CleanupOrder, host_role: str | None) -> None:
    """What is refused before anything is looked at (E06-REQ-11.1, 11.2, 11.6). `host_role`
    is the declared one, None if none is."""
    if not order.videos:
        raise _usage("Falta la lista de vídeos: repite `--video` por cada uno.")
    if order.source is not None:
        check_source(order.source)
    if not order.push.execute:
        return
    if order.plan_id is None:
        raise _usage("Falta `--plan`: pide antes el plan sin `--execute` y usa su `plan_id`.")
    if order.source is None:
        raise CommandError(
            AUTHORIZATION_REQUIRED,
            "Quitar de la nube lo confirma Miguel cada vez: falta su mensaje.",
            "Enséñale el plan y repite con `--source <su mensaje>`. Un encargo permanente no vale.",
        )
    if order.actor is Actor.SCHEDULE:
        raise CommandError(
            AUTHORIZATION_REQUIRED,
            "Una tarea programada no confirma una limpieza.",
            "La pide Miguel en esa misma ejecución.",
        )
    if host_role != "local":
        raise CommandError(
            LOCAL_ONLY,
            "Solo se limpia desde una máquina declarada `local`, donde quede la copia.",
            "Hazlo en una máquina de Miguel, con `MCC_HOST_ROLE=local` (o `host_role` en "
            "`config.toml`).",
        )


def _usage(message: str) -> CommandError:
    return CommandError(USAGE_ERROR, message, "Mira `mcc sync cleanup --help`.")


def cleanup(
    order: CleanupOrder,
    cloud: Trash,
    local: Outbox,
    hooks: Hooks,
    *,
    host_id: str | None,
    now: datetime,
    after_days: int,
    host_role: str | None,
    said: tuple[WarningInfo, ...] = (),
) -> CommandResult:
    """The caller has checked the request and the type of the remote, and holds the turn. `said`
    is what it has to warn, also with an error."""
    source = hooks.source()
    known = {v.video_id: v for v in source.videos}
    wanted = tuple(dict.fromkeys(order.videos))
    if missing := [v for v in wanted if v not in known]:
        raise CommandError(
            VIDEO_NOT_FOUND,
            f"El proyecto no tiene aquí {len(missing)} de los vídeos pedidos: no se ha quitado "
            "nada.",
            "Comprueba el proyecto y los identificadores.",
            details={"videos": [printable(shown_path(v)) for v in missing[:20]]},
        )

    def judge(read: Source, seen: Looked) -> tuple[tuple[File, ...], list[str], list[WarningInfo]]:
        verdicts, notes = recommend(
            read, hooks.publication, seen, host_id=host_id, now=now, after_days=after_days
        )
        return (*_listed(wanted, verdicts, seen), notes)

    looked = _look(order, cloud, local)
    try:
        files, cleaned, notes = judge(source, looked)
    except CommandError as error:
        told = (*warnings(looked), *said)
        raise CommandError(
            error.code,
            error.message,
            error.hint,
            details=error.details,
            data={"warnings": [{"code": w.code, "message": w.message} for w in told]},
        ) from error
    run = _Cleanup(order, files, cleaned, looked, cloud, local, hooks, source, host_role)
    run.judge, run.unnoted = judge, _unnoted(wanted, source, looked)
    run.notes = (*warnings(looked), *notes, *said)
    return run.run()


def _unnoted(
    wanted: tuple[str, ...], source: Source, looked: Looked
) -> tuple[tuple[File, datetime | None], ...]:
    """The files of those videos that are out of the cloud with only the event written before:
    a run was cut, or could not note that they were gone. With each, the moment of that one."""
    videos = {v.folder: v.video_id for v in source.videos if v.video_id in wanted}
    found = []
    for path, sha256 in sorted(looked.cleaned.items()):
        key = path_key(path)
        video_id = videos.get(path.split("/")[1]) if is_removable(path) else None
        if video_id and looked.marks[key].started:
            found.append((File(path, video_id, FileState(sha256, 0)), looked.moments.get(key)))
    return tuple(found)


def _look(order: CleanupOrder, cloud: CloudBackend, local: Outbox) -> Looked:
    push = order.push
    return look(
        push.parts,
        push.unit,
        cloud=cloud,
        local=local,
        remote=push.remote,
        include_raw=push.include_raw,
    )


def _listed(
    wanted: tuple[str, ...], verdicts: list[Verdict], looked: Looked
) -> tuple[tuple[File, ...], list[str]]:
    """The exact list of the videos asked for, and those of them with nothing left to take
    out. Refused whole if any of them is not recommended (E06-REQ-11.3)."""
    files: list[File] = []
    cleaned: list[str] = []
    refused = []
    for video_id in wanted:
        found = [v for v in verdicts if v.video.video_id == video_id]
        reasons = sorted({r for v in found for r in v.reasons})
        if found and reasons == [Why.CLOUD_CLEANED]:
            cleaned.append(video_id)
            continue
        if not found:
            reasons = [Why.NOT_PUBLISHED]
        if reasons:
            refused.append({"video_id": video_id, "reasons": [r.value for r in reasons]})
            continue
        for freed in (f for v in found for f in v.files):
            state = looked.local[freed.path]
            # The recommendation says so already: what is taken out is checked here too.
            if is_removable(freed.path) and looked.remote.get(freed.path) == state:
                files.append(File(freed.path, video_id, state))
    if refused:
        raise CommandError(
            CLEANUP_NOT_ALLOWED,
            "Algún vídeo de la lista no se puede quitar de la nube: no se ha quitado nada.",
            "Míralo con `mcc sync cleanup` y confirma solo los recomendados.",
            details={"videos": refused[:20]},
        )
    return tuple(sorted(files, key=lambda f: f.path)), cleaned


class _Cleanup:
    notes: tuple[WarningInfo, ...] = ()
    judge: Judge
    unnoted: tuple[tuple[File, datetime | None], ...] = ()
    # Whether the history was added to.
    noted = False

    def __init__(
        self,
        order: CleanupOrder,
        files: tuple[File, ...],
        cleaned: list[str],
        looked: Looked,
        cloud: Trash,
        local: Outbox,
        hooks: Hooks,
        source: Source,
        host_role: str | None,
    ) -> None:
        self.order, self.files, self.cleaned = order, files, cleaned
        self.looked, self.cloud, self.local = looked, cloud, local
        self.hooks, self.source, self.host_role = hooks, source, host_role
        self.removed: list[str] = []
        self.pending: dict[str, str] = {}
        self.plan_id = self._plan_of(files)

    def _plan_of(self, files: Iterable[File]) -> str:
        return plan_id_of(
            self.order.push.unit,
            self.order.push.remote,
            self.order.videos,
            ((f.path, f.state.sha256, f.state.size_bytes) for f in files),
        )

    def run(self) -> CommandResult:
        if not self.order.push.execute:
            return self._result()
        if self.order.plan_id != self.plan_id:
            raise self._failed(_CHANGED_PLAN)
        try:
            self._apply()
        except (CommandError, OSError) as cause:
            error = cause if isinstance(cause, CommandError) else not_writable()
            raise self._failed(
                ErrorInfo(error.code, error.message, error.hint, error.retryable)
            ) from cause
        return self._result()

    def _apply(self) -> None:
        for file, moment in self.unnoted:
            self._record(Marking(CLEANED, file, moment))
        if not self.files:
            return
        self.local.sweep(self.order.push.unit)
        for file in self.files:
            self._record(Marking(STARTED, file, self.looked.moments.get(path_key(file.path))))
        # Read before looking, as for the plan.
        source = self.hooks.source()
        looked = self._upload_history()
        self._same_plan(source, looked)
        self._require_marks(looked)
        for file in self.files:
            with self.hooks.hold(file.path):
                # What says that it is gone has to come after what was noted before.
                self._remove(file, looked.moments.get(path_key(file.path)))

    def _record(self, marking: Marking) -> None:
        if self.hooks.record(marking):
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                "No se ha podido anotar en el historial.",
                "Revisa la carpeta `events` del proyecto y repite la orden.",
            )
        self.noted = True

    def _upload_history(self) -> Looked:
        """E06-REQ-11.7: the other machines know of every file before it is gone."""
        looked = _look(self.order, self.cloud, self.local)
        sender = Run(self.order.push, looked, self.cloud, self.local, self.hooks.project)
        differences = {d.path: d for d in looked.comparison.differences}
        request = self.order.request_id.encode()
        # How many of the lines that were just written are now in the cloud too.
        arrived = 0
        for path in sorted(looked.local):
            if not (path.startswith("events/") and path.endswith(".jsonl")):
                continue
            part, name = locate(self.order.push.parts, path)
            content = b"".join(self.local.read((*part.local, *name.split("/"))))
            noted = sum(
                request in line and STARTED.encode() in line for line in content.splitlines()
            )
            difference = differences.get(path)
            if not noted:
                continue
            if difference is None or (
                difference.change is Change.PUSH and sender.upload(difference) is None
            ):
                arrived += noted
        if arrived < len(self.files):
            raise CommandError(
                SYNC_VERIFY_FAILED,
                "El registro de la limpieza no ha llegado a la nube: no se ha quitado nada.",
                "Compara los dos lados con `mcc sync status` y vuelve a pedir el plan.",
            )
        return looked

    def _same_plan(self, source: Source, looked: Looked) -> None:
        """The whole judgement again, with both sides as they are now."""
        files, _, _ = self.judge(source, looked)
        if self._plan_of(files) != self.plan_id:
            raise CommandError(_CHANGED_PLAN.code, _CHANGED_PLAN.message, _CHANGED_PLAN.hint)

    def _require_marks(self, looked: Looked) -> None:
        """Nothing is taken out that, once gone, would not be `cloud_cleaned` and so could not
        be brought back with `restore`: a later event may weigh more than what was just noted."""
        for file in self.files:
            mark = looked.marks.get(path_key(file.path))
            if (
                mark is None
                or mark.sha256 != file.state.sha256
                or _composed(mark.path) != _composed(file.path)
            ):
                raise CommandError(
                    SYNC_VERIFY_FAILED,
                    f"La marca de «{printable(shown_path(file.path))}» no quedaría en pie: no se "
                    "ha quitado nada.",
                    "Hay en `events/` un evento de esa ruta fechado después que este: mira el "
                    "reloj de las máquinas y `mcc sync status`.",
                )

    def _remove(self, file: File, after: datetime | None) -> None:
        """One file, with the turn of its video: nothing is taken for granted."""
        self._same_video(file)
        part, name = locate(self.order.push.parts, file.path)
        # E06-REQ-11.4: the whole local copy, just before.
        if self.local.state((*part.local, *name.split("/"))) != file.state:
            self.pending[file.path] = "changed_local"
            raise CommandError(
                RENDER_CHANGED,
                "La copia de aquí ya no es la de la nube: ese archivo no se ha quitado.",
                "Comprueba la copia local y vuelve a pedir el plan.",
            )
        # One file with that name, and the expected one (E06-REQ-11.13).
        if remote_state(self.cloud, part.folder, name) != file.state:
            self.pending[file.path] = "changed_remote"
            raise CommandError(
                REVISION_CONFLICT,
                "En la nube ese archivo ha cambiado o su nombre está repetido: no se ha quitado.",
                "Míralo con `mcc sync status` y vuelve a pedir el plan.",
            )
        failure = None
        try:
            self.cloud.trash(part.folder, name)
        except CommandError as error:
            failure = error
        # Whatever rclone said, only the listing tells whether it is gone.
        self.pending[file.path] = "unknown"
        copy = (*part.local, *name.split("/"))
        try:
            there = remote_state(self.cloud, part.folder, name)
        except CommandError:
            # It may be in the trash, and it may have been the only other copy.
            self._require_copy(copy, file)
            raise
        if there is not None:
            self.pending[file.path] = "still_in_cloud"
            raise failure or CommandError(
                SYNC_VERIFY_FAILED,
                "La nube sigue teniendo un archivo con ese nombre: no se da por quitado.",
                "Míralo con `mcc sync status` y vuelve a pedir el plan.",
            )
        del self.pending[file.path]
        self.removed.append(file.path)
        try:
            self._record(Marking(CLEANED, file, after))
        finally:
            # Losing the copy weighs more than a line of the history that is not written.
            self._require_copy(copy, file)

    def _require_copy(self, parts: tuple[str, ...], file: File) -> None:
        """After `deletefile`: the local copy may have gone while the file was going out."""
        if self.local.state(parts) == file.state:
            return
        raise CommandError(
            RENDER_CHANGED,
            f"La copia de aquí de «{printable(shown_path(file.path))}» ya no está o ha cambiado: "
            "la única copia está en la papelera de Drive.",
            "Restáurala desde la web de Drive antes de que la papelera se vacíe. `mcc sync "
            "restore` no puede: sube la copia de aquí.",
        )

    def _same_video(self, file: File) -> None:
        """Its manifest and its publications are still those that were judged: one may have
        been scheduled in another account since."""
        now = self.hooks.source()
        was = _of(self.source, file.video_id)
        if _of(now, file.video_id) != was or now.project_sha256 != self.source.project_sha256:
            self.pending[file.path] = "changed_video"
            raise CommandError(
                REVISION_CONFLICT,
                "El vídeo o el proyecto han cambiado mientras se limpiaba: no se sigue.",
                "Vuelve a pedir el plan.",
            )

    def _data(self) -> dict[str, Any]:
        files = [
            {
                "path": shown_path(f.path),
                "video_id": f.video_id,
                "size_bytes": f.state.size_bytes,
                "sha256": f.state.sha256,
            }
            for f in self.files
        ]
        videos = list(dict.fromkeys(self.order.videos))
        again = " ".join(f"--video {v}" for v in videos)
        project = self.order.push.unit
        return {
            "configured": True,
            "unit": project,
            "changed": self.noted,
            "videos": videos,
            "plan": {
                "plan_id": self.plan_id,
                "files": files,
                "total_bytes": sum(f.state.size_bytes for f in self.files),
                "already_cleaned": self.cleaned,
            },
            "confirm": f"mcc sync cleanup --project {project} {again} --execute "
            f"--plan {self.plan_id} --source <mensaje de Miguel>",
            "removed": self.removed,
            "pending": [
                {"path": f.path, "reason": self.pending.get(f.path, "not_attempted")}
                for f in self.files
                if self.order.push.execute and f.path not in self.removed
            ],
            "space_freed": False,
            "notes": [_SPACE, _ONE_COPY],
            "restore": f"mcc sync restore --project {project} {again} --execute "
            "--source <mensaje de Miguel>",
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = [*self.notes, WarningInfo("CLOUD_SPACE_NOT_FREED", _SPACE)]
        if self.host_role != "local":
            found.append(
                WarningInfo(
                    LOCAL_ONLY,
                    "Para ejecutar, esta máquina tiene que estar declarada `local` "
                    "(`MCC_HOST_ROLE` o `config.toml`).",
                )
            )
        return tuple(found)

    def _text(self) -> str:
        data = self._data()
        files = data["plan"]["files"]
        if not files:
            lines = ["No hay nada que quitar de la nube."]
        elif self.order.push.execute:
            lines = [f"A la papelera de la nube {len(self.removed)} de {len(files)} archivos."]
        else:
            lines = [
                f"Plan (no se quita nada sin `--execute`): {len(files)} archivos, "
                f"{data['plan']['total_bytes']} bytes."
            ]
        lines += [
            f"  {printable(f['path'])} ({f['size_bytes']} bytes, {f['sha256']})" for f in files
        ]
        if data["pending"]:
            lines.append("Sin quitar:")
            lines += [f"  {printable(i['path'])} ({i['reason']})" for i in data["pending"]]
        if files:
            lines += data["notes"]
            if not self.order.push.execute:
                lines.append(f"Para confirmar: {data['confirm']}")
            lines.append(f"Para volver atrás: {data['restore']}")
        return "\n".join(lines)

    def _result(self) -> CommandResult:
        return CommandResult(
            data=self._data(),
            text=self._text(),
            warnings=self._warnings(),
            executed=self.order.push.execute,
        )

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


def _composed(path: str) -> str:
    """A Mac may write the same accent in another form: that is the same name."""
    return unicodedata.normalize("NFC", path)


def _of(source: Source, video_id: str) -> Mapping[str, SourceVideo]:
    return {v.folder: v for v in source.videos if v.video_id == video_id}
