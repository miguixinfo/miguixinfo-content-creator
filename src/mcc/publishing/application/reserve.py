"""The reserve: what goes out when a day is empty (story 5.5, E05-REQ-10)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from mcc.publishing.application.credential import with_warnings
from mcc.publishing.application.draft import Order
from mcc.publishing.application.preflight import Examination
from mcc.publishing.application.queue import Queue, Turn
from mcc.publishing.domain.publication import Status, taken_back
from mcc.publishing.domain.queue import Entry
from mcc.shared.api import (
    REVISION_CONFLICT,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)


@dataclass(frozen=True)
class Reserves:
    queue: Queue
    # The draft as `mcc publish schedule` would leave it for now, with all its checks. Not written.
    scheduled: Callable[[Order], Mapping[str, Any]]
    # The video is no longer a reserve: (project, video, actor, request).
    used: Callable[[str, str, Actor, str], CommandResult]

    def fill(
        self, turn: Turn, account_id: str, actor: Actor, request_id: str
    ) -> tuple[Turn, tuple[WarningInfo, ...]]:
        """The turn with the reserve as what is due, only for a gap of the day.

        Nothing is written: a reserve left in the queue would go out later as any other one.
        It is scheduled in the same write that opens its attempt.
        """
        found = self.queue.reserve(account_id)
        warnings = tuple(
            WarningInfo(
                "RESERVE_NOT_READY",
                f"La reserva {video_id} de «{project_id}» no puede salir: {', '.join(codes)}.",
            )
            for project_id, video_id, codes in found.lacking
        )
        if found.unreadable:
            said = f"Vídeos que no se han podido leer, por si son reserva: {found.unreadable}."
            warnings += (WarningInfo("RESERVE_UNREADABLE", said),)
        if found.video is None:
            if not warnings:
                said = "El día está vacío y no hay ningún vídeo de reserva."
                warnings = (WarningInfo("RESERVE_MISSING", said),)
            return turn, warnings
        try:
            return self._chosen(found.video, account_id, actor, request_id), warnings
        except CommandError as error:
            raise with_warnings(error, warnings) from None

    def _chosen(
        self, video: tuple[str, str], account_id: str, actor: Actor, request_id: str
    ) -> Turn:
        project_id, video_id = video
        order = Order(project_id, video_id, account_id, actor, request_id, dry_run=True)
        document = dict(self.scheduled(order))
        # Choosing takes a while, and another run may have filled the day meanwhile.
        again = self.queue.turn(account_id)
        if not again.gap:
            raise CommandError(
                REVISION_CONFLICT,
                "La cola ha cambiado mientras se elegía la reserva.",
                "No se ha enviado nada. Repite la orden.",
            )
        chosen = Entry(project_id, True, document)
        return replace(again, chosen=chosen, found=Examination((), (), document))

    def spend(
        self, project_id: str, video_id: str, actor: Actor, request_id: str
    ) -> tuple[WarningInfo, ...]:
        """E05-REQ-10.3, once the video is out, whether or not it was chosen for being one."""
        try:
            result = self.used(project_id, video_id, actor, request_id)
        except CommandError as error:
            said = f"{video_id} ha salido y sigue marcado como reserva: {error.message}"
            return (WarningInfo("RESERVE_NOT_CLEARED", said),)
        if not result.data["changed"]:
            return result.warnings
        said = f"{video_id} ha salido y ya no es reserva: hay que reponerla."
        return (WarningInfo("RESERVE_USED", said), *result.warnings)


def was_draft(stored: Mapping[str, Any], scheduled: Mapping[str, Any]) -> bool:
    """Whether what is stored is the draft that the reserve was chosen from."""
    return stored["status"] == Status.DRAFT and taken_back(stored) == taken_back(scheduled)
