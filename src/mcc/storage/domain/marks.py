"""The marks of a cleanup: which renders were taken out of the cloud on purpose (E06-REQ-11).

A `sync.cloud_cleaned` event of the history marks one file, and a later `sync.cloud_restored`
cancels it. A `sync.cloud_cleanup_started` event, written and uploaded before a file is taken out
(E06-REQ-11.7), marks it too: cut before the other one, the file is not sent back. The events are
data: a line that does not say all of it marks nothing, and only a render can be marked, so that
no line holds back a manifest, a log or an original. A mark is of the remote where the file was
taken out: the events of another one, or of none, do not count.
"""

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from mcc.storage.domain.cleanup import is_video_file
from mcc.storage.domain.compare import BaseRelation, Change, Difference, FileState
from mcc.storage.domain.exclusions import path_exclusion, path_key

# Written before the file is taken out, and `CLEANED` once it is seen to be gone.
STARTED: Final = "sync.cloud_cleanup_started"
CLEANED: Final = "sync.cloud_cleaned"
RESTORED: Final = "sync.cloud_restored"
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_RENDER: Final = re.compile(r"videos/[^/]+/renders/[^/]+")
# A date nearer than this to the first or the last one that there is leaves no room to move it to
# UTC or to say anything later than it: no order could cancel such a mark.
_FIRST: Final = datetime.min.replace(tzinfo=UTC) + timedelta(days=1)
_LAST: Final = datetime.max.replace(tzinfo=UTC) - timedelta(days=1)


@dataclass(frozen=True)
class Mark:
    # Relative to the folder of the project.
    path: str
    # What was taken out.
    sha256: str
    # When the event that set it says it was: what cancels it has to say later.
    at: datetime = field(default=datetime.min.replace(tzinfo=UTC), compare=False)
    # Set by the event written before a file is taken out: nothing says yet that it is gone.
    started: bool = field(default=False, compare=False)


def marks_in(logs: Iterable[bytes], remote: str) -> dict[str, Mark]:
    """The marks of that remote that stand after every event of those logs, by the key of their
    path."""
    return standing(history_of(logs, remote))


def standing(history: Mapping[str, tuple[datetime, Mark | None]]) -> dict[str, Mark]:
    return {key: mark for key, (_, mark) in history.items() if mark is not None}


def history_of(logs: Iterable[bytes], remote: str) -> dict[str, tuple[datetime, Mark | None]]:
    """The last event of each file of that remote, by the key of its path: its moment, and the
    mark that it leaves, if any. The last one is so by its moment, then by its identifier."""
    last: dict[str, tuple[tuple[datetime, str], Mark | None]] = {}
    for content in logs:
        # What does not end its line is not an event yet.
        for line in content.split(b"\n")[:-1]:
            if found := _event(line, remote):
                key, when, mark = found
                if key not in last or when > last[key][0]:
                    last[key] = when, mark
    return {key: (when[0], mark) for key, (when, mark) in last.items()}


def _event(line: bytes, remote: str) -> tuple[str, tuple[datetime, str], Mark | None] | None:
    try:
        event: Any = json.loads(line)
        kind, path = event["type"], event["subject_id"]
        at = datetime.fromisoformat(event["at"])
        when = at, str(event["event_id"])
        if (
            kind not in (STARTED, CLEANED, RESTORED)
            or at.tzinfo is None
            or event["remote"] != remote
        ):
            return None
        if not _FIRST <= at <= _LAST:
            return None
        # A name that never travels, such as one with a key, is not repeated either.
        if not (_RENDER.fullmatch(path) and is_video_file(path)) or path_exclusion(
            path, include_raw=False
        ):
            return None
        if kind == RESTORED:
            return path_key(path), when, None
        if not _SHA256.fullmatch(event["to"]):
            return None
        return path_key(path), when, Mark(path, event["to"], at, kind == STARTED)
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


def apply_marks(
    differences: Iterable[Difference],
    marks: dict[str, Mark],
    local: dict[str, FileState],
    remote: Iterable[str],
    excluded: Iterable[str],
) -> tuple[Difference, ...]:
    """The differences, with what a mark explains told as `cloud_cleaned`. A mark counts only
    if the cloud lacks the file, and here there is the marked content or nothing. Its path has
    to be the one of the file: with other capitals, it holds nothing back."""
    found = {path_key(d.path): d for d in differences}
    here = {path_key(path): state for path, state in local.items()}
    named = {path_key(path): path for path in local}
    there = {path_key(path) for path in remote}
    left_out = {path_key(path) for path in excluded}
    for key, mark in marks.items():
        parts = key.split("/")
        if key in there or any("/".join(parts[: n + 1]) in left_out for n in range(len(parts))):
            continue
        difference, state = found.get(key), here.get(key)
        if difference is not None and difference.spellings:
            continue
        if state is not None and state.sha256 != mark.sha256:
            continue
        path = difference.path if difference else named.get(key, mark.path)
        if _composed(path) != _composed(mark.path):
            continue
        base = difference.base if difference else BaseRelation.NONE
        found[key] = Difference(path, Change.CLOUD_CLEANED, state, None, base)
    return tuple(sorted(found.values(), key=lambda d: d.path))


def _composed(path: str) -> str:
    """A Mac may write the same accent in another form: that is the same name."""
    return unicodedata.normalize("NFC", path)
