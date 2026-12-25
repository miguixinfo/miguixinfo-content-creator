"""Write down one publication that another system made or holds. Nothing is ever sent.

One checked, create-only write per publication, so an interrupted import leaves whole
documents and repeating it adds only what is missing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from mcc.publishing.application.draft import Codec, Order
from mcc.publishing.domain.adoption import Adopted, Legacy, merge
from mcc.shared.api import MANIFEST_INVALID, CommandError, WarningInfo
from mcc.workspace.api import ProjectChange, TextStore

IMPORTED: Final = "publication.imported"
REFRESHED: Final = "publication.import_refreshed"


@dataclass(frozen=True)
class Adopting:
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec
    new_publication_id: Callable[[], str]

    def adopt(self, order: Order, seed: Legacy) -> Adopted:
        store = self.folder(order.project_id, order.video_id, not order.dry_run)
        name = f"{order.account_id}.json"
        content = store.read(name)
        previous = None if content is None else self.codec.parse(name, content)
        if previous is not None and (previous["video_id"], previous["account_id"]) != (
            order.video_id,
            order.account_id,
        ):
            raise CommandError(
                MANIFEST_INVALID,
                f"«{name}» es de otro vídeo o de otra cuenta.",
                "Corrige el archivo a mano.",
                details={"path": name},
            )
        outcome, document = merge(
            previous,
            seed,
            publication_id=self.new_publication_id(),
            video_id=order.video_id,
            account_id=order.account_id,
        )
        if document is None:
            return Adopted(outcome, None, None)
        status = document["status"]
        identifier = None if previous is None and order.dry_run else document["publication_id"]
        identified = document["sha256"] is not None or bool(document.get("owner_confirmation"))
        unwritten = Adopted(outcome, status, identifier, identified=identified)
        if document == previous:
            return unwritten
        data = self.codec.dump(name, document)
        if order.dry_run:
            store.check(name)
            return unwritten
        written = store.write(name, data, content)
        warnings: tuple[WarningInfo, ...] = ()
        if written.changed:
            change = ProjectChange(
                IMPORTED if previous is None else REFRESHED,
                document["publication_id"],
                "none" if previous is None else previous["status"],
                status,
                order.actor,
                order.request_id,
            )
            warnings = self.note(order.project_id, change)
        return Adopted(
            outcome, status, identifier, written.changed, written.synced, not warnings, identified
        )
