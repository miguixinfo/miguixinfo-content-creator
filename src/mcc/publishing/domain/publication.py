"""A publication: one video for one account, and its states (AD-9, INV-7)."""

import math
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final

from mcc.shared.domain.secrets import looks_secret

SCHEMA_VERSION: Final = 1
PUBLICATION_ID_PATTERN: Final = r"^pub_[0-9A-HJKMNP-TV-Z]{26}$"
VIDEO_ID_PATTERN: Final = r"^vid_[0-9A-HJKMNP-TV-Z]{26}$"
DRAFTED: Final = "publication.drafted"
SCHEDULED: Final = "publication.scheduled"
UNSCHEDULED: Final = "publication.unscheduled"
EXPIRED: Final = "publication.expired"
SENDING: Final = "publication.sending"
PUBLISHED: Final = "publication.published"
FAILED: Final = "publication.failed"
UNKNOWN: Final = "publication.unknown"
MEASURED: Final = "publication.measured"
# An account of the old system may be switched on here (E05-REQ-02.5). Its time counts (INV-7.12).
RELIEF_READY: Final = "account.relief_ready"
# Far above what any network admits: its own limits are checked when scheduling.
TEXT_LIMIT: Final = 10_000
# An open attempt older than this is of a process that died.
ATTEMPT_LIFE: Final = timedelta(minutes=60)
# `publishing.stale_after_h` when the account does not say (AD-15, E05-REQ-09).
STALE_AFTER_H: Final = 20


class Status(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    FAILED = "failed"
    MEASURED = "measured"


class Privacy(StrEnum):
    PUBLIC = "public"
    UNLISTED = "unlisted"
    PRIVATE = "private"


# The table of the architecture. `measured` is terminal.
TRANSITIONS: Final[Mapping[Status, tuple[Status, ...]]] = {
    Status.DRAFT: (Status.SCHEDULED,),
    Status.SCHEDULED: (Status.DRAFT, Status.PUBLISHING),
    Status.PUBLISHING: (Status.PUBLISHED, Status.FAILED),
    Status.PUBLISHED: (Status.MEASURED,),
    Status.FAILED: (Status.SCHEDULED,),
    Status.MEASURED: (),
}
# Sent, or being sent.
_SENT: Final = (Status.PUBLISHING, Status.PUBLISHED, Status.MEASURED)


def can_move(current: Status, target: Status) -> bool:
    return target in TRANSITIONS[current]


def too_late(scheduled_at: str, stale_after_h: int | None, now: datetime) -> timedelta | None:
    """The longest delay allowed, if that time is further back; None if it is still in time.

    Both are instants, so a change of the clocks does not count as delay.
    """
    try:
        limit = timedelta(hours=STALE_AFTER_H if stale_after_h is None else stale_after_h)
    except OverflowError:
        # More than what can be counted is never.
        return None
    return limit if now - datetime.fromisoformat(scheduled_at) > limit else None


def taken_back(publication: Mapping[str, Any]) -> dict[str, Any]:
    """The publication as a draft that needs another time."""
    nothing = {"scheduled_at": None, "experiment": None, "source": None}
    return {**publication, "status": Status.DRAFT.value, **nothing}


def is_dead(attempt: Mapping[str, Any], now: datetime) -> bool:
    """E05-REQ-07.4: nobody is making it any more. One dated later than now is not."""
    started = datetime.fromisoformat(attempt["started_at"])
    return attempt["outcome"] == "pending" and now - started > ATTEMPT_LIFE


def dead_closed(publication: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    """The publication with its dead attempts closed; equal to it if there is none.

    Without the order to publish it is known that it did not go out; with it, nobody knows.
    """
    if publication["status"] != Status.PUBLISHING:
        return dict(publication)
    attempts = []
    for attempt in publication["attempts"]:
        if is_dead(attempt, now):
            ordered = attempt["commit_started_at"] is not None
            outcome = "unknown" if ordered else "rejected"
            error = "El envío se cortó " + ("tras" if ordered else "antes de")
            attempt = attempt | {"outcome": outcome, "error": f"{error} la orden de publicar."}
        attempts.append(attempt)
    closed = {**publication, "attempts": attempts}
    if attempts != publication["attempts"] and all(a["outcome"] == "rejected" for a in attempts):
        closed["status"] = Status.FAILED.value
    return closed


def may_have_gone_out(publication: Mapping[str, Any]) -> bool:
    """INV-7: whatever does not prove that the network does not have it counts as sent."""
    if publication["status"] in _SENT:
        return True
    if any(publication[name] is not None for name in ("post_id", "url", "published_at")):
        return True
    return any(
        attempt["outcome"] in ("published", "unknown")
        or (attempt["commit_started_at"] is not None and attempt["outcome"] != "rejected")
        for attempt in publication["attempts"]
    )


_ZWJ: Final = "\u200d"
# What may stand between an emoji and the joiner: the emoji style and the skin tones.
_EMOJI_MODIFIERS: Final = "\ufe0f" + "".join(map(chr, range(0x1F3FB, 0x1F400)))


def _is_emoji(char: str) -> bool:
    # U+2194, the head shaking sideways, is the one joined sign that is not a symbol "other".
    return unicodedata.category(char) == "So" or char == "\u2194"


def _is_visible(text: str) -> bool:
    """No control, format or direction characters, except the joiner of an emoji sequence.
    A space that does not break is written by any phone."""
    for number, char in enumerate(text):
        if char == _ZWJ:
            before = text[:number].rstrip(_EMOJI_MODIFIERS)
            after = text[number + 1 : number + 2]
            if not (before and _is_emoji(before[-1]) and after and _is_emoji(after)):
                return False
        elif not (char.isprintable() or char in "\n\t\u00a0"):
            return False
    return True


def text_problem(text: str) -> str | None:
    """Why a free text cannot be stored or shown. Its value is never repeated."""
    if len(text) > TEXT_LIMIT:
        return f"pasa de {TEXT_LIMIT} caracteres"
    # Also refuses the halves of a pair, which UTF-8 cannot hold.
    if not _is_visible(text):
        return "tiene caracteres de control o que no se ven"
    if looks_secret(text):
        return "parece contener una credencial"
    return None


def unfit_text(publication: Mapping[str, Any]) -> str | None:
    """The first field with free text, as someone may have edited it, that cannot be shown."""
    experiment = publication["experiment"] or {}
    texts = [(name, publication[name]) for name in ("caption", "title", "source", "url")]
    texts += [("experiment", value) for value in experiment.values()]
    for name, text in texts:
        if text is not None and text_problem(text):
            return str(name)
    return None


@dataclass(frozen=True)
class Draft:
    """What a draft order says. A new draft replaces the whole text and options."""

    caption: str
    title: str | None = None
    privacy: str | None = None
    ai_label: bool | None = None
    cover_at_s: float | None = None

    def problem(self) -> tuple[str, str] | None:
        """The first field that cannot be stored and why. Its value is never repeated."""
        for field, text in (("caption", self.caption), ("title", self.title)):
            if text is not None and (reason := text_problem(text)):
                return field, reason
        if self.cover_at_s is not None and not (
            math.isfinite(self.cover_at_s) and self.cover_at_s >= 0
        ):
            return "cover_at_s", "es de cero o más segundos"
        return None


def drafted(
    draft: Draft,
    *,
    publication_id: str,
    video_id: str,
    account_id: str,
    render_id: str,
    sha256: str,
    ai_generated: bool,
    previous: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The document after drafting; `previous` keeps its identity, status and attempts.

    INV-10.1: generated video is labelled without being asked.
    """
    base: dict[str, Any] = (
        dict(previous)
        if previous is not None
        else {
            "schema_version": SCHEMA_VERSION,
            "publication_id": publication_id,
            "video_id": video_id,
            "account_id": account_id,
            "status": Status.DRAFT.value,
            "scheduled_at": None,
            "experiment": None,
            "source": None,
            "attempts": [],
            "post_id": None,
            "url": None,
            "published_at": None,
            "imported": False,
        }
    )
    return base | {
        "render_id": render_id,
        "sha256": sha256,
        "caption": draft.caption,
        "title": draft.title,
        "privacy": draft.privacy,
        "ai_label": True if ai_generated else bool(draft.ai_label),
        "cover_at_s": draft.cover_at_s,
    }
