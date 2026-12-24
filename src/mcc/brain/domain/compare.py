"""Fair comparison of videos, with the arithmetic of `cerebro.py comparar` (E03-REQ-07 to 09).

Of each video the measurement nearest to day 7 counts, among those of days 5 to 10 that have
the metric; on a tie, the first one. The median is `statistics.median`: the middle value, or
the mean of the two middle ones, unrounded. Options go from the highest median to the lowest
and, on a tie, in the order in which their first video comes.
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final


class Metric(StrEnum):
    VIEWS = "views"
    REACH = "reach"
    LIKES = "likes"
    COMMENTS = "comments"
    SHARES = "shares"
    SAVES = "saves"
    AVG_WATCH_S = "avg_watch_s"
    RETENTION_PCT = "retention_pct"
    FOLLOWERS = "followers"


METRICS: Final = tuple(m.value for m in Metric)
MINIMUM: Final = 5
FIRST_DAY, TARGET_DAY, LAST_DAY = 5, 7, 10
UNNOTED: Final = "(sin anotar)"
# Far beyond any real count, and a century of days.
MAX_VALUE: Final = 1e12
MAX_AGE: Final = 36_500
_INSTANT: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})")
_CLOCK_SKEW: Final = timedelta(minutes=5)


@dataclass(frozen=True)
class Measurement:
    age_days: float
    # None: it does not have the metric.
    value: float | None


@dataclass(frozen=True)
class Sample:
    """One video in one network: what it is compared by and its value, None if unmeasured."""

    video_id: str
    platform: str
    length_class: str
    option: str
    value: float | None


def measurement(row: object, metric: str, now: datetime) -> Measurement | str:
    """The measurement of a line, or why it cannot be taken as a fact (INV-9)."""
    if not isinstance(row, dict):
        return "unreadable_line"
    source, at, age = row.get("source"), row.get("fetched_at"), row.get("age_days")
    if not isinstance(source, str) or not source.strip():
        return "missing_source"
    if at is None:
        return "missing_date"
    if not isinstance(at, str) or not _INSTANT.fullmatch(at):
        return "invalid_date"
    try:
        if datetime.fromisoformat(at) > now + _CLOCK_SKEW:
            return "invalid_date"
    except (ValueError, OverflowError):
        return "invalid_date"
    if not isinstance(age, int | float) or not is_number(age, MAX_AGE):
        return "invalid_age"
    value: Any = row.get(metric)
    if value is not None and not is_number(value, MAX_VALUE):
        return "invalid_value"
    return Measurement(age, value)


def is_number(value: object, maximum: float) -> bool:
    """A number from 0 to `maximum`; False for booleans, text, NaN and infinities."""
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= maximum


def day_seven(measurements: Sequence[Measurement]) -> float | None:
    valid = [m for m in measurements if FIRST_DAY <= m.age_days <= LAST_DAY and m.value is not None]
    return min(valid, key=lambda m: abs(m.age_days - TARGET_DAY)).value if valid else None


def compare(samples: Sequence[Sample], niche: str) -> list[dict[str, Any]]:
    """One group per network and type, never mixed; `samples` come in the order of videos."""
    groups: dict[tuple[str, str], list[Sample]] = {}
    for sample in samples:
        groups.setdefault((sample.platform, sample.length_class), []).append(sample)
    found = []
    for (platform, length_class), members in sorted(groups.items()):
        options: dict[str, list[tuple[str, float]]] = {}
        for sample in members:
            if sample.value is not None:
                options.setdefault(sample.option, []).append((sample.video_id, sample.value))
        rows = [_option(name, videos) for name, videos in options.items()]
        rows.sort(key=lambda row: -row["median"])
        short = len(rows) < 2 or any(row["insufficient"] for row in rows)
        found.append(
            {
                "niche": niche,
                "platform": platform,
                "length_class": length_class,
                "result": "insuficiente" if short else "suficiente",
                "options": rows,
                "unmeasured": sum(sample.value is None for sample in members),
            }
        )
    return found


def _option(name: str, videos: Sequence[tuple[str, float]]) -> dict[str, Any]:
    values = [value for _, value in videos]
    return {
        "value": name,
        "median": statistics.median(values),
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "insufficient": len(values) < MINIMUM,
        "videos": [video_id for video_id, _ in videos],
    }
