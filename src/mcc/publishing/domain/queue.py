"""The queue of an account: what is due and how much went out today (story 5.4, AD-15).

There is no queue file: the queue is every publication in `scheduled`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Any, Final

from mcc.publishing.domain.publication import Status, may_have_gone_out

# What `max_per_day` means when the account does not say.
DEFAULT_PER_DAY: Final = 1


@dataclass(frozen=True)
class Entry:
    project_id: str
    # Whether its file is the one of the account, and not a copy that a sync may leave.
    own_file: bool
    publication: Mapping[str, Any]


def queued(entries: Sequence[Entry]) -> list[Entry]:
    """What is scheduled, the oldest time first (E05-REQ-04.2)."""
    found = [e for e in entries if e.own_file and e.publication["status"] == Status.SCHEDULED]
    return sorted(found, key=lambda e: (scheduled_time(e), e.publication["publication_id"]))


def sending(entries: Sequence[Entry]) -> list[Entry]:
    """What is being sent, or nobody knows whether it went out."""
    found = [e for e in entries if e.own_file and e.publication["status"] == Status.PUBLISHING]
    return sorted(found, key=lambda e: str(e.publication["publication_id"]))


def in_progress(entries: Sequence[Entry]) -> list[Entry]:
    """What is being sent now, or was left halfway: whoever sends waits for it to be closed.

    What is in doubt does not stop the others: it counts in the limit of its day.
    """
    return [
        e
        for e in sending(entries)
        if not e.publication["attempts"]
        or any(a["outcome"] == "pending" for a in e.publication["attempts"])
    ]


def began_after(entry: Entry, attempt: Mapping[str, Any]) -> bool:
    """Whether every open attempt of the entry is later than that one, and gave no order yet."""
    found = [a for a in entry.publication["attempts"] if a["outcome"] == "pending"]
    return bool(found) and all(
        a["commit_started_at"] is None and _began(a) > _began(attempt) for a in found
    )


def _began(attempt: Mapping[str, Any]) -> tuple[datetime, str]:
    return datetime.fromisoformat(attempt["started_at"]), attempt["attempt_id"]


def scheduled_time(entry: Entry) -> datetime:
    # The model requires it in `scheduled`.
    return datetime.fromisoformat(entry.publication["scheduled_at"])


def is_due(entry: Entry, now: datetime) -> bool:
    return scheduled_time(entry) <= now


def sent_on(entries: Sequence[Entry], day: date, zone: tzinfo) -> int:
    """How many went out, or may have, on that local day (E05-REQ-04.4).

    Copies of one publication count once, and any of them is enough to count it.
    """
    return len({_identity(e) for e in _gone(entries) if day in _days(e.publication, day, zone)})


def undated(entries: Sequence[Entry]) -> int:
    """How many went out without any date: they are in no day, so whoever asks is told."""
    return len(
        {
            _identity(e)
            for e in _gone(entries)
            if e.publication["status"] != Status.PUBLISHING
            and e.publication["published_at"] is None
            and not _open_attempts(e.publication)
        }
    )


def _gone(entries: Sequence[Entry]) -> list[Entry]:
    return [e for e in entries if may_have_gone_out(e.publication)]


def _identity(entry: Entry) -> tuple[str, str, str]:
    # Two sends with a repeated `publication_id` are still two.
    publication = entry.publication
    return entry.project_id, publication["video_id"], publication["publication_id"]


def _open_attempts(publication: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [a for a in publication["attempts"] if a["outcome"] != "rejected"]


def _days(publication: Mapping[str, Any], today: date, zone: tzinfo) -> set[date]:
    if (published := publication["published_at"]) is not None:
        if publication.get("time_unknown"):
            # Only its day means something, as it was written.
            return {datetime.fromisoformat(published).date()}
        return {_local_day(published, zone)}
    attempts = _open_attempts(publication)
    days = {_local_day(a["commit_started_at"] or a["started_at"], zone) for a in attempts}
    if publication["status"] == Status.PUBLISHING and (
        not attempts
        or any(a["outcome"] == "pending" and a["commit_started_at"] is None for a in attempts)
    ):
        # Without a date, or not ordered yet: it may still go out today.
        days.add(today)
    return days


def local_time(instant: str, zone: tzinfo) -> datetime | None:
    """None at the ends of the calendar, which another zone moves out of it."""
    try:
        return datetime.fromisoformat(instant).astimezone(zone)
    except OverflowError:
        return None


def _local_day(instant: str, zone: tzinfo) -> date:
    return (local_time(instant, zone) or datetime.fromisoformat(instant)).date()


def day_of(now: datetime, zone: tzinfo) -> date:
    return now.astimezone(zone).date()
