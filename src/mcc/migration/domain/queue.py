"""What the queue and the register say about one video, as a publication. Pure.

Nothing is guessed: what the source does not say stays empty and is named as a reason.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from mcc.migration.domain.legacy import (
    DAILY,
    STALE_AFTER_H,
    TIMEZONE,
    Publication,
    QueueEntry,
    Trace,
)

# The spare videos of the routine: they have no card.
RESERVE: Final = re.compile(r"reserva-[a-z0-9]+(?:-[a-z0-9]+)*")
_WHEN: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})?")
# As `publish schedule`: further ahead is a mistyped date.
_MAX_AHEAD: Final = timedelta(days=366)


def instant(written: str | None) -> datetime | None:
    """A time of the source in the zone of the account; None if it is not one that exists.

    A time that October repeats is the first of the two.
    """
    if written is None or _WHEN.fullmatch(written) is None:
        return None
    zone = ZoneInfo(TIMEZONE)
    try:
        moment = datetime.fromisoformat(written)
    except ValueError:
        return None
    if moment.tzinfo is not None:
        return moment.astimezone(zone)
    local = moment.replace(tzinfo=zone)
    # March skips an hour: a time in it never happened.
    there = datetime.fromtimestamp(local.timestamp(), zone)
    return local if there.replace(tzinfo=None) == moment else None


def text_files(stem: str) -> tuple[str, ...]:
    """Where the text of a spare video may be."""
    return (f"{DAILY}/{stem}.txt", f"publicacion/textos/{stem}.txt")


@dataclass(frozen=True)
class Sent:
    """What went out, or may have."""

    post_id: str | None
    url: str | None
    published_at: str | None
    time_unknown: bool
    sha256: str | None
    remote_handle: str | None
    reasons: tuple[str, ...]
    # Fingerprints of the register that one publication cannot hold.
    other_prints: tuple[str, ...]


def sent(
    trace: Trace,
    records: Sequence[Publication],
    card_day: str | None,
    found: str | None,
) -> Sent:
    """The facts of a send; the register wins over the card, and `publicado` over `enviado`."""
    ordered = sorted(records, key=lambda r: (r.state == "publicado", r.number))
    prints = [r.sha256 for r in ordered if r.sha256 is not None]
    sha256 = prints[-1] if prints else found
    ids = {r.post_id for r in ordered if r.post_id}
    post_id = next(iter(ids)) if len(ids) == 1 else None
    moment = next((m for r in reversed(ordered) if (m := instant(r.when))), None)
    day = next((r.when for r in reversed(ordered) if _is_day(r.when)), None) or card_day
    time_unknown = moment is None and day is not None
    published_at = None
    if moment is not None:
        published_at = moment.isoformat()
    elif day is not None:
        published_at = f"{day}T00:00:00" + _offset(day)
    reasons = ["conflicting_post_ids"] if len(ids) > 1 else []
    if trace.publication == "published":
        if post_id is None and not ids:
            reasons.append("missing_post_id")
        if published_at is None:
            reasons.append("missing_published_time")
        elif time_unknown:
            reasons.append("unknown_published_time")
    if any(r.state is None for r in records):
        reasons.append("unknown_register_state")
    if sha256 is None:
        reasons.append("no_fingerprint")
    return Sent(
        post_id=post_id,
        url=trace.url,
        published_at=published_at if trace.publication == "published" else None,
        time_unknown=time_unknown and trace.publication == "published",
        sha256=sha256,
        remote_handle=next((r.container for r in reversed(ordered) if r.container), None),
        reasons=tuple(reasons),
        other_prints=tuple(sorted(set(prints) - {sha256})),
    )


def _is_day(value: str | None) -> bool:
    if value is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _offset(day: str) -> str:
    return datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(TIMEZONE)).isoformat()[19:]


def pending_entry(entries: Sequence[QueueEntry]) -> tuple[QueueEntry | None, str | None]:
    """The entry that says when and what goes out, or why none can be chosen."""
    if not entries:
        return None, None
    if len({(e.when, e.text, e.video) for e in entries}) > 1:
        return entries[0], "conflicting_queue_entries"
    return entries[0], None


def time_reason(written: str | None, now: datetime) -> tuple[str | None, str | None]:
    """The time of a pending entry, and why it cannot be scheduled for it."""
    if written is None:
        return None, "missing_time"
    moment = instant(written)
    if moment is None or moment - now > _MAX_AHEAD:
        return None, "invalid_time"
    if now - moment > timedelta(hours=STALE_AFTER_H):
        return None, "expired"
    return moment.isoformat(), None
