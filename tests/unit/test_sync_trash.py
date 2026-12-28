"""E06-REQ-11: which paths may ever leave the cloud, the name of a list and the mark before."""

import json

import pytest

from mcc.storage.domain.cleanup import is_removable, plan_id_of
from mcc.storage.domain.marks import STARTED, marks_in

RENDER = "videos/v/renders/v001.mp4"


@pytest.mark.parametrize(
    ("path", "removable"),
    [
        (RENDER, True),
        ("videos/v/renders/v001-proxy.MP4", True),
        ("videos/v/renders/v001.json", False),
        ("videos/v/video.json", False),
        ("videos/v/renders/old/v001.mp4", False),
        ("videos/v/publications/canal.json", False),
        ("videos/../renders/v001.mp4", False),
        ("library/raw/a.mp4", False),
        ("events/a.jsonl", False),
        ("spend/a.jsonl", False),
        ("project.yaml", False),
        ("renders/v001.mp4", False),
    ],
)
def test_only_the_videos_of_renders_may_be_taken_out(path: str, removable: bool) -> None:
    assert is_removable(path) is removable


def test_the_name_of_a_list_changes_with_anything_of_it() -> None:
    files = [(RENDER, "a" * 64, 3)]
    name = plan_id_of("p", "r:c", ["vid_1", "vid_2"], files)

    assert name == plan_id_of("p", "r:c", ["vid_2", "vid_1", "vid_1"], files)
    others = [
        plan_id_of("q", "r:c", ["vid_1", "vid_2"], files),
        plan_id_of("p", "r:d", ["vid_1", "vid_2"], files),
        plan_id_of("p", "r:c", ["vid_1"], files),
        plan_id_of("p", "r:c", ["vid_1", "vid_2"], []),
        plan_id_of("p", "r:c", ["vid_1", "vid_2"], [(RENDER, "b" * 64, 3)]),
        plan_id_of("p", "r:c", ["vid_1", "vid_2"], [(RENDER, "a" * 64, 4)]),
    ]
    assert name not in others and len(set(others)) == len(others)


def test_the_event_written_before_marks_too() -> None:
    line = {"type": STARTED, "at": "2026-12-28T12:00:00+00:00", "event_id": "evt_1"}
    line |= {"subject_id": RENDER, "from": "vid_1", "to": "a" * 64, "remote": "r:c"}

    marks = marks_in([(json.dumps(line) + "\n").encode()], "r:c")

    assert [(m.path, m.sha256) for m in marks.values()] == [(RENDER, "a" * 64)]
