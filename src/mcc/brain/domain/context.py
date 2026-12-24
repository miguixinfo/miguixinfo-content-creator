"""Which cards apply to a project and with what grade (E03-REQ-04, 11; INV-13)."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Any, Final

from mcc.brain.domain.cards import CardType
from mcc.brain.domain.index import Entry

# What a learning is worth wherever it has not been tried.
UNTRIED: Final = "hipotesis"
# A shorter name is too often a piece of another word: it only counts as a word of its own.
_PART_LENGTH: Final = 4


def card_id(file: str) -> str:
    return file.rpartition("/")[2].removesuffix(".md")


def applies(entry: Entry, niche: str | None, platforms: tuple[str, ...]) -> bool:
    """Whether a general card is for a project of that niche on those networks."""
    name = card_id(entry.file)
    if entry.card.card_type == CardType.PLATFORM:
        # `instagram` and `instagram-reels` are both cards of Instagram.
        return any(name == network or name.startswith(f"{network}-") for network in platforms)
    if entry.card.card_type == CardType.NICHE:
        return name == niche
    return True


def grade(
    declared: str,
    learned_niche: str | None,
    learned_platform: str | None,
    niche: str | None,
    platforms: tuple[str, ...],
) -> str:
    """E03-REQ-11: a learning keeps its grade only in the niche and network it names."""
    tried_here = learned_niche is not None and learned_niche == niche
    return declared if tried_here and learned_platform in platforms else UNTRIED


def item(
    entry: Entry,
    base: str,
    project_id: str | None,
    niche: str | None,
    platforms: tuple[str, ...],
) -> dict[str, Any]:
    """What is said of a card: never its text, and of its figures only how many are marked."""
    card = entry.card
    found: dict[str, Any] = {
        "id": card_id(entry.file),
        "scope": "general" if project_id is None else "project",
        "type": card.card_type.value,
        "name": card.name,
        "summary": card.summary,
        "updated": card.updated.isoformat(),
        "status": card.status,
        "path": base + entry.file,
        "stale": entry.stale,
        "estimates": len(entry.estimates),
    }
    if card.card_type == CardType.LEARNING:
        scope = card.scope or {}
        learned_niche, learned_platform = scope.get("niche"), scope.get("platform")
        found |= {
            "status": grade(card.status, learned_niche, learned_platform, niche, platforms),
            "declared_status": card.status,
            "niche": learned_niche,
            "platform": learned_platform,
            "project_id": project_id,
        }
    return found


def account_names(accounts: Iterable[tuple[str, str, str]]) -> tuple[str, ...]:
    """What gives away each `(account_id, platform, handle)`, squashed to letters and digits."""
    names = set()
    for account_id, platform, handle in accounts:
        for name in (handle, account_id, account_id.removeprefix(f"{platform}-")):
            names.add(_squashed(name))
    return tuple(sorted(names - {""}))


def names_an_account(texts: Iterable[str | None], names: tuple[str, ...]) -> bool:
    """Whether any text says one of the names, however it is spaced or accented."""
    for text in texts:
        if text is None:
            continue
        whole, words = _squashed(text), {_squashed(word) for word in re.split(r"[\W_]+", text)}
        if any(name in whole if len(name) >= _PART_LENGTH else name in words for name in names):
            return True
    return False


def _squashed(text: str) -> str:
    """Lowercase letters and digits without accents: `Faro_Ático` and `faro atico` match."""
    decomposed = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in decomposed if c.isalnum())
