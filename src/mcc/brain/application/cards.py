"""Read one card, or say which file and field are wrong (E03-REQ-03.6, 03.8)."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Protocol

from mcc.brain.domain.cards import Card, CardType, header_problem
from mcc.brain.domain.grade import UNTRIED, backing_videos
from mcc.shared.api import CARD_INVALID, CommandError, looks_secret

CREDENTIAL = "contiene un texto con forma de credencial; escribe solo su nombre"
FIX_FILE = "Corrige el archivo a mano; mcc no lo ha cambiado."
_SUMMARY = re.compile(r"""\s*["']?summary["']?\s*:""")


@dataclass(frozen=True)
class Parsed:
    text: str
    header: Mapping[str, Any]
    body: str
    first_body_line: int


class BadCard(Exception):
    """Why a file is not a card. It never repeats what the file says."""

    def __init__(self, field: str | None, reason: str) -> None:
        super().__init__(reason)
        self.field = field
        self.reason = reason


class CardCodec(Protocol):
    def parse(self, content: bytes) -> Parsed:
        """Header and body of a file; raises `BadCard`."""
        ...

    def check(self, header: Mapping[str, Any]) -> None:
        """Raises `BadCard` if the header does not follow the schema."""
        ...

    def render(self, header: Mapping[str, Any], body: str) -> bytes: ...


def read_card(
    codec: CardCodec,
    content: bytes,
    path: str,
    card_type: CardType,
    project_id: str | None,
    today: date,
) -> Card:
    try:
        parsed = codec.parse(content)
        # Before anything else, so that no later message can quote it.
        _refuse_secrets(parsed)
        header = parsed.header
        codec.check(header)
    except BadCard as error:
        raise card_invalid(path, error.field, error.reason) from error
    if problem := header_problem(header, card_type, project_id, today):
        raise card_invalid(path, *problem)
    return Card(
        card_type,
        header["name"],
        header["status"],
        date.fromisoformat(header["updated"]),
        header["summary"],
        header.get("expires_after_days"),
        header.get("scope"),
        parsed.body,
        parsed.first_body_line,
        _summary_line(parsed.text),
        tuple(header.get("evidence") or ()),
    )


# The identifiers of the videos of a project.
VideoIds = Callable[[str], frozenset[str]]


def with_videos(card: Card, video_ids: VideoIds) -> Card:
    """The card, marked if a video of the proofs of its grade is not in its project.

    Only that it is there: the medians are not computed again. A project whose videos
    cannot be listed has none.
    """
    if card.card_type != CardType.LEARNING or card.effective_status == UNTRIED:
        return card
    try:
        found = video_ids(str((card.scope or {})["project_id"]))
    except CommandError:
        found = frozenset()
    if backing_videos(card.evidence) <= found:
        return card
    return replace(card, videos_missing=True)


def _summary_line(text: str) -> int:
    """The first line if the header writes the field in a way not looked for."""
    lines = enumerate(text.split("\n"), 1)
    return next((number for number, line in lines if _SUMMARY.match(line)), 1)


def card_invalid(path: str, field: str | None, reason: str, hint: str = FIX_FILE) -> CommandError:
    details = {"path": path} | ({} if field is None else {"field": field})
    where = "" if field is None else f", campo `{field}`"
    return CommandError(
        CARD_INVALID,
        f"Ficha no válida «{path}»{where}: {reason}.",
        hint,
        details=details,
    )


def _refuse_secrets(parsed: Parsed) -> None:
    for key, value in parsed.header.items():
        if looks_secret(f"{key}: {value!r}"):
            raise BadCard("header" if looks_secret(str(key)) else str(key), CREDENTIAL)
    if looks_secret(parsed.body):
        raise BadCard("body", CREDENTIAL)
    # Comments of the header, and what YAML folds or escapes.
    if looks_secret(parsed.text):
        raise BadCard("header", CREDENTIAL)
