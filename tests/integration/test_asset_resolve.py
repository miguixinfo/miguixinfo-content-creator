"""E10-REQ-02.7, 02.9, INV-13: `mcc asset resolve` also says when a render was made and at
what rate, from `renders/vNNN.json`, and only reads."""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.integration import test_approval as approval
from tests.integration import test_project_state as state

Machine = state.Machine
machine = state.machine
tree = state.tree

CREATED_AT = "2026-03-04T05:06:07+00:00"
NOTHING = (None, None)


def record_of(m: Machine) -> Path:
    return approval.manifest(m).parent / "renders" / "v001.json"


def record(render_id: str, **fields: Any) -> bytes:
    return json.dumps({"render_id": render_id, "created_at": CREATED_AT, **fields}).encode()


def resolved(m: Machine, render_id: str) -> tuple[Any, Any]:
    """The two facts, checking that nothing else changes and that nothing is written."""
    before = tree(m.folder())
    document = m.ok("asset", "resolve", render_id, "--project", "uno")
    assert tree(m.folder()) == before
    assert document["warnings"] == []
    data = document["data"]
    assert data["render_id"] == render_id
    assert data["path"].endswith("/renders/v001.mp4")
    return data["created_at"], data["frame_rate"]


@pytest.mark.parametrize(
    ("fields", "rate"),
    [
        ({"fps": 30}, "30"),
        ({"frame_rate": "30"}, "30"),
        ({"frame_rate": "30000/1001", "fps": 30}, "30000/1001"),
        ({"fps": "30000/1001"}, "30000/1001"),
        ({"frame_rate": None, "fps": 25}, "25"),
    ],
)
def test_the_date_and_the_rate_come_from_the_provenance(
    machine: Machine, fields: dict[str, Any], rate: str
) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, **fields))

    assert resolved(machine, render_id) == (CREATED_AT, rate)


def test_an_imported_render_has_neither(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)

    assert resolved(machine, render_id) == NOTHING


@pytest.mark.parametrize(
    "value", [0, -30, 29.97, True, "", "30fps", "30/0", "0/1", " 30", "30\n", [30], {}]
)
def test_a_rate_that_is_not_exact_is_not_given(machine: Machine, value: Any) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, fps=value))

    assert resolved(machine, render_id) == (CREATED_AT, None)


@pytest.mark.parametrize("value", [None, 3, "", "ayer", ["2026-03-04"]])
def test_a_date_that_is_not_one_is_not_given(machine: Machine, value: Any) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, created_at=value, fps=30))

    assert resolved(machine, render_id) == (None, "30")


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{not json",
        b"\xff\xfe\x00",
        b"[1, 2]",
        b'"30"',
        b"null",
        b"[" * 100_000,
        b'{"fps": ' + b"9" * 10_000 + b"}",
    ],
)
def test_a_broken_provenance_does_not_break_the_order(machine: Machine, content: bytes) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(content)

    assert resolved(machine, render_id) == NOTHING


def test_a_provenance_that_is_too_long_is_not_read(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, fps=30) + b" " * (256 * 1024))

    assert resolved(machine, render_id) == NOTHING


def test_the_provenance_of_another_render_is_not_taken(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(approval.UNKNOWN_RENDER, fps=30))

    assert resolved(machine, render_id) == NOTHING


def test_a_linked_provenance_is_not_followed(machine: Machine, tmp_path: Path) -> None:
    _, render_id = approval.reviewed(machine)
    outside = tmp_path / "v001.json"
    outside.write_bytes(record(render_id, fps=30))
    record_of(machine).symlink_to(outside)

    assert resolved(machine, render_id) == NOTHING

    # Not even to another file of the same folder.
    record_of(machine).unlink()
    beside = record_of(machine).with_name("v009.json")
    beside.write_bytes(record(render_id, fps=30))
    record_of(machine).symlink_to(beside)

    assert resolved(machine, render_id) == NOTHING


def test_a_provenance_that_is_not_a_plain_file_is_not_read(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).mkdir()

    assert resolved(machine, render_id) == NOTHING
