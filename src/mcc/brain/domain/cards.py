"""A knowledge card: its types, scopes, states and terms (E03-REQ-03, 06; INV-9.1)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any, Final

from mcc.brain.domain.grade import UNTRIED, effective_status


class CardType(StrEnum):
    METHOD = "method"
    PLATFORM = "platform"
    TOOL = "tool"
    NICHE = "niche"
    VOICE = "voice"
    LEARNING = "learning"


GENERAL_TYPES: Final = (CardType.METHOD, CardType.PLATFORM, CardType.TOOL, CardType.NICHE)
PROJECT_TYPES: Final = (
    CardType.NICHE,
    CardType.VOICE,
    CardType.PLATFORM,
    CardType.TOOL,
    CardType.LEARNING,
)
# Requirements, prices and rules age; a learning never does (E03-REQ-06.1).
EXPIRING: Final = frozenset({CardType.PLATFORM, CardType.TOOL, CardType.NICHE})
MAX_TERM_DAYS: Final = 90

_IN_USE: Final = ("por-decidir", "en-uso", "descartada")
# The first state of each type is the one a new card is born in.
STATES: Final[Mapping[CardType, tuple[str, ...]]] = {
    CardType.METHOD: _IN_USE,
    CardType.PLATFORM: _IN_USE,
    CardType.TOOL: _IN_USE,
    CardType.VOICE: _IN_USE,
    CardType.NICHE: ("candidato", "probando", "activo", "descartado"),
    CardType.LEARNING: ("hipotesis", "indicio", "probado", "descartado"),
}


@dataclass(frozen=True)
class CardSeed:
    """A card written by another system, to bring in as it is."""

    card_type: CardType
    card_id: str
    # None for the general scope.
    project_id: str | None
    name: str
    status: str
    updated: str
    summary: str
    body: str
    # The path of the source and the SHA-256 of what it held.
    source_path: str
    source_sha256: str
    # Of a learning.
    platform: str | None = None
    niche: str | None = None

    @property
    def path(self) -> str:
        """Where it goes: in the repository or, for a project, from the root of the store."""
        file = card_file(self.card_type, self.card_id, self.project_id is not None)
        return ("" if self.project_id is None else f"projects/{self.project_id}/") + f"brain/{file}"

    def header(self) -> dict[str, Any]:
        header: dict[str, Any] = {
            "schema_version": 1,
            "name": self.name,
            "status": self.status,
            "updated": self.updated,
            "summary": self.summary,
        }
        if self.card_type == CardType.LEARNING:
            header["scope"] = {
                "project_id": self.project_id,
                "platform": self.platform,
                "niche": self.niche,
            }
        return header | {"legacy": {"path": self.source_path, "sha256": self.source_sha256}}


@dataclass(frozen=True)
class AdoptedCard:
    """What happened to one card.

    `outcome` is `imported`, `existing`, `kept_changed`, `source_changed`, `conflict`,
    `pending` (not there and not to be written) or `excluded`; `reason` says why for the
    last two and for `conflict`.
    """

    outcome: str
    path: str
    reason: str | None = None
    # The header field that is not valid.
    field: str | None = None
    changed: bool = False
    synced: bool = True


@dataclass(frozen=True)
class Card:
    card_type: CardType
    name: str
    status: str
    updated: date
    summary: str
    expires_after_days: int | None
    scope: Mapping[str, str | None] | None
    body: str
    # The line of the file where the body starts, counted from 1.
    first_body_line: int
    # The line of the header that says the summary.
    summary_line: int = 1
    # The proofs of the grades of a learning, oldest first.
    evidence: tuple[Mapping[str, Any], ...] = ()
    # A video of the proofs of the grade is not in the project.
    videos_missing: bool = False

    @property
    def effective_status(self) -> str:
        """What the status is worth: a grade of a learning needs its proof (E03-REQ-10.9)."""
        if self.card_type != CardType.LEARNING:
            return self.status
        if self.videos_missing:
            return UNTRIED
        return effective_status(self.status, self.scope or {}, self.evidence)


def header_problem(
    header: Mapping[str, Any], card_type: CardType, project_id: str | None, today: date
) -> tuple[str, str] | None:
    """The field and reason why a well-formed header is not valid for its type and place."""
    if header["status"] not in STATES[card_type]:
        return "status", f"los estados de este tipo son {', '.join(STATES[card_type])}"
    try:
        updated = date.fromisoformat(header["updated"])
    except ValueError:
        return "updated", "no es una fecha que exista"
    if updated > today:
        return "updated", "es una fecha futura"
    term = header.get("expires_after_days")
    if card_type in EXPIRING and term is not None and term > MAX_TERM_DAYS:
        return "expires_after_days", f"el plazo máximo de este tipo es {MAX_TERM_DAYS} días"
    scope = header.get("scope")
    if card_type != CardType.LEARNING and header.get("evidence") is not None:
        return "evidence", "solo lo llevan los aprendizajes"
    if card_type != CardType.LEARNING:
        return None if scope is None else ("scope", "solo lo llevan los aprendizajes")
    if scope is None:
        return "scope", "un aprendizaje dice a qué proyecto pertenece"
    if scope["project_id"] != project_id:
        return "scope.project_id", "no es el proyecto que guarda la ficha"
    return None


def is_stale(card_type: CardType, updated: date, term: int | None, today: date) -> bool:
    """E03-REQ-06: older than its term, which is 90 days for what expires."""
    if card_type == CardType.LEARNING:
        return False
    if term is None:
        term = MAX_TERM_DAYS if card_type in EXPIRING else None
    return term is not None and (today - updated).days > term


# A file name and a scope value, so that neither ever holds a separator.
ID_PATTERN: Final = r"^[a-z0-9]+(-[a-z0-9]+)*$"
ID_LENGTH: Final = 64
_FOLDERS: Final[Mapping[CardType, str]] = {
    CardType.METHOD: "methods",
    CardType.PLATFORM: "platforms",
    CardType.TOOL: "tools",
    CardType.NICHE: "niches",
    CardType.LEARNING: "learnings",
}


def is_card_id(value: str) -> bool:
    return len(value) <= ID_LENGTH and re.fullmatch(ID_PATTERN, value) is not None


def card_file(card_type: CardType, card_id: str, in_project: bool) -> str:
    """Where a card goes in its `brain/`. A project has one niche and one voice."""
    if card_type == CardType.VOICE or (in_project and card_type == CardType.NICHE):
        return f"{card_type}.md"
    return f"{_FOLDERS[card_type]}/{card_id}.md"
