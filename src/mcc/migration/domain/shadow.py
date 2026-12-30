"""Compares, day by day, what `mcc` would publish with what the old system did (story 5.8)."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final

# E05-REQ-03: further apart than this, they did not publish at the same time.
TOLERANCE: Final = timedelta(minutes=15)


class Kind(StrEnum):
    ONLY_MCC = "only_mcc"
    ONLY_LEGACY = "only_legacy"
    VIDEO = "video"
    TEXT = "text"
    TIME = "time"
    # mcc would send again what the old system had already published.
    REPEATED = "repeated"


class DayStatus(StrEnum):
    CLEAN = "clean"
    EXPLAINED = "explained"
    DIFFERENT = "different"
    INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class Post:
    """What one of the two published, or would have."""

    # `pub_…` in mcc, the link in the old system.
    reference: str | None
    sha256: str | None
    text: str | None
    at: datetime

    def document(self) -> dict[str, Any]:
        return {
            "reference": self.reference,
            "sha256": self.sha256,
            "text": self.text,
            "at": self.at.isoformat(),
        }


@dataclass(frozen=True)
class Difference:
    id: str
    kind: Kind
    mcc: Post | None
    legacy: Post | None


@dataclass(frozen=True)
class Rehearsed:
    """What the rehearsals of one day say."""

    posts: tuple[Post, ...] = ()
    # The same publication at a later time of the day.
    again: tuple[Post, ...] = ()
    # Why the day cannot be compared whole.
    problems: tuple[str, ...] = ()
    # Why something due would not go out, and what is not in the queue: only told.
    impediments: tuple[str, ...] = ()
    left_out: tuple[Mapping[str, Any], ...] = field(default=())


def rehearsed(lines: Sequence[Mapping[str, Any]], times: Sequence[str]) -> Rehearsed:
    """`lines` are the decisions of one day, in the order in which they were taken.

    `times` are those of the routine: without a good rehearsal of each one, the day is not
    whole. Of several of the same time the last good one counts.
    """
    posts: dict[str, Post] = {}
    again = []
    impediments, left_out = [], []
    # One that nobody asked for may hold a video that would go unnoticed.
    others = {line["at"][11:16] for line in lines} - set(times)
    problems = [f"rehearsal_undeclared:{time}" for time in sorted(others)]
    for time in sorted(times):
        own = [line for line in lines if line["at"][11:16] == time]
        good = [line for line in own if line["imported"] and not line["late"]]
        if not good:
            last = own[-1] if own else None
            reason = "missing" if last is None else "late" if last["late"] else last["problem"]
            problems.append(f"rehearsal_{reason}:{time}".lower())
            continue
        line = good[-1]
        impediments += [i["code"] for i in line["impediments"]]
        left_out += [e for e in line["left_out"] if e not in left_out]
        if line["publishes"]:
            found = line["publication"]
            name = found["publication_id"]
            moment = datetime.fromisoformat(line["at"])
            post = Post(name, found["sha256"], found["caption"], moment)
            # mcc would have sent it the first time.
            if name in posts:
                again.append(post)
            else:
                posts[name] = post
    return Rehearsed(
        tuple(posts.values()),
        tuple(again),
        tuple(problems),
        tuple(dict.fromkeys(impediments)),
        tuple(left_out),
    )


def differences(
    day: str, mcc: Sequence[Post], legacy: Sequence[Post], again: Sequence[Post] = ()
) -> list[Difference]:
    """The same file is the same video; the rest are paired in the order in which they went."""
    waiting = sorted(legacy, key=lambda p: p.at)
    pairs: list[tuple[Post, Post]] = []
    alone = []
    for post in sorted(mcc, key=lambda p: p.at):
        same = [p for p in waiting if p.sha256 is not None and p.sha256 == post.sha256]
        if same:
            pairs.append((post, same[0]))
            waiting.remove(same[0])
        else:
            alone.append(post)
    others = list(zip(alone, waiting, strict=False))
    found = [_difference(day, Kind.VIDEO, a, b) for a, b in others]
    for ours, theirs in sorted([*pairs, *others], key=lambda pair: pair[0].at):
        if ours.text != theirs.text:
            found.append(_difference(day, Kind.TEXT, ours, theirs))
        if abs(theirs.at - ours.at) > TOLERANCE:
            found.append(_difference(day, Kind.TIME, ours, theirs))
    found += [_difference(day, Kind.ONLY_MCC, p, None) for p in alone[len(others) :]]
    found += [_difference(day, Kind.ONLY_LEGACY, None, p) for p in waiting[len(others) :]]
    found += [
        _difference(day, Kind.REPEATED, post, sent)
        for post in again
        for sent in legacy
        if sent.sha256 == post.sha256 and sent.at < post.at
    ]
    return found


def _difference(day: str, kind: Kind, mcc: Post | None, legacy: Post | None) -> Difference:
    """Its name says everything it compares: if a side changes, what explained it does not
    explain the new one."""
    sides = [None if p is None else p.document() for p in (mcc, legacy)]
    text = json.dumps([day, kind, *sides], ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
    return Difference(f"dif_{digest[:16]}", kind, mcc, legacy)


def status_of(
    problems: Sequence[str], found: Sequence[Difference], explained: Mapping[str, object]
) -> DayStatus:
    if problems:
        return DayStatus.INCOMPLETE
    if not found:
        return DayStatus.CLEAN
    if all(d.id in explained for d in found):
        return DayStatus.EXPLAINED
    return DayStatus.DIFFERENT


def clean_days(statuses: Sequence[DayStatus]) -> int:
    """E05-REQ-03.4: how many in a row, up to the last one, have nothing left to explain."""
    count = 0
    for status in reversed(statuses):
        if status not in (DayStatus.CLEAN, DayStatus.EXPLAINED):
            break
        count += 1
    return count
