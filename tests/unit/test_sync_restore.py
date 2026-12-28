"""E06-REQ-11.14, 11.15: what `restore` can do with each render that is marked."""

import hashlib
from typing import Any

import pytest

from mcc.storage.domain.compare import FileState
from mcc.storage.domain.exclusions import Reason
from mcc.storage.domain.marks import Mark
from mcc.storage.domain.restore import Action, Item, Problem, plan_restore

RENDER = "videos/v/renders/a.mp4"
SHA = hashlib.sha256(b"one").hexdigest()
STATE = FileState(SHA, 3)
OTHER = FileState(hashlib.sha256(b"two").hexdigest(), 3)
MARKS = {RENDER: Mark(RENDER, SHA)}


def planned(**sides: Any) -> tuple[Item, ...]:
    given: dict[str, Any] = {"local": {RENDER: STATE}, "remote": {}, "excluded": {}} | sides
    return plan_restore({"v": "vid_01"}, MARKS, given["local"], given["remote"], given["excluded"])


@pytest.mark.parametrize(
    ("sides", "action", "problem"),
    [
        ({}, Action.UPLOAD, None),
        ({"remote": {RENDER: STATE}}, Action.UNMARK, None),
        ({"remote": {RENDER: STATE}, "local": {}}, Action.UNMARK, None),
        ({"remote": {RENDER: OTHER}}, None, Problem.CLOUD_CONFLICT),
        ({"remote": {RENDER: OTHER}, "local": {RENDER: OTHER}}, None, Problem.CLOUD_CONFLICT),
        ({"remote": {"videos/v/renders/A.mp4": STATE}}, None, Problem.CLOUD_CONFLICT),
        ({"local": {}}, None, Problem.NO_LOCAL_COPY),
        ({"local": {"videos/v/renders/A.mp4": STATE}}, None, Problem.NO_LOCAL_COPY),
        ({"local": {RENDER: OTHER}}, None, Problem.CHANGED),
        ({"excluded": {RENDER: Reason.SECRET_CONTENT}}, None, Problem.SECRET),
        ({"excluded": {"videos/v/renders": Reason.LINK}}, None, Problem.LINKED),
        ({"excluded": {RENDER: Reason.SPECIAL}}, None, Problem.LINKED),
    ],
)
def test_only_the_marked_content_goes_up(
    sides: dict[str, Any], action: Action | None, problem: Problem | None
) -> None:
    [item] = planned(**sides)

    assert (item.action, item.problem, item.video_id) == (action, problem, "vid_01")


def test_only_the_marks_of_the_videos_asked_for() -> None:
    assert plan_restore({"w": "vid_02"}, MARKS, {RENDER: STATE}, {}, {}) == ()
