"""E06-REQ-11: which lines of the history mark a file, and what a mark may hold back."""

import hashlib
import json
from typing import Any

import pytest

from mcc.storage.domain.compare import BaseRelation, Change, Difference, FileState
from mcc.storage.domain.marks import Mark, apply_marks, marks_in

REMOTE = "mccdrive:contenido"
RENDER = "videos/v/renders/a.mp4"
SHA = hashlib.sha256(b"one").hexdigest()
STATE = FileState(SHA, 3)
# In two pieces, so that no scanner takes it for a real one.
KEY = "sk_" + "a1b2c3d4e5f6a7b8c9d0e1f2"


def event(path: str = RENDER, **changes: Any) -> dict[str, Any]:
    return {
        "type": "sync.cloud_cleaned",
        "at": "2026-12-20T12:00:00+00:00",
        "event_id": "evt_1",
        "subject_id": path,
        "from": "vid_01",
        "to": SHA,
        "remote": REMOTE,
    } | changes


def log(*events: dict[str, Any], end: str = "\n") -> bytes:
    return ("\n".join(json.dumps(e) for e in events) + end).encode()


def test_a_render_that_was_taken_out_is_marked() -> None:
    assert [m.path for m in marks_in([log(event())], REMOTE).values()] == [RENDER]


@pytest.mark.parametrize(
    "path",
    [
        "library/a.mp4",
        "library/raw/a.mp4",
        "videos/v/assets/a.mp4",
        "renders/sub/a.mp4",
        "videos/v/renders/sub/a.mp4",
        "renders/v001.json",
        "videos/v/renders/v001.json",
        "videos/v/video.json",
        "video.json",
        "project.yaml",
        "spend/202612-h.jsonl",
        "events/20261220-h.jsonl",
        "videos/../renders/a.mp4",
        "videos/v/renders/../a.mp4",
        "videos/./renders/a.mp4",
        "/videos/v/renders/a.mp4",
        "./videos/v/renders/a.mp4",
        "Videos/v/renders/a.mp4",
        "videos/v/Renders/a.mp4",
        # Left out by their names, or names that look like a key.
        "videos/v/renders/.a.mp4",
        "videos/v/renders/._a.mp4",
        f"videos/v/renders/{KEY}.mp4",
    ],
)
def test_nothing_but_a_render_is_marked(path: str) -> None:
    assert marks_in([log(event(path))], REMOTE) == {}


@pytest.mark.parametrize(
    "content",
    [
        log(event(), end=""),
        log(event(at="2026-12-20T12:00:00")),
        log(event(to="abc")),
        log(event(type="sync.cloud_removed")),
        log(event(remote="mccdrive:otra")),
        log({k: v for k, v in event().items() if k != "remote"}),
        b"[1]\nnot json\n",
    ],
)
def test_a_line_that_does_not_say_all_of_it_marks_nothing(content: bytes) -> None:
    assert marks_in([content], REMOTE) == {}


@pytest.mark.parametrize("other", ["mccdrive:otra", None])
def test_a_restore_of_another_remote_cancels_nothing(other: str | None) -> None:
    later = event(type="sync.cloud_restored", at="2026-12-21T12:00:00+00:00", remote=other)

    assert marks_in([log(event(), later)], REMOTE) != {}


@pytest.mark.parametrize("reverse", [False, True])
def test_at_the_same_moment_the_greater_identifier_wins(reverse: bool) -> None:
    lines = [event(), event(type="sync.cloud_restored", event_id="evt_2")]
    if reverse:
        lines.reverse()

    assert marks_in([log(*lines)], REMOTE) == {}


def applied(
    path: str = RENDER,
    *,
    local: str | None = RENDER,
    spellings: tuple[str, ...] = (),
    excluded: tuple[str, ...] = (),
    remote: tuple[str, ...] = (),
) -> list[tuple[str, Change]]:
    here = {local: STATE} if local else {}
    differences = [
        Difference(p, Change.PUSH, s, None, BaseRelation.NONE, spellings) for p, s in here.items()
    ]
    marks = marks_in([log(event(path))], REMOTE)
    assert marks
    found = apply_marks(differences, marks, here, remote, excluded)
    return [(d.path, d.change) for d in found]


def test_a_mark_holds_its_render() -> None:
    assert applied() == [(RENDER, Change.CLOUD_CLEANED)]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"excluded": (RENDER,)},
        {"excluded": ("videos/v",)},
        {"spellings": (RENDER, "videos/v/renders/A.mp4")},
        {"remote": (RENDER,)},
        {"remote": ("videos/v/renders/A.mp4",)},
    ],
)
def test_a_mark_holds_nothing_back(kwargs: dict[str, Any]) -> None:
    assert Change.CLOUD_CLEANED not in [change for _, change in applied(**kwargs)]


@pytest.mark.parametrize("name", ["A.mp4", "a.MP4"])
def test_a_mark_with_other_capitals_holds_nothing_back(name: str) -> None:
    assert applied(f"videos/v/renders/{name}") == [(RENDER, Change.PUSH)]


def test_the_same_accent_written_in_another_form_is_the_same_name() -> None:
    composed, split = "videos/v/renders/caf\u00e9.mp4", "videos/v/renders/cafe\u0301.mp4"

    assert applied(composed, local=split) == [(split, Change.CLOUD_CLEANED)]


def test_a_mark_without_a_copy_here_is_told_by_its_path() -> None:
    assert applied(local=None) == [(RENDER, Change.CLOUD_CLEANED)]
    assert Mark(RENDER, SHA) in marks_in([log(event())], REMOTE).values()


@pytest.mark.parametrize(
    "at",
    [
        # Past the last moment in UTC, and too close to it to say anything later.
        "9999-12-31T23:59:59.999999-10:00",
        "9999-12-31T23:59:59.999999+00:00",
        "0001-01-01T00:00:00+10:00",
    ],
)
def test_a_date_without_room_to_say_later_marks_nothing(at: str) -> None:
    assert marks_in([log(event(at=at))], REMOTE) == {}
    later = event(type="sync.cloud_restored", at=at, event_id="evt_2")
    assert list(marks_in([log(event(), later)], REMOTE)) == [RENDER]
