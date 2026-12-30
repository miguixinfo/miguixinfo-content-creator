"""Taking back what is too late to go out on its own (story 5.5, E05-REQ-09)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mcc.publishing.application.draft import Codec
from mcc.publishing.application.queue import Queue
from mcc.publishing.domain.publication import EXPIRED, Status, taken_back
from mcc.publishing.domain.queue import Entry
from mcc.shared.api import MANIFEST_INVALID, REVISION_CONFLICT, Actor, CommandError, WarningInfo
from mcc.workspace.api import ProjectChange, TextStore, sync_warnings


@dataclass(frozen=True)
class Retired:
    publications: list[dict[str, Any]]
    warnings: tuple[WarningInfo, ...]


@dataclass(frozen=True)
class Retiring:
    queue: Queue
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec

    def retire(self, account_id: str, actor: Actor, request_id: str) -> Retired:
        """It uses no network."""
        retired: list[dict[str, Any]] = []
        warnings: tuple[WarningInfo, ...] = ()
        for entry in self.queue.expired(account_id):
            publication = entry.publication
            name, was_at = publication["publication_id"], publication["scheduled_at"]
            try:
                noted = self._retire(entry, account_id, actor, request_id)
            except CommandError as error:
                # One that cannot be written, as in an archived project, does not stop the rest.
                said = f"{name} ha caducado y no se ha podido retirar: {error.message}"
                warnings += (WarningInfo("PUBLICATION_NOT_RETIRED", said),)
                continue
            said = f"{name} ha caducado y vuelve a borrador: era para {was_at}. Dale otra hora."
            warnings += (WarningInfo("PUBLICATION_EXPIRED", said), *noted)
            retired.append(
                {
                    "project_id": entry.project_id,
                    "publication_id": name,
                    "video_id": publication["video_id"],
                    "scheduled_at": was_at,
                }
            )
        return Retired(retired, warnings)

    def _retire(
        self, entry: Entry, account_id: str, actor: Actor, request_id: str
    ) -> tuple[WarningInfo, ...]:
        before, name = entry.publication, f"{account_id}.json"
        if before["account_id"] != account_id:
            raise CommandError(
                MANIFEST_INVALID, "Su archivo dice que es de otra cuenta.", "Corrígelo a mano."
            )
        store = self.folder(entry.project_id, before["video_id"], True)
        content = store.read(name)
        if content is None or self.codec.parse(name, content) != before:
            raise CommandError(
                REVISION_CONFLICT, "Ha cambiado mientras se comprobaba.", "Repite la orden."
            )
        written = store.write(name, self.codec.dump(name, taken_back(before)), content)
        change = ProjectChange(
            EXPIRED,
            before["publication_id"],
            Status.SCHEDULED.value,
            Status.DRAFT.value,
            actor,
            request_id,
            reason=f"Su hora era {before['scheduled_at']} y ya no sale sola.",
        )
        try:
            noted = self.note(entry.project_id, change)
        except CommandError as error:
            # The manifest rules (E02-REQ-06.2).
            noted = (WarningInfo("EVENT_NOT_RECORDED", error.message),)
        return (*sync_warnings(written), *noted)
