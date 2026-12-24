"""Bring in one card of another system, only if it is not there yet (E03-REQ-01)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from mcc.brain.application.cards import BadCard, CardCodec, read_card
from mcc.brain.application.new_card import BrainFolders
from mcc.brain.domain.cards import AdoptedCard, CardSeed, card_file, is_card_id
from mcc.shared.api import BRAIN_NOT_FOUND, PROJECT_NOT_FOUND, CommandError
from mcc.workspace.api import TextStore

# What a card may weigh (`knowledge-card`).
MAX_BYTES = 256 * 1024


@dataclass(frozen=True)
class AdoptCard:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]

    def adopt(self, seed: CardSeed, write: bool, dry_run: bool) -> AdoptedCard:
        """A card that is already there is never written over."""
        if not is_card_id(seed.card_id):
            return AdoptedCard("excluded", seed.path, "invalid_file_name")
        content = self.codec.render(seed.header(), seed.body)
        if len(content) > MAX_BYTES:
            return AdoptedCard("excluded", seed.path, "too_large")
        try:
            read_card(self.codec, content, seed.path, seed.card_type, seed.project_id, self.today())
        except CommandError as error:
            field = error.details.get("field")
            return AdoptedCard("excluded", seed.path, "invalid_field", field)

        file = card_file(seed.card_type, seed.card_id, seed.project_id is not None)
        folder = self._folder(seed, write, dry_run)
        existing = None if folder is None else folder.read(file)
        if existing is not None:
            return self._compare(seed, existing, content)
        if not write:
            return AdoptedCard("pending", seed.path)
        if folder is not None and folder.archived:
            return AdoptedCard("excluded", seed.path, "project_archived")
        if dry_run:
            if folder is not None:
                folder.check(file)
            return AdoptedCard("imported", seed.path)
        assert folder is not None  # only a dry run or a pending card goes without one
        written = folder.write(file, content, None)
        return AdoptedCard("imported", seed.path, changed=written.changed, synced=written.synced)

    def _folder(self, seed: CardSeed, write: bool, dry_run: bool) -> TextStore | None:
        """None if the folder is not there yet and nothing has to be written in it."""
        try:
            if seed.project_id is None:
                return self.folders.general()
            return self.folders.project(seed.project_id, writes=not dry_run)
        except CommandError as error:
            absent = (error.code == BRAIN_NOT_FOUND and not write) or (
                error.code == PROJECT_NOT_FOUND and dry_run
            )
            if absent:
                return None
            raise

    def _compare(self, seed: CardSeed, existing: bytes, wanted: bytes) -> AdoptedCard:
        if existing == wanted:
            return AdoptedCard("existing", seed.path)
        try:
            origin = self.codec.parse(existing).header.get("legacy")
        except BadCard:
            return AdoptedCard("conflict", seed.path, "destination_unreadable")
        if not isinstance(origin, dict) or origin.get("path") != seed.source_path:
            return AdoptedCard("conflict", seed.path, "not_imported_by_mcc")
        changed = origin.get("sha256") != seed.source_sha256
        return AdoptedCard("source_changed" if changed else "kept_changed", seed.path)
