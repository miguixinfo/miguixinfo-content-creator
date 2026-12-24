"""The `INDEX.md` of a scope: where its cards go, what is marked and how (E03-REQ-03.5).

It carries no date of its own, so that repeating the order leaves it as it was.
"""

import re
from dataclasses import dataclass
from typing import Final

from mcc.brain.domain.cards import Card, CardType

# The subfolders of a scope and the type of what each holds.
_GENERAL: Final = {
    "methods": CardType.METHOD,
    "niches": CardType.NICHE,
    "platforms": CardType.PLATFORM,
    "tools": CardType.TOOL,
}
_PROJECT: Final = {
    "learnings": CardType.LEARNING,
    "platforms": CardType.PLATFORM,
    "tools": CardType.TOOL,
}
_PROJECT_FILES: Final = {"niche.md": CardType.NICHE, "voice.md": CardType.VOICE}
# Every folder that holds cards in some scope: the empty one is the root.
GROUPS: Final = ("", *sorted({*_GENERAL, *_PROJECT}))

# The only folder of a `brain/` whose Markdown is not looked at.
TEMPLATES: Final = "templates"

# `<` and `&` become entities, so that no tag or comment opens; the rest is escaped.
_ESCAPES: Final = str.maketrans(
    {"&": "&amp;", "<": "&lt;", "\\": "\\\\", "|": "\\|", "`": "\\`", "[": "\\[", "]": "\\]"}
    | {mark: "\\" + mark for mark in "*_~"}
)
# What Markdown would turn into a link with nothing around it.
_BARE_URL: Final = re.compile(r":(?=//)|(?<=www)\.", re.IGNORECASE)


@dataclass(frozen=True)
class Entry:
    """A valid card of the index. `file` is its path inside `brain/`."""

    file: str
    card: Card
    stale: bool
    # The lines of the file with a figure without source.
    estimates: tuple[int, ...]


def type_of(file: str, in_project: bool) -> CardType | None:
    """The type of the card at that place, or None if no card of the scope goes there."""
    group, _, name = file.rpartition("/")
    if not group:
        return _PROJECT_FILES.get(name) if in_project else None
    return (_PROJECT if in_project else _GENERAL).get(group)


def cell(text: str) -> str:
    """One line of plain text for a cell of a Markdown table."""
    text = re.sub(r"\s", " ", text)
    escaped = "".join(c for c in text if c.isprintable()).translate(_ESCAPES)
    return _BARE_URL.sub(r"\\\g<0>", escaped)


def row(entry: Entry) -> str:
    card = entry.card
    marks = ["revisar"] if entry.stale else []
    if card.effective_status != card.status:
        marks.append(f"declarado {card.status}, sin pruebas")
    if entry.estimates:
        word = "línea" if len(entry.estimates) == 1 else "líneas"
        marks.append(f"estimación ({word} {', '.join(map(str, entry.estimates))})")
    cells = (
        card.card_type.value,
        f"[{cell(card.name)}]({entry.file})",
        card.effective_status,
        card.updated.isoformat(),
        cell(card.summary),
        "; ".join(marks),
    )
    return f"| {' | '.join(cells)} |"


def render(rows: list[str], project_id: str | None) -> str:
    title = "# Índice del cerebro" + ("" if project_id is None else f" de {project_id}")
    table = [
        "| Tipo | Ficha | Estado | Actualizada | Resumen | Avisos |",
        "| --- | --- | --- | --- | --- | --- |",
        *rows,
    ]
    lines = [
        title,
        "",
        "<!-- Lo genera `mcc brain index`: no lo edites a mano. -->",
        "",
        *(table if rows else ["No hay fichas."]),
    ]
    return "\n".join(lines) + "\n"
