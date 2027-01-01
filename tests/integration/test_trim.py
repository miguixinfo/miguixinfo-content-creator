"""E10-REQ-04, 05, INV-11 and INV-13: `mcc video trim`, with the renders of `test_render.py`
drawn so that each frame says its number."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.cli.api import create_app, execute
from mcc.media.adapters.outbound.files import FileTools
from mcc.media.api import nearest_frame, video_tool
from mcc.studio import wiring
from mcc.workspace.api import store_lock
from tests.integration import test_render as rendered
from tests.integration import test_video as video
from tests.support.contracts import load
from tests.support.video_files import make, numbered, numbers, sound_starts

machine = rendered.machine
made = rendered.made
sampler = rendered.sampler
renderer = rendered.renderer
world = rendered.world
ready = rendered.ready
tree = rendered.tree
sha = rendered.sha
World = rendered.World


@pytest.fixture
def final(ready: World, monkeypatch: pytest.MonkeyPatch) -> World:
    """A video in `review` with its first final version."""
    monkeypatch.setattr(rendered, "make", numbered)
    ready.render_ok()
    return ready


def order(world: World, in_s: object, out_s: object, *extra: str, render: str = "") -> list[str]:
    render = render or world.manifest["renders"][-1]["render_id"]
    return ["video", "trim", world.video_id, "--project", "uno", "--render", render,
            "--in", str(in_s), "--out", str(out_s), *extra]  # fmt: skip


def trim(world: World, in_s: object, out_s: object, *extra: str) -> dict[str, Any]:
    data: dict[str, Any] = world.made.m.ok(*order(world, in_s, out_s, *extra))["data"]
    return data


def refused(
    world: World, exit_code: int, code: str, in_s: object = 0.5, out_s: object = 2, render: str = ""
) -> dict[str, Any]:
    """The error of a trim that must leave the store as it was."""
    before = tree(world.made.m.store)
    found, document = world.made.m.run(*order(world, in_s, out_s, render=render))
    assert (found, document["error"]["code"]) == (exit_code, code), document["error"]
    assert tree(world.made.m.store) == before
    error: dict[str, Any] = document["error"]
    return error


def record(world: World, version: int) -> dict[str, Any]:
    found: dict[str, Any] = video.read(world.folder / "renders" / f"v{version:03}.json")
    return found


def test_a_trim_is_another_final_version_that_says_where_it_comes_from(final: World) -> None:
    first = final.manifest["renders"][0]

    data = trim(final, 0.5, 2)

    entry = final.manifest["renders"][-1]
    assert (final.status, data["status"], data["changed"]) == ("review", "review", True)
    assert data["render"] == entry
    assert (entry["version"], entry["kind"], entry["path"]) == (2, "final", "renders/v002.mp4")
    assert entry["sha256"] == sha(final.folder / entry["path"])
    assert numbers(final.folder / entry["path"]) == list(range(15, 60))
    assert data["parent_render_id"] == first["render_id"]
    made_of = {"source_render_id": first["render_id"], "first_frame": 15, "end_frame": 60}
    assert data["trim"] == made_of
    said = record(final, 2)
    jsonschema.validate(said, load("render.schema.json"))
    assert (said["parent_render_id"], said["trim"]) == (first["render_id"], made_of)
    original = record(final, 1)
    assert "trim" not in original
    for same in ("fingerprint", "inputs", "engine", "pieces", "aspect", "fps", "profile"):
        assert said[same] == original[same]
    assert set(said["tools"]) == {"ffmpeg", "mcc"}
    assert abs(said["measures"]["integrated_lufs"] + 14) <= 0.5
    quality = video.read(final.folder / "qa" / "quality.json")
    assert (quality["passed"], quality["sha256"]) == (True, entry["sha256"])
    assert not final.scratch.exists()
    # What the trimmed version lets do is what a render does.
    final.approve()
    assert final.status == "approved"


def test_three_trims_leave_the_earlier_versions_as_they_were(final: World) -> None:
    for end in (2.5, 2, 1.5):
        kept = tree(final.folder / "renders")
        entries = final.manifest["renders"]

        trim(final, 0, end)

        after = tree(final.folder / "renders")
        assert {name: after[name] for name in kept} == kept
        assert final.manifest["renders"][:-1] == entries


def test_a_trim_of_a_trim_is_taken_from_the_untrimmed_version(final: World) -> None:
    first = final.manifest["renders"][0]["render_id"]
    second = trim(final, 0.5, 2.5)["render"]["render_id"]

    data = trim(final, 0.5, 1.5)

    assert data["parent_render_id"] == second
    assert data["trim"] == {"source_render_id": first, "first_frame": 30, "end_frame": 60}
    assert numbers(final.folder / "renders" / "v003.mp4") == list(range(30, 60))
    assert record(final, 3)["trim"] == data["trim"]


def test_a_trim_of_a_trim_cannot_reach_what_was_cut(final: World) -> None:
    trim(final, 0.5, 2)

    refused(final, 3, "TRIM_INVALID", 0, 2)


def test_an_approved_video_loses_its_approval(final: World) -> None:
    final.approve()

    trim(final, 0, 2)

    assert (final.status, final.manifest["approval"]) == ("review", None)
    assert final.manifest["decisions"][-1]["decision"] == "approved"


@pytest.mark.parametrize("approved", [False, True])
def test_a_trim_that_fails_its_control_changes_nothing(
    final: World, monkeypatch: pytest.MonkeyPatch, approved: bool
) -> None:
    if approved:
        final.approve()

    def small(self: object, source: str, target: str, *args: Any) -> None:
        make(Path(target), frames=45, size="720x1280")

    with monkeypatch.context() as patched:
        patched.setattr(FileTools, "cut", small)
        error = refused(final, 3, "QUALITY_FAILED")

    assert [f["code"] for f in error["details"]["failures"]] == ["RESOLUTION"]
    assert Path(error["details"]["path"]).is_file()
    assert trim(final, 0.5, 2)["render"]["version"] == 2


@pytest.mark.parametrize(
    ("in_s", "out_s"),
    [
        (-1, 2),
        (0, 1000),
        (1, 1.5),
        (2, 2),
        (2, 1),
        ("nan", 2),
        (0, "nan"),
        (0, "inf"),
        ("-inf", 2),
    ],
)
def test_a_part_that_is_not_one_is_refused(final: World, in_s: object, out_s: object) -> None:
    refused(final, 3, "TRIM_INVALID", in_s, out_s)


def test_the_whole_video_is_not_a_trim(final: World) -> None:
    frames = record(final, 1)["measures"]["frames"]

    refused(final, 3, "TRIM_INVALID", 0, frames / 30)
    assert trim(final, 0, (frames - 1) / 30)["render"]["version"] == 2


def test_only_the_current_final_version_is_trimmed(final: World) -> None:
    first = final.manifest["renders"][0]["render_id"]
    trim(final, 0, 2)

    refused(final, 5, "RENDER_SUPERSEDED", 0, 1.5, render=first)
    refused(final, 4, "RENDER_NOT_FOUND", 0, 1.5, render="rnd_00000000000000000000000000")


def test_a_render_registered_while_trimming_wins(
    final: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = final.manifest["renders"][0]["render_id"]
    cut = FileTools.cut

    def then_another(self: FileTools, *args: Any) -> None:
        cut(self, *args)
        manifest = final.manifest
        later = {**manifest["renders"][0], "version": 2, "path": "renders/v002.mp4"}
        later["render_id"] = "rnd_00000000000000000000000000"
        manifest["renders"].append(later)
        (final.folder / "video.json").write_text(json.dumps(manifest), "utf-8")

    monkeypatch.setattr(FileTools, "cut", then_another)

    found, document = final.made.m.run(*order(final, 0, 2, render=first))

    assert (found, document["error"]["code"]) == (5, "RENDER_SUPERSEDED")
    assert len(final.manifest["renders"]) == 2
    assert not (final.folder / "renders" / "v002.mp4").exists()


def test_a_control_that_cannot_be_written_does_not_hide_the_version(final: World) -> None:
    final.approve()
    quality = final.folder / "qa" / "quality.json"
    quality.unlink()
    quality.mkdir()

    document = final.made.m.ok(*order(final, 0, 2))

    assert [w["code"] for w in document["warnings"]] == ["QUALITY_NOT_WRITTEN"]
    assert document["data"]["render"] == final.manifest["renders"][-1]
    assert (final.status, final.manifest["approval"]) == ("review", None)


def test_a_source_changed_while_trimming_is_discarded(
    final: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut = FileTools.cut

    def then_change(self: FileTools, source: str, *args: Any) -> None:
        cut(self, source, *args)
        Path(source).write_bytes(b"another thing")

    monkeypatch.setattr(FileTools, "cut", then_change)
    before = final.manifest

    found, document = final.made.m.run(*order(final, 0, 2))

    assert (found, document["error"]["code"]) == (5, "RENDER_CHANGED")
    assert final.manifest == before


def test_a_video_sent_back_while_trimming_takes_no_version(
    final: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut = FileTools.cut
    asked = order(final, 0, 2)

    def then_back(self: FileTools, *args: Any) -> None:
        cut(self, *args)
        manifest = final.manifest | {"status": "production"}
        (final.folder / "video.json").write_text(json.dumps(manifest), "utf-8")

    monkeypatch.setattr(FileTools, "cut", then_back)

    found, document = final.made.m.run(*asked)

    assert (found, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    assert (final.status, len(final.manifest["renders"])) == ("production", 1)
    assert not (final.folder / "renders" / "v002.mp4").exists()


def test_a_render_that_is_not_an_identifier_is_not_repeated(final: World) -> None:
    error = refused(final, 3, "INVALID_IDENTIFIER", render="not-a-render")

    assert "not-a-render" not in json.dumps(error)


def test_an_unknown_profile_is_said_before_encoding(
    final: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = final.made.m.folder("uno") / "project.yaml"
    text = project.read_text("utf-8")
    project.write_text(text.replace("output_profile: null", "output_profile: cine"))
    monkeypatch.setattr(FileTools, "cut", None)

    refused(final, 3, "MANIFEST_INVALID")


@pytest.mark.parametrize("status", ["production", "archived"])
def test_a_state_without_a_version_to_look_at_is_refused(final: World, status: str) -> None:
    if status == "archived":
        final.approve()
    final.made.m.ok(*video.move(final.video_id, status))

    error = refused(final, 5, "INVALID_TRANSITION")

    assert error["details"] == {"from": status, "allowed": ["review", "approved"]}


def test_footage_is_not_trimmed_here(machine: video.Machine) -> None:
    video.project(machine, kind="footage")
    video_id = video.new_video(machine)
    before = tree(machine.store)

    found, document = machine.run(
        "video",
        "trim",
        video_id,
        "--project",
        "uno",
        "--render",
        "rnd_1",
        "--in",
        "0",
        "--out",
        "2",
    )

    assert (found, document["error"]["code"]) == (3, "WRONG_VIDEO_KIND")
    assert tree(machine.store) == before


@pytest.mark.parametrize("gone", [True, False])
def test_a_version_that_does_not_say_how_it_was_made_is_refused(final: World, gone: bool) -> None:
    provenance = final.folder / "renders" / "v001.json"
    if gone:
        provenance.unlink()
    else:
        other = record(final, 1) | {"sha256": "0" * 64}
        provenance.write_text(json.dumps(other), "utf-8")

    error = refused(final, 3, "EVIDENCE_MISSING")

    assert error["details"]["evidence"] == "provenance"


def test_a_source_that_is_not_the_registered_one_is_refused(final: World) -> None:
    second = trim(final, 0, 2)["render"]["render_id"]
    (final.folder / "renders" / "v001.mp4").write_bytes(b"another thing")

    error = refused(final, 5, "RENDER_CHANGED", 0, 1.5, render=second)

    assert error["details"]["render_id"] == final.manifest["renders"][0]["render_id"]
    (final.folder / "renders" / "v001.mp4").unlink()
    refused(final, 5, "RENDER_CHANGED", 0, 1.5, render=second)


def test_with_dry_run_nothing_is_written(final: World) -> None:
    before = tree(final.made.m.store)

    data = trim(final, 0.5, 2, "--dry-run")

    assert tree(final.made.m.store) == before
    assert data["changed"] is False
    assert (data["duration_s"], data["plan"]["to"]) == (1.5, "review")
    assert not final.scratch.exists()


def test_the_other_project_stays_the_same(final: World) -> None:
    final.made.video("dos")
    other = tree(final.made.m.store / "projects" / "dos")
    asked = order(final, 0, 2)

    trim(final, 0, 2)
    asked[asked.index("uno")] = "dos"
    found, document = final.made.m.run(*asked)

    assert (found, document["error"]["code"]) == (4, "VIDEO_NOT_FOUND")
    assert tree(final.made.m.store / "projects" / "dos") == other


def test_a_trim_waits_for_the_turn_of_the_renders(
    final: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wiring, "RENDER_TURN_S", 0.1)

    with store_lock("uno", f"render-{final.video_id}", timeout=1):
        refused(final, 5, "WRITE_LOCKED")


def test_the_progress_goes_up_to_the_end(final: World) -> None:
    final.made.m.capsys.readouterr()

    assert execute(create_app(), order(final, 0, 2)) == 0

    lines = [json.loads(line) for line in final.made.m.capsys.readouterr().err.splitlines()]
    said = [line["pct"] for line in lines if line["type"] == "progress"]
    assert {line["stage"] for line in lines if line["type"] == "progress"} == {"trim"}
    assert said == sorted(said)
    assert (said[-2], said[-1]) == (90, 100)


def test_a_stopped_trim_leaves_no_version_nor_process(final: World, tmp_path: Path) -> None:
    """As the panel cancels it: SIGTERM to the group, while ffmpeg encodes."""
    real = ffmpeg_path()
    started = tmp_path / "started"
    folder = tmp_path / "bin"
    folder.mkdir()
    slow = folder / "ffmpeg"
    # Stands for an encoding that takes long; `-version` is answered by the real one.
    slow.write_text(
        f'#!/bin/sh\n[ "$1" = -version ] && exec {real} "$@"\necho $$ > {started}.part\n'
        f"mv {started}.part {started}\nexec sleep 60\n"
    )
    slow.chmod(0o755)
    before = tree(final.folder)
    environment = os.environ | {"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}
    process = subprocess.Popen(
        [sys.executable, "-m", "mcc.cli.wiring", *order(final, 0, 2)],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_for(started.exists)
        child = int(started.read_text())
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=10)
        wait_for(lambda: not alive(child))
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode != 0
    assert tree(final.folder) == before
    # What it left in the work folder is swept by the next one.
    assert trim(final, 0, 2)["render"]["version"] == 2
    assert not final.scratch.exists()


def ffmpeg_path() -> str:
    found = shutil.which("ffmpeg")
    assert found is not None
    return found


def wait_for(done: Callable[[], bool]) -> None:
    limit = time.monotonic() + 20
    while not done():
        assert time.monotonic() < limit
        time.sleep(0.05)


def alive(pid: int) -> bool:
    try:
        # A zombie whose parent died is reaped by init: what counts is that it does not run.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.parametrize("rate", ["30", "30000/1001"])
@pytest.mark.parametrize(("first", "last"), [(0, 45), (37, 112), (100, 150)])
def test_the_frames_and_the_sound_are_the_asked_ones(
    tmp_path: Path, rate: str, first: int, last: int
) -> None:
    """E10-REQ-04.4, with the sound starting ten frames after the first one."""
    source = numbered(tmp_path / "source.mp4", frames=150, rate=rate, size="160x90",
                      sound_from=first + 10)  # fmt: skip
    told: list[int] = []
    target = tmp_path / "cut.mp4"

    video_tool().cut(str(source), str(target), Fraction(rate), first, last, told.append)

    assert numbers(target) == list(range(first, last))
    measures = video_tool().probe(str(target))
    stream = measures.video
    assert stream is not None
    assert Fraction(stream.average_rate or 0) == Fraction(rate)
    frame = 1 / Fraction(rate)
    assert abs(sound_starts(target) - 10 * frame) < frame
    assert told[-1] == 100


@pytest.mark.parametrize(
    ("seconds", "rate", "frame"),
    [
        (0, "30", 0),
        (3.5, "30", 105),
        (0.125, "4", 1),
        (0.0166, "30", 0),
        (2.1, "30", 63),
        (10.01, "30000/1001", 300),
        (1.001, "30000/1001", 30),
        (-1, "30", -30),
    ],
)
def test_the_nearest_frame(seconds: float, rate: str, frame: int) -> None:
    assert nearest_frame(seconds, Fraction(rate)) == frame
