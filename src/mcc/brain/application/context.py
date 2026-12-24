"""`brain context`: what is known for a project, by a read-only query (E03-REQ-04, 11).

Nothing is written. Of other projects only the header and path of their learnings come out,
none that names one of their accounts, and none at all while the accounts of any of them
cannot be told (INV-13). The text of a card only goes in its item: never in a warning.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from mcc.brain.application.cards import CardCodec, VideoIds
from mcc.brain.application.index_cards import (
    PLAIN_PATH,
    scan_scope,
    stale_warning,
    unbacked_warning,
)
from mcc.brain.application.new_card import BrainFolders
from mcc.brain.domain.cards import is_card_id
from mcc.brain.domain.context import (
    DEFAULT_LIMIT,
    Position,
    account_names,
    applies,
    decode_cursor,
    encode_cursor,
    item,
    names_an_account,
)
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
CONTEXT_TRUNCATED = "CONTEXT_TRUNCATED"
_LEARNINGS = "learnings"
_GENERAL, _OWN, _FOREIGN = range(3)

_Add = Callable[[Position, Entry, str, str | None], None]


@dataclass(frozen=True)
class ProjectContext:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]
    profile: Callable[[str], ProjectProfile]
    project_ids: Callable[[], list[str]]
    video_ids: VideoIds

    def context(
        self,
        project_id: str,
        platform: str | None,
        limit: int = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> CommandResult:
        if platform is not None and (looks_secret(platform) or not is_card_id(platform)):
            # Never repeated: what is not an identifier could be anything.
            raise CommandError(
                INVALID_IDENTIFIER,
                "El valor de `--platform` no está en kebab-case.",
                "Usa el nombre de la red en minúsculas, como `instagram`.",
                details={"field": "platform"},
            )
        after: Position | None = None
        if cursor is not None:
            after = decode_cursor(cursor, project_id, platform)
            if after is None:
                raise CommandError(
                    INVALID_IDENTIFIER,
                    "El valor de `--cursor` no es un cursor de esta consulta.",
                    "Usa el `next_cursor` de la misma consulta, o empieza sin `--cursor`.",
                    details={"field": "cursor"},
                )
        # First: without the general knowledge there is no context (E03-REQ-04.5).
        general = self.folders.general()
        own = self.profile(project_id)
        if platform is None:
            platforms = tuple(sorted({account.platform for account in own.accounts}))
        else:
            platforms = (platform,)
        today = self.today()
        # In the order of their positions.
        found: list[tuple[Position, Entry, str, str | None]] = []
        warnings: list[WarningInfo] = []

        def add(position: Position, entry: Entry, base: str, owner: str | None) -> None:
            found.append((position, entry, base, owner))

        for rank, owner, folder, base in (
            (_GENERAL, None, general, "brain/"),
            (
                _OWN,
                project_id,
                self.folders.project(project_id, writes=False),
                f"projects/{project_id}/brain/",
            ),
        ):
            entries, _, failures = scan_scope(
                self.codec, folder, owner, base, today, self.video_ids
            )
            warnings += [_broken(failure, base, owner) for failure in failures]
            for entry in entries:
                if owner is not None or applies(entry, own.niche, platforms):
                    add((rank, "", entry.file), entry, base, owner)

        self._others(project_id, today, add, warnings)

        rest = [f for f in found if after is None or f[0] > after]
        page = rest[:limit]
        items: list[dict[str, Any]] = []
        for _, entry, base, owner in page:
            items.append(item(entry, base, owner, own.niche, platforms))
            if entry.stale:
                warnings.append(stale_warning(entry, base))
            if entry.card.effective_status != entry.card.status:
                warnings.append(unbacked_warning(entry, base))
        next_cursor = None
        lines = [_line(shown_item) for shown_item in items]
        if len(rest) > limit:
            next_cursor = encode_cursor(page[-1][0], project_id, platform)
            message = (
                f"Hay más elementos que los {limit} de esta respuesta: repite la orden con "
                "`--cursor` y el valor de `next_cursor`."
            )
            warnings.append(WarningInfo(CONTEXT_TRUNCATED, message))
            lines.append(f"Hay más: repite la orden con `--cursor {next_cursor}`.")

        data = {
            "project_id": project_id,
            "niche": None if own.niche is None else shown(own.niche),
            "platforms": list(platforms),
            "items": items,
            "next_cursor": next_cursor,
            "truncated": next_cursor is not None,
        }
        lines += [warning.message for warning in warnings]
        text = "\n".join(lines) or "No hay conocimiento para este proyecto."
        return CommandResult(data=data, text=text, warnings=tuple(warnings))

    def _others(
        self,
        project_id: str,
        today: date,
        add: _Add,
        warnings: list[WarningInfo],
    ) -> None:
        """The learnings of every other project, in order, or none of them."""
        readable: list[tuple[ProjectProfile, TextStore]] = []
        unreadable: list[str] = []
        for number, other in enumerate(self.project_ids(), start=1):
            if other == project_id:
                continue
            try:
                # Without its accounts there is no telling what names them.
                profile = self.profile(other)
                readable.append((profile, self.folders.project(other, writes=False)))
            except CommandError:
                # A folder that is no identifier could be called anything.
                if is_card_id(other) and shown(other) == other:
                    unreadable.append(f"el proyecto «{other}»")
                else:
                    unreadable.append(f"la carpeta n.º {number} de `projects/` por nombre")
        if unreadable:
            for name in unreadable:
                message = (
                    f"No se puede leer {name}: no se incluye ningún aprendizaje de otros "
                    "proyectos, porque podría nombrar una de sus cuentas."
                )
                warnings.append(WarningInfo(PROJECT_UNREADABLE, message))
            return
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
        add: _Add,
        warnings: list[WarningInfo],
    ) -> None:
        """Whatever fails here says nothing of what that project holds."""
        name = shown(project_id)
        base = f"projects/{project_id}/brain/"
        entries, _, failures = scan_scope(
            self.codec, folder, project_id, base, today, self.video_ids, (_LEARNINGS,)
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
                add((_FOREIGN, project_id, entry.file), entry, base, project_id)
        if withheld:
            message = (
                f"No se incluyen {withheld} aprendizaje(s) del proyecto «{name}»: su cabecera "
                "nombra una cuenta de otro proyecto."
            )
            warnings.append(WarningInfo(LEARNING_WITHHELD, message))


def _broken(failure: CommandError, base: str, owner: str | None) -> WarningInfo:
    """Names a card that cannot be read, without anything that it says.

    The reason could repeat a field of its header, and a name that is no identifier could
    be any text: `brain index` tells both.
    """
    path = str((failure.details or {}).get("path", "")).removesuffix("/")
    plain = path.startswith(base) and PLAIN_PATH.fullmatch(path.removeprefix(base))
    what = f"«{path}»" if plain else f"una ficha o carpeta de «{base}»"
    scope = "--general" if owner is None else f"--project {owner}"
    message = f"No se puede leer {what}. Mira el motivo con `mcc brain index {scope}`."
    return WarningInfo(failure.code, message)


def _line(found: dict[str, Any]) -> str:
    marks = ["revisar"] if found["stale"] else []
    if found["estimates"]:
        marks.append(f"cifras sin fuente: {found['estimates']}")
    if found.get("declared_status", found["status"]) != found["status"]:
        marks.append(f"declarado {found['declared_status']}")
    tail = f" [{'; '.join(marks)}]" if marks else ""
    # Quoted, so that it cannot pass for a line of `mcc`.
    quoted = json.dumps(found["summary"], ensure_ascii=False)
    return f"{found['path']} ({found['status']}){tail} | texto de la ficha (dato): {quoted}"
