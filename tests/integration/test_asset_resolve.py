"""E10-REQ-02.7, 02.9, INV-13: `mcc asset resolve` also says when a render was made and at
what rate, from `renders/vNNN.json`, and only reads."""

import errno
import json
import os
import signal
from collections.abc import Iterator
from contextlib import contextmanager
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
LIMIT = 256 * 1024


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


@pytest.mark.parametrize("fps", [30, 25])
@pytest.mark.parametrize("value", ["", "bad"])
def test_an_invalid_frame_rate_does_not_fall_back_to_fps(
    machine: Machine, value: str, fps: int
) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, frame_rate=value, fps=fps))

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


@pytest.mark.parametrize(
    ("size", "expected"),
    [(LIMIT - 1, (CREATED_AT, "30")), (LIMIT, (CREATED_AT, "30")), (LIMIT + 1, NOTHING)],
)
def test_a_provenance_is_read_up_to_256_kib(
    machine: Machine, size: int, expected: tuple[Any, Any]
) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, fps=30).ljust(size))

    assert resolved(machine, render_id) == expected


def test_an_error_while_reading_the_provenance_gives_neither(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, fps=30))
    inode = record_of(machine).stat().st_ino
    opened = os.fdopen
    failures: list[int] = []

    def failing(handle: int, *args: Any, **kwargs: Any) -> Any:
        file = opened(handle, *args, **kwargs)
        if os.fstat(handle).st_ino == inode:

            def read(size: int = -1) -> bytes:
                failures.append(size)
                raise OSError(errno.EIO, "I/O error")

            file.read = read
        return file

    monkeypatch.setattr(os, "fdopen", failing)

    assert resolved(machine, render_id) == NOTHING
    assert failures


def test_a_render_that_is_not_an_mp4_has_no_provenance(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)
    manifest = approval.manifest(machine)
    document = manifest.read_text()
    assert "renders/v001.mp4" in document
    manifest.write_text(document.replace("renders/v001.mp4", "renders/v001.mov"))
    renders = manifest.parent / "renders"
    (renders / "v001.mp4").rename(renders / "v001.mov")
    # Neither of the names that could be taken for its provenance is read.
    for name in ("v001.json", "v001.mov.json"):
        (renders / name).write_bytes(record(render_id, fps=30))

    data = machine.ok("asset", "resolve", render_id, "--project", "uno")["data"]

    assert data["path"].endswith("/renders/v001.mov")
    assert (data["created_at"], data["frame_rate"]) == NOTHING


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


@contextmanager
def within(seconds: int) -> Iterator[None]:
    """Fails, instead of hanging, if the block waits for a writer."""

    class Blocked(BaseException):
        pass

    def stop(*_: object) -> None:
        raise Blocked

    previous = signal.signal(signal.SIGALRM, stop)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def test_a_pipe_in_place_of_the_provenance_does_not_block(machine: Machine) -> None:
    _, render_id = approval.reviewed(machine)
    os.mkfifo(record_of(machine))

    with within(10):
        assert resolved(machine, render_id) == NOTHING


@pytest.mark.parametrize(
    ("parent", "said"),
    [
        ("rnd_" + "1" * 26, "rnd_" + "1" * 26),
        (None, None),
        ("rnd_1", None),
        (["rnd_" + "1" * 26], None),
        ("/home/x", None),
    ],
)
def test_a_trim_says_the_version_it_comes_from(machine: Machine, parent: Any, said: Any) -> None:
    _, render_id = approval.reviewed(machine)
    record_of(machine).write_bytes(record(render_id, fps=30, parent_render_id=parent))

    data = machine.ok("asset", "resolve", render_id, "--project", "uno")["data"]

    assert data["parent_render_id"] == said
