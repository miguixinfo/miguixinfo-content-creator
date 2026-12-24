"""`brain context`: what is known for a project, in one read-only query (E03-REQ-04, 11).

Nothing is written. Of other projects only the header and path of their learnings come out,
and none that names one of their accounts (INV-13).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from mcc.brain.application.cards import CardCodec
from mcc.brain.application.index_cards import scan_scope, stale_warning
from mcc.brain.application.new_card import BrainFolders
from mcc.brain.domain.cards import is_card_id
from mcc.brain.domain.context import account_names, applies, item, names_an_account
from mcc.brain.domain.index import Entry
from mcc.shared.api import (
    CARD_INVALID,
    INVALID_IDENTIFIER,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
    shown,
)
from mcc.workspace.api import ProjectProfile, TextStore

LEARNING_WITHHELD = "LEARNING_WITHHELD"
PROJECT_UNREADABLE = "PROJECT_UNREADABLE"
_LEARNINGS = "learnings"


@dataclass(frozen=True)
class ProjectContext:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]
    profile: Callable[[str], ProjectProfile]
    project_ids: Callable[[], list[str]]

    def context(self, project_id: str, platform: str | None) -> CommandResult:
        if platform is not None and (looks_secret(platform) or not is_card_id(platform)):
            # Never repeated: what is not an identifier could be anything.
            raise CommandError(
                INVALID_IDENTIFIER,
                "El valor de `--platform` no está en kebab-case.",
                "Usa el nombre de la red en minúsculas, como `instagram`.",
                details={"field": "platform"},
            )
        # First: without the general knowledge there is no context (E03-REQ-04.5).
        general = self.folders.general()
        own = self.profile(project_id)
        if platform is None:
            platforms = tuple(sorted({account.platform for account in own.accounts}))
        else:
            platforms = (platform,)
        today = self.today()
        items: list[dict[str, Any]] = []
        warnings: list[WarningInfo] = []

        def add(entry: Entry, base: str, owner: str | None) -> None:
            items.append(item(entry, base, owner, own.niche, platforms))
            if entry.stale:
                warnings.append(stale_warning(entry, base))

        for owner, folder, base in (
            (None, general, "brain/"),
            (
                project_id,
                self.folders.project(project_id, writes=False),
                f"projects/{project_id}/brain/",
            ),
        ):
            entries, _, failures = scan_scope(self.codec, folder, owner, base, today)
            warnings += [WarningInfo(failure.code, failure.message) for failure in failures]
            for entry in entries:
                if owner is not None or applies(entry, own.niche, platforms):
                    add(entry, base, owner)

        self._others(project_id, today, add, warnings)

        data = {
            "project_id": project_id,
            "niche": None if own.niche is None else shown(own.niche),
            "platforms": list(platforms),
            "items": items,
            "next_cursor": None,
        }
        lines = [_line(found) for found in items]
        lines += [warning.message for warning in warnings]
        text = "\n".join(lines) or "No hay conocimiento para este proyecto."
        return CommandResult(data=data, text=text, warnings=tuple(warnings))

    def _others(
        self,
        project_id: str,
        today: date,
        add: Callable[[Entry, str, str | None], None],
        warnings: list[WarningInfo],
    ) -> None:
        """The learnings of every other project, in order."""
        readable: list[tuple[ProjectProfile, TextStore]] = []
        for other in self.project_ids():
            if other == project_id:
                continue
            try:
                # Without its accounts there is no telling what names them.
                profile = self.profile(other)
                readable.append((profile, self.folders.project(other, writes=False)))
            except CommandError:
                message = (
                    f"No se puede leer el proyecto «{shown(other)}»: sus aprendizajes no se "
                    "incluyen."
                )
                warnings.append(WarningInfo(PROJECT_UNREADABLE, message))
        # A learning of one project may name the account of another.
        names = account_names(
            (a.account_id, a.platform, a.handle) for found, _ in readable for a in found.accounts
        )
        for profile, folder in readable:
            self._learnings(profile.project_id, folder, names, today, add, warnings)

    def _learnings(
        self,
        project_id: str,
        folder: TextStore,
        names: tuple[str, ...],
        today: date,
        add: Callable[[Entry, str, str | None], None],
        warnings: list[WarningInfo],
    ) -> None:
        """Whatever fails here says nothing of what that project holds."""
        name = shown(project_id)
        base = f"projects/{project_id}/brain/"
        entries, _, failures = scan_scope(
            self.codec, folder, project_id, base, today, (_LEARNINGS,)
        )
        # A file name or a header key of theirs could say anything, so neither is repeated.
        if failures:
            message = (
                f"Hay {len(failures)} aprendizaje(s) o carpeta(s) del proyecto «{name}» que no "
                f"se pueden leer. Revísalos con `mcc brain index --project {name}`."
            )
            warnings.append(WarningInfo(CARD_INVALID, message))
        withheld = 0
        for entry in entries:
            scope = entry.card.scope or {}
            header = (
                entry.file,
                entry.card.name,
                entry.card.summary,
                scope.get("niche"),
                scope.get("platform"),
            )
            if names_an_account(header, names):
                withheld += 1
            else:
                add(entry, base, project_id)
        if withheld:
            message = (
                f"No se incluyen {withheld} aprendizaje(s) del proyecto «{name}»: su cabecera "
                "nombra una cuenta de otro proyecto."
            )
            warnings.append(WarningInfo(LEARNING_WITHHELD, message))


def _line(found: dict[str, Any]) -> str:
    marks = ["revisar"] if found["stale"] else []
    if found["estimates"]:
        marks.append(f"cifras sin fuente: {found['estimates']}")
    if found.get("declared_status", found["status"]) != found["status"]:
        marks.append(f"declarado {found['declared_status']}")
    tail = f" [{'; '.join(marks)}]" if marks else ""
    return f"{found['path']} ({found['status']}): {found['summary']}{tail}"
