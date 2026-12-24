"""Which cards apply to a project and with what grade (E03-REQ-04, 11; INV-13)."""

import base64
import hashlib
import html
import json
import re
import unicodedata
from collections.abc import Iterable
from typing import Any, Final
from urllib.parse import unquote

from mcc.brain.domain.cards import CardType
from mcc.brain.domain.index import Entry

# What a learning is worth wherever it has not been tried.
UNTRIED: Final = "hipotesis"
# A shorter name is too often a piece of another word: it only counts as whole words.
_PART_LENGTH: Final = 4
DEFAULT_LIMIT: Final = 200
MAX_LIMIT: Final = 500
# No cursor of `encode_cursor` is longer: what is, is not even decoded.
_CURSOR_LENGTH: Final = 1024

# Where an item goes in the whole answer: general, own or foreign, its project and its file.
Position = tuple[int, str, str]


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
    """Whether any text says one of the names, however it is spaced, accented or encoded.

    Look-alike letters of other alphabets are not looked for.
    """
    for text in texts:
        if text is None:
            continue
        for form in (text, _decoded(text)):
            words = [w for w in re.split(r"[\W_]+", _plain(form)) if w]
            whole = _squashed(form)
            if any(
                name in whole if len(name) >= _PART_LENGTH else _spelt(name, words)
                for name in names
            ):
                return True
    return False


def _spelt(name: str, words: list[str]) -> bool:
    """Whether some words in a row make exactly the name: `z.q` and `z/q` say `zq`."""
    for start in range(len(words)):
        said = ""
        for word in words[start:]:
            said += word
            if said == name:
                return True
            if not name.startswith(said):
                break
    return False


def _decoded(text: str) -> str:
    """Without HTML entities or percent-encoding, however many times over."""
    while (plainer := unquote(html.unescape(text))) != text:
        text = plainer
    return text


def _plain(text: str) -> str:
    """Lowercase and without accents."""
    decomposed = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _squashed(text: str) -> str:
    """Lowercase letters and digits without accents: `Faro_Ático` and `faro atico` match."""
    return "".join(c for c in _plain(text) if c.isalnum())


def _bound(position: Position, project_id: str, platform: str | None) -> str:
    """Ties a cursor to the query it was given for; the page size may change."""
    asked = [*position, project_id, platform]
    return hashlib.sha256(json.dumps(asked).encode("utf-8")).hexdigest()[:16]


def encode_cursor(position: Position, project_id: str, platform: str | None) -> str:
    text = json.dumps([*position, _bound(position, project_id, platform)])
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str, project_id: str, platform: str | None) -> Position | None:
    """None if it is not one that `encode_cursor` gives for this query."""
    if len(cursor) > _CURSOR_LENGTH:
        return None
    try:
        text = base64.b64decode(cursor.encode("ascii"), altchars=b"-_", validate=True)
        rank, owner, file, bound = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return None
    if type(rank) is not int or not isinstance(owner, str) or not isinstance(file, str):
        return None
    position = rank, owner, file
    return position if bound == _bound(position, project_id, platform) else None
