"""One measurement of a published video, and when it is due (AD-22)."""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, tzinfo
from typing import Any, Final

# Days after publishing, and how many more each one waits.
WINDOWS: Final = (2, 7, 28)
MARGIN_DAYS: Final = 3
LAST: Final = WINDOWS[-1]
# What only the owner sees, and what anybody does.
PRIVATE: Final = ("views", "reach", "shares", "saves", "avg_watch_s")
PUBLIC: Final = ("likes", "comments")
PERMISSION_MISSING: Final = "permission_missing"
NOT_RETURNED: Final = "not_returned"
NO_DURATION: Final = "duration_unknown"


def age_days(published_at: str, now: datetime, zone: tzinfo, *, day_only: bool) -> int:
    """Calendar days in the zone of the account. With `day_only` its time means nothing."""
    moment = datetime.fromisoformat(published_at)
    try:
        published: date = moment.date() if day_only else moment.astimezone(zone).date()
    except OverflowError:
        # The ends of the calendar, which another zone moves out of it.
        published = moment.date()
    return (now.astimezone(zone).date() - published).days


def due_window(age: int) -> int | None:
    return next((w for w in WINDOWS if w <= age <= w + MARGIN_DAYS), None)


def past_windows(age: int) -> tuple[int, ...]:
    return tuple(w for w in WINDOWS if age > w + MARGIN_DAYS)


def measured_windows(lines: Iterable[Mapping[str, Any]], publication_id: str) -> frozenset[int]:
    """Those that the file of a video and account already has, also from another system.

    A line that does not say which publication it is of is of the only one there is. Without
    its source or its date it is not a fact (INV-9).
    """
    found: set[int] = set()
    for line in lines:
        if line.get("publication_id") not in (None, publication_id):
            continue
        if not (line.get("source") and line.get("fetched_at")):
            continue
        age = line.get("age_days")
        if isinstance(age, int | float):
            found.update(w for w in WINDOWS if w <= age <= w + MARGIN_DAYS)
        # Whatever a hand may have written there: compared, never used as a key.
        found.update(w for w in WINDOWS if w == line.get("window_day"))
    return frozenset(found)


def measurement(
    *,
    publication_id: str,
    window: int,
    age: int,
    fetched_at: datetime,
    figures: Mapping[str, int | float | None],
    lacks_permission: bool,
    duration_s: float | None,
    followers: int | None,
    source: str,
) -> dict[str, Any]:
    """The line to store. What is not known is None with its reason, never 0 (E05-REQ-11.4)."""
    values: dict[str, int | float | None] = {
        name: figures.get(name) for name in (*PRIVATE, *PUBLIC)
    }
    missing = {
        name: PERMISSION_MISSING if lacks_permission and name in PRIVATE else NOT_RETURNED
        for name, value in values.items()
        if value is None
    }
    watched = values["avg_watch_s"]
    retention = None
    if watched is None:
        missing["retention_pct"] = missing["avg_watch_s"]
    elif not duration_s:
        missing["retention_pct"] = NO_DURATION
    else:
        retention = round(100 * watched / duration_s, 1)
    if followers is None:
        missing["followers"] = NOT_RETURNED
    return {
        "publication_id": publication_id,
        "window_day": window,
        "age_days": age,
        "fetched_at": fetched_at.isoformat(),
        "views": values["views"],
        "reach": values["reach"],
        "likes": values["likes"],
        "comments": values["comments"],
        "shares": values["shares"],
        "saves": values["saves"],
        "avg_watch_s": watched,
        "retention_pct": retention,
        "followers": followers,
        "missing": missing,
        "source": source,
    }
