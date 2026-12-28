"""`mcc sync restore` (E06-REQ-11.14, 11.15): upload again the renders that a cleanup took out.

Each file goes up as `push` sends it, and its mark is cancelled with a `sync.cloud_restored`
event only once the cloud lists it with the marked hash. Cut anywhere, the order is repeated:
what already arrived is not sent again. Nothing is deleted or moved, on either side, and
nothing that the cloud has is replaced. All the files of the order are looked at before the
first one is sent: a problem with any of them sends none.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import Any

from mcc.shared.api import (
    AUTHORIZATION_REQUIRED,
    CONTENT_ROOT_NOT_WRITABLE,
    PATH_OUTSIDE_PROJECT,
    RENDER_CHANGED,
    RENDER_NOT_FOUND,
    SYNC_CONFLICT,
    SYNC_REMOTE_ABSENT,
    SYNC_SECRET_FOUND,
    SYNC_VERIFY_FAILED,
    VIDEO_NOT_FOUND,
    CommandError,
    CommandResult,
    ErrorInfo,
    WarningInfo,
    printable,
)
from mcc.storage.application.book import (
    ALL_IN_CONFLICT,
    WRITE_NOT_SYNCED,
    freezes,
    not_writable,
)
from mcc.storage.application.push import FAILURES, Order, Outbox, Run
from mcc.storage.application.report import warnings
from mcc.storage.application.source import check_source
from mcc.storage.application.status import CloudBackend, Looked, locate, look, remote_state
from mcc.storage.domain.compare import BaseRelation, Change, Difference
from mcc.storage.domain.exclusions import shown_path
from mcc.storage.domain.restore import Action, Item, Problem, plan_restore

_PROBLEMS = {
    Problem.CLOUD_CONFLICT: ErrorInfo(
        SYNC_CONFLICT,
        "En la nube hay otra cosa en el sitio de un render quitado: es un conflicto y no se ha "
        "subido ni cambiado nada.",
        "Compara los dos archivos con `mcc sync status` antes de seguir.",
    ),
    Problem.SECRET: ErrorInfo(
        SYNC_SECRET_FOUND,
        "Algún render parece llevar una clave: no se ha subido nada.",
        "Quita la clave del archivo, cámbiala en su servicio y repite la orden.",
    ),
    Problem.LINKED: ErrorInfo(
        PATH_OUTSIDE_PROJECT,
        "Algún render es un enlace, pasa por uno o no es un archivo normal (una tubería o un "
        "dispositivo): no se ha subido nada.",
        "Pon en su sitio un archivo normal, sin enlaces, y repite la orden.",
    ),
    Problem.NO_LOCAL_COPY: ErrorInfo(
        RENDER_NOT_FOUND,
        "Esta máquina no tiene copia de algún render quitado: no se ha subido nada.",
        "Repite la orden en una máquina que la tenga.",
    ),
    Problem.CHANGED: ErrorInfo(
        RENDER_CHANGED,
        "La copia de aquí no es la que se quitó de la nube: no se ha subido nada.",
        "Recupera el archivo con la huella marcada o repite la orden donde esté.",
    ),
}
# A mark to be cancelled without an upload, of a file that the cloud no longer has as it says.
_GONE = ErrorInfo(
    SYNC_VERIFY_FAILED,
    "La nube ya no tiene lo que tenía al planificar: no se ha anotado nada.",
    "Repite la orden: lo que falte se vuelve a subir.",
)


@dataclass(frozen=True)
class RestoreOrder:
    # What `push` would be given for this project; `execute` and `run_id` count here too.
    push: Order
    videos: tuple[str, ...]
    # The message in which the owner asked for it, if there is one.
    source: str | None


@dataclass(frozen=True)
class Video:
    video_id: str
    # The name of its folder under `videos/`.
    folder: str


def check_request(order: RestoreOrder) -> None:
    """What is refused before anything is looked at (E06-REQ-11.15)."""
    source = order.source
    if source is not None:
        check_source(source)
    if order.push.execute and source is None:
        raise CommandError(
            AUTHORIZATION_REQUIRED,
            "Volver a subir un vídeo quitado lo pide Miguel: falta su mensaje.",
            "Pregúntale y repite con `--source <su mensaje>`.",
        )


def restore(
    order: RestoreOrder,
    videos: tuple[Video, ...],
    cloud: CloudBackend,
    local: Outbox,
    turn: Callable[[], AbstractContextManager[None]],
    record: Callable[[Item], tuple[WarningInfo, ...]],
    unread: tuple[WarningInfo, ...],
) -> CommandResult:
    """`videos` are those of the project that could be read, `unread` why others could not;
    `record` adds the event that cancels a mark."""
    wanted = dict.fromkeys(order.videos)
    folders = {v.folder: v.video_id for v in videos if v.video_id in wanted}
    if missing := [v for v in wanted if v not in folders.values()]:
        raise CommandError(
            VIDEO_NOT_FOUND,
            f"El proyecto no tiene aquí {len(missing)} de los vídeos pedidos: no se ha subido "
            "nada.",
            "Comprueba el proyecto y los identificadores; si faltan aquí, tráelos con "
            "`mcc sync pull`."
            + (" Lo que aquí no se puede leer está en `details.unread`." if unread else ""),
            details={
                "videos": [printable(shown_path(v)) for v in missing[:20]],
                "unread": [{"code": w.code, "message": w.message} for w in unread[:20]],
            },
        )
    push = order.push
    looked = look(
        push.parts,
        push.unit,
        cloud=cloud,
        local=local,
        remote=push.remote,
        include_raw=push.include_raw,
    )
    excluded = {e.path: e.reason for e in looked.comparison.excluded}
    items = plan_restore(folders, looked.marks, looked.local, looked.remote, excluded)
    sender = Run(push, looked, cloud, local, turn)
    return _Restore(order, items, looked, sender, cloud, record).run()


class _Restore:
    def __init__(
        self,
        order: RestoreOrder,
        items: tuple[Item, ...],
        looked: Looked,
        sender: Run,
        cloud: CloudBackend,
        record: Callable[[Item], tuple[WarningInfo, ...]],
    ) -> None:
        self.order, self.items, self.looked = order, items, looked
        self.sender, self.cloud, self.record = sender, cloud, record
        self.restored: list[str] = []
        self.pending: dict[str, str] = {}
        # Those of them that were only to be unmarked and are not in the cloud any more.
        self.gone: set[str] = set()

    def run(self) -> CommandResult:
        self._refuse()
        if not self.order.push.execute:
            return self._result()
        try:
            self._apply()
        except (CommandError, OSError) as cause:
            error = cause if isinstance(cause, CommandError) else not_writable()
            self._left("not_attempted")
            stopped = ErrorInfo(error.code, error.message, error.hint, error.retryable)
            raise self._failed(stopped) from cause
        for reasons, failure in FAILURES:
            if failed := {path for path, reason in self.pending.items() if reason in reasons}:
                raise self._failed(_GONE if failed <= self.gone else failure)
        return self._result()

    def _refuse(self) -> None:
        """What stops `push` whole stops this too; then, a problem with any of the files."""
        differences = self.looked.comparison.differences
        broken = [d for d in differences if d.change in (Change.CONFLICT, Change.REMOTE_DUPLICATE)]
        stuck = freezes([p for d in broken for p in (d.path, *d.spellings)])
        if stuck or any(d.change is Change.REMOTE_DUPLICATE for d in broken):
            self._left("not_attempted")
            clashing = {
                shown_path(path)
                for d in broken
                if d.change is Change.REMOTE_DUPLICATE or freezes((d.path, *d.spellings))
                for path in (d.path, *d.spellings)
            }
            hint = "Compara los dos lados con `mcc sync status` antes de seguir."
            raise self._failed(replace(ALL_IN_CONFLICT, hint=hint), sorted(clashing))
        if self.looked.absent and (
            self.items or self.sender.book.gone(self.sender.order.parts, self.looked)
        ):
            self._left("not_attempted")
            raise self._failed(
                ErrorInfo(
                    SYNC_REMOTE_ABSENT,
                    "La nube no tiene la carpeta del proyecto: no se ha subido nada.",
                    "Revisa la cuenta y la carpeta del remoto.",
                )
            )
        for problem, error in _PROBLEMS.items():
            if any(item.problem is problem for item in self.items):
                self.pending = {
                    i.path: i.problem.value if i.problem else "not_attempted" for i in self.items
                }
                raise self._failed(error)

    def _apply(self) -> None:
        if not self.items:
            return
        self.sender.local.sweep(self.order.push.unit)
        for item in self.items:
            if item.action is Action.UPLOAD:
                difference = Difference(item.path, Change.PUSH, item.state, None, BaseRelation.NONE)
                reason = self.sender.upload(difference)
                # It may be in the cloud, verified, and have changed here afterwards.
                if reason and item.path not in self.sender.uploaded:
                    self.pending[item.path] = reason
                    continue
            self._unmark(item)
        self.sender.book.save()

    def _unmark(self, item: Item) -> None:
        """Only with the file listed in the cloud as the mark says, at this moment."""
        part, name = locate(self.sender.order.parts, item.path)
        now = remote_state(self.cloud, part.folder, name)
        if now is None or now.sha256 != item.mark.sha256:
            self.pending[item.path] = "verify_failed"
            if item.action is Action.UNMARK:
                self.gone.add(item.path)
            return
        if item.action is Action.UNMARK and self.looked.local.get(item.path) == now:
            self.sender.book.files[item.path] = now
        if self.record(item):
            self.pending[item.path] = "not_recorded"
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                "El archivo está en la nube, pero no se ha podido anotar en el historial.",
                "Revisa la carpeta `events` del proyecto y repite la orden: no se sube otra vez.",
            )
        self.restored.append(item.path)

    def _left(self, reason: str) -> None:
        for item in self.items:
            if item.path not in self.restored:
                self.pending.setdefault(item.path, self.sender.pending.get(item.path, reason))

    def _data(self) -> dict[str, Any]:
        files = [
            {
                "path": i.path,
                "video_id": i.video_id,
                "action": i.action.value,
                "size_bytes": i.state.size_bytes if i.state else 0,
            }
            for i in self.items
            if i.action
        ]
        kept = self.sender.kept_in
        return {
            "configured": True,
            "unit": self.order.push.unit,
            "changed": bool(self.sender.uploaded) or self.sender.altered or bool(self.restored),
            "videos": list(dict.fromkeys(self.order.videos)),
            "plan": {
                "files": files,
                "total_bytes": sum(f["size_bytes"] for f in files if f["action"] == "upload"),
            },
            "uploaded": self.sender.uploaded,
            "restored": self.restored,
            "pending": [
                {"path": shown_path(p), "reason": r} | ({"kept_in": kept[p]} if p in kept else {})
                for p, r in sorted(self.pending.items())
            ],
        }

    def _warnings(self) -> tuple[WarningInfo, ...]:
        found = warnings(self.looked)
        if not self.sender.book.synced:
            found.append(
                WarningInfo(
                    WRITE_NOT_SYNCED,
                    "La base está escrita, pero no se ha podido asegurar en disco.",
                )
            )
        return tuple(found)

    def _text(self) -> str:
        data = self._data()
        files = data["plan"]["files"]
        if not files:
            lines = ["No hay nada que volver a subir."]
        elif self.order.push.execute:
            lines = [f"De vuelta en la nube {len(self.restored)} de {len(files)} archivos."]
        else:
            lines = [
                f"Plan (no se sube nada sin `--execute`): {len(files)} archivos, "
                f"{data['plan']['total_bytes']} bytes por subir."
            ]
        lines += [
            f"  {f['action']} {printable(f['path'])} ({f['size_bytes']} bytes)" for f in files
        ]
        if data["pending"]:
            lines.append("Sin recuperar:")
            lines += [f"  {printable(i['path'])} ({i['reason']})" for i in data["pending"]]
        return "\n".join(lines)

    def _result(self) -> CommandResult:
        return CommandResult(
            data=self._data(),
            text=self._text(),
            warnings=self._warnings(),
            executed=self.order.push.execute,
        )

    def _failed(self, error: ErrorInfo, paths: list[str] | None = None) -> CommandError:
        """`paths` are those that stop the order, if they are not the pending ones."""
        data = self._data()
        data["warnings"] = [{"code": w.code, "message": w.message} for w in self._warnings()]
        if paths is None:
            paths = [item["path"] for item in data["pending"]]
        return CommandError(
            error.code,
            error.message,
            error.hint,
            retryable=error.retryable,
            details={"paths": paths[:20]},
            data=data,
            text=self._text(),
        )
