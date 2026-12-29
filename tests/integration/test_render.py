"""E04-REQ-10, 11, INV-11 and INV-13: `mcc video render` with HyperFrames replaced by a
renderer that writes real little files with ffmpeg. HyperFrames itself is in `tests/render/`."""

import errno
import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.cli.api import create_app, execute
from mcc.shared.api import RENDER_FAILED, TOOL_MISSING, CommandError
from mcc.studio import wiring
from mcc.studio.adapters.outbound import render_files
from mcc.studio.application.render import Renderer
from mcc.workspace.adapters.outbound import manifests as manifest_files
from mcc.workspace.adapters.outbound import renders as render_store
from mcc.workspace.api import store_lock
from tests.integration import test_compose as compose
from tests.integration import test_frames as frames
from tests.integration import test_project_state as state
from tests.integration import test_video as video
from tests.support.contracts import load
from tests.support.video_files import make

machine = state.machine
tree = state.tree
made = compose.made
sampler = frames.sampler

# The tone of `make` sits near -21 LUFS; mastering brings it to -14.
TOOLS = {"hyperframes": "0.0.0", "gsap": "3.15.0", "node": "22.0.0", "chrome": "Chrome 1",
         "ffmpeg": "6"}  # fmt: skip


@dataclass
class FakeRenderer:
    """Writes what HyperFrames would: the frames of the composition, with a tone."""

    calls: list[dict[str, Any]] = field(default_factory=list)
    made: dict[str, Any] = field(default_factory=dict)
    during: Callable[[], None] | None = None
    fails: BaseException | None = None
    missing: bool = False
    network: str = "namespace"

    def __call__(self, *args: object) -> "FakeRenderer":
        return self

    def tools(self) -> Mapping[str, str]:
        if self.missing:
            raise CommandError(TOOL_MISSING, "Falta Chrome.", "Instálalo.")
        return TOOLS

    def render(
        self,
        folder: Path,
        *,
        fps: int,
        final: bool,
        seconds: float,
        progress: Callable[[int], None],
    ) -> tuple[Path, Mapping[str, Any]]:
        page = (folder / "composition" / "index.html").read_text("utf-8")
        duration = float(re.search(r'data-duration="([0-9.]+)"', page)[1])  # type: ignore[index]
        self.calls.append({"final": final, "seconds": seconds, "folder": folder, "fps": fps})
        if self.during is not None:
            self.during()
        if self.fails is not None:
            (folder / "render.mp4").write_bytes(b"half a file")
            raise self.fails
        progress(50)
        output = folder / "render.mp4"
        make(output, frames=math.ceil(duration * fps), **self.made)
        return output, {"quality": "fake", "workers": 1, "network": self.network}


@pytest.fixture
def renderer(monkeypatch: pytest.MonkeyPatch) -> FakeRenderer:
    fake = FakeRenderer()
    monkeypatch.setattr(wiring, "HyperframesRenderer", fake)
    return fake


@dataclass
class World(frames.World):
    renderer: FakeRenderer

    def order_render(self, *extra: str, project: str = "uno") -> tuple[str, ...]:
        return ("video", "render", self.video_id, "--project", project, *extra)

    def render_ok(self, *extra: str) -> dict[str, Any]:
        data: dict[str, Any] = self.made.m.ok(*self.order_render(*extra))["data"]
        return data

    def failed(self, exit_code: int, code: str, *extra: str) -> dict[str, Any]:
        found, document = self.made.m.run(*self.order_render(*extra))
        assert (found, document["error"]["code"]) == (exit_code, code), document
        error: dict[str, Any] = document["error"]
        return error

    def move(self, to: str) -> tuple[int, dict[str, Any]]:
        return self.made.m.run(*video.move(self.video_id, to))

    @property
    def manifest(self) -> dict[str, Any]:
        return video.read(self.folder / "video.json")

    @property
    def status(self) -> str:
        return str(self.manifest["status"])

    @property
    def scratch(self) -> Path:
        return self.made.scratch / "studio" / "uno" / self.video_id / "render"

    def review_sheet(self) -> None:
        sheet = self.sheet()["sheet"]
        self.note(sheet)

    def approve(self) -> str:
        render_id: str = self.manifest["renders"][-1]["render_id"]
        order = ("video", "approve", self.video_id, "--project", "uno", "--render", render_id)
        self.made.m.ok(*order, "--by", "owner", "--source", "chat")
        return render_id

    def nothing_registered(self) -> None:
        assert self.manifest["renders"] == []
        assert not list(self.folder.glob("renders/*"))


@pytest.fixture
def world(made: compose.Studio, sampler: frames.FakeSampler, renderer: FakeRenderer) -> World:
    video_id, folder = made.video()
    made.m.ok(*video.move(video_id, "production"))
    return World(made, sampler, video_id, folder, renderer)


@pytest.fixture
def ready(world: World) -> World:
    world.review_sheet()
    return world


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_render_that_passes_is_version_one_and_waits_for_review(
    ready: World, capsys: pytest.CaptureFixture[str]
) -> None:
    data = ready.render_ok()

    mp4 = ready.folder / "renders" / "v001.mp4"
    assert (data["status"], ready.status) == ("review", "review")
    (entry,) = ready.manifest["renders"]
    assert entry == data["render"]
    assert (entry["version"], entry["path"], entry["kind"]) == (1, "renders/v001.mp4", "final")
    assert entry["sha256"] == sha(mp4)
    assert entry["duration_s"] == data["measures"]["duration_s"]
    assert data["quality"] == {"profile": "vertical-1080p", "passed": True}
    assert abs(data["measures"]["integrated_lufs"] + 14) <= 0.5
    assert data["measures"]["true_peak_dbtp"] <= -1.0
    assert [e["type"] for e in ready.made.m.events()][-3:] == [
        "video.render_started",
        "video.render_registered",
        "video.review_requested",
    ]
    assert not ready.scratch.exists()
    assert ready.renderer.calls[0]["final"] is True
    assert ready.renderer.calls[0]["seconds"] > 300
    quality = json.loads((ready.folder / "qa" / "quality.json").read_bytes())
    jsonschema.validate(quality, load("quality.schema.json"))
    assert (quality["passed"], quality["sha256"]) == (True, entry["sha256"])


def test_the_provenance_says_what_the_version_was_made_from(ready: World) -> None:
    data = ready.render_ok()

    record = json.loads((ready.folder / "renders" / "v001.json").read_bytes())
    jsonschema.validate(record, load("render.schema.json"))
    composed = ready.made.compose(ready.video_id, "--dry-run")
    assert record["fingerprint"] == data["fingerprint"] == composed["fingerprint"]
    assert record["inputs"] == composed["inputs"]
    assert (record["render_id"], record["version"]) == (data["render"]["render_id"], 1)
    assert (record["width"], record["height"], record["fps"]) == (1080, 1920, 30)
    assert record["size_bytes"] == (ready.folder / "renders" / "v001.mp4").stat().st_size
    for name, path in (
        ("script.json", "script.json"),
        ("voice/timings.json", "voice/timings.json"),
        ("assets/voz.wav", "voice/take-01.wav"),
        ("scenes.js", "scenes.js"),
    ):
        assert compose.marks(record)[name] == sha(ready.folder / path)
    assert (record["engine"], record["pieces"]) == ("v1", ["noche"])
    assert record["tools"] == {**TOOLS, "mcc": version("miguixinfo-content-creator")}
    assert record["settings"]["quality"] == "fake"
    assert "gain_db" in record["settings"]
    assert record["sha256"] == sha(ready.folder / "renders" / "v001.mp4")
    assert record["measures"] == data["measures"]
    assert record["created_at"].endswith("+00:00")
    text = json.dumps(record)
    for private in (str(ready.made.m.store), str(ready.made.scratch), str(ready.made.repository)):
        assert private not in text
    assert '"/' not in text.replace('"30/1"', "")


def test_resolving_a_rendered_version_gives_its_date_and_rate(ready: World) -> None:
    render_id = ready.render_ok()["render"]["render_id"]
    record = video.read(ready.folder / "renders" / "v001.json")

    data = ready.made.m.ok("asset", "resolve", render_id, "--project", "uno")["data"]

    assert data["created_at"] == record["created_at"]
    assert data["frame_rate"] == str(record["fps"])


def test_progress_goes_to_stderr_as_the_contract_says(ready: World) -> None:
    ready.made.m.capsys.readouterr()

    exit_code = execute(create_app(), ready.order_render())

    said = ready.made.m.capsys.readouterr()
    lines = [json.loads(line) for line in said.err.splitlines()]
    (line,) = [line for line in lines if line["type"] == "progress"]
    assert exit_code == 0
    assert line == {"type": "progress", "stage": "render", "pct": 50,
                    "request_id": json.loads(said.out)["meta"]["request_id"]}  # fmt: skip


def test_a_second_render_is_version_two_and_one_is_not_touched(ready: World) -> None:
    ready.render_ok()
    first = sha(ready.folder / "renders" / "v001.mp4")
    ready.made.m.ok(*video.move(ready.video_id, "production"))

    data = ready.render_ok()

    assert data["render"]["version"] == 2
    assert sha(ready.folder / "renders" / "v001.mp4") == first
    assert ready.status == "review"


def test_an_approved_video_keeps_its_approval_if_the_new_render_fails(ready: World) -> None:
    ready.render_ok()
    render_id = ready.approve()
    before = ready.manifest
    ready.renderer.made = {"volume_db": None}

    ready.failed(3, "QUALITY_FAILED")

    assert ready.manifest == before
    assert (ready.status, ready.manifest["approval"]["render_id"]) == ("approved", render_id)


def test_a_new_render_of_an_approved_video_waits_for_review_again(ready: World) -> None:
    ready.render_ok()
    ready.approve()
    approved = sha(ready.folder / "renders" / "v001.mp4")

    data = ready.render_ok()

    assert (data["render"]["version"], ready.status) == (2, "review")
    assert ready.manifest["approval"] is None
    assert ready.manifest["decisions"][-1]["decision"] == "approved"
    assert sha(ready.folder / "renders" / "v001.mp4") == approved


def test_a_render_without_audio_and_of_another_size_says_both(ready: World) -> None:
    ready.renderer.made = {"volume_db": None, "size": "720x1280"}

    error = ready.failed(3, "QUALITY_FAILED")

    failed = [failure["code"] for failure in error["details"]["failures"]]
    assert failed == ["RESOLUTION", "AUDIO_STREAM"]
    assert "no tiene audio" in error["message"]
    assert ready.status == "production"
    ready.nothing_registered()
    kept = Path(error["details"]["path"])
    assert kept.is_file() and kept.parent == ready.scratch
    assert [entry.name for entry in ready.scratch.iterdir()] == ["failed.mp4"]
    quality = json.loads((ready.folder / "qa" / "quality.json").read_bytes())
    assert quality["passed"] is False
    assert quality["measures"]["width"] == 720
    assert [e["type"] for e in ready.made.m.events()][-2:] == [
        "video.render_started",
        "video.production_started",
    ]
    ready.renderer.made = {}
    assert ready.render_ok()["render"]["version"] == 1


def test_the_profile_of_the_project_is_the_one_asked(ready: World) -> None:
    project = ready.made.m.folder("uno") / "project.yaml"
    text = project.read_text("utf-8")
    project.write_text(text.replace("output_profile: null", "output_profile: horizontal-1080p"))

    error = ready.failed(3, "QUALITY_FAILED")

    assert [f["code"] for f in error["details"]["failures"]] == ["RESOLUTION"]
    project.write_text(text.replace("output_profile: null", "output_profile: cine"))
    ready.failed(3, "MANIFEST_INVALID")


def test_without_the_reviewed_sheet_nothing_is_rendered(world: World) -> None:
    before = tree(world.made.m.store)

    error = world.failed(3, "EVIDENCE_MISSING")

    assert error["details"]["evidence"] == "reviewed_frames"
    assert world.renderer.calls == []
    assert tree(world.made.m.store) == before


@pytest.mark.parametrize("status", ["render", "approved"])
def test_a_changed_scene_asks_for_a_new_sheet_in_every_state(ready: World, status: str) -> None:
    ready.render_ok()
    ready.approve() if status == "approved" else ready.made.m.ok(
        *video.move(ready.video_id, "production")
    )
    if status == "render":
        ready.made.m.ok(*video.move(ready.video_id, "render"))
    (ready.folder / "scenes.js").write_bytes(compose.SCENES + b"// more\n")

    ready.failed(3, "EVIDENCE_MISSING")

    assert ready.status == status


@pytest.mark.parametrize("status", ["idea", "script", "review", "rejected", "archived"])
def test_a_final_render_is_only_asked_in_three_states(ready: World, status: str) -> None:
    ready.render_ok()
    video.edit(ready.folder / "video.json", status=status)
    before = tree(ready.made.m.store)

    error = ready.failed(5, "INVALID_TRANSITION")

    assert error["details"]["allowed"] == ["production", "render", "approved"]
    assert tree(ready.made.m.store) == before
    assert len(ready.renderer.calls) == 1


@pytest.mark.parametrize("approved", [False, True])
def test_a_preview_needs_no_sheet_and_moves_nothing(ready: World, approved: bool) -> None:
    if approved:
        ready.render_ok()
        ready.approve()
    else:
        (ready.folder / "scenes.js").write_bytes(compose.SCENES + b"// not looked at\n")
    before = ready.manifest

    data = ready.render_ok("--preview")

    after = ready.manifest
    assert data["render"]["kind"] == "preview" and data["quality"] is None
    assert (after["status"], after["approval"]) == (before["status"], before["approval"])
    assert after["renders"][:-1] == before["renders"]
    assert ready.renderer.calls[-1]["final"] is False
    record = ready.folder / data["provenance"]
    assert json.loads(record.read_bytes())["profile"] is None


def test_with_dry_run_nothing_is_written_or_drawn(ready: World) -> None:
    before = tree(ready.made.m.store), tree(ready.made.scratch)

    data = ready.render_ok("--dry-run")

    assert data["changed"] is False
    assert data["plan"]["to"] == "review"
    assert (tree(ready.made.m.store), tree(ready.made.scratch)) == before
    assert ready.renderer.calls == []


def test_a_video_of_another_project_is_not_found(ready: World) -> None:
    video.project(ready.made.m, "dos")
    before = tree(ready.made.m.store)

    found, document = ready.made.m.run(*ready.order_render(project="dos"))

    assert (found, document["error"]["code"]) == (4, "VIDEO_NOT_FOUND")
    assert tree(ready.made.m.store) == before
    assert ready.renderer.calls == []


def test_two_projects_render_apart(ready: World) -> None:
    video_id, _ = ready.made.video("dos")
    ready.made.m.ok(*video.move(video_id, "production", "dos"))
    other = tree(ready.made.m.store / "projects" / "dos")

    ready.render_ok()

    assert tree(ready.made.m.store / "projects" / "dos") == other
    assert not (ready.made.scratch / "studio" / "dos" / video_id / "render").exists()


def test_a_missing_tool_moves_nothing(ready: World) -> None:
    ready.renderer.missing = True
    before = tree(ready.made.m.store)

    ready.failed(7, "TOOL_MISSING")

    assert tree(ready.made.m.store) == before


@pytest.mark.parametrize(
    "stopped", [CommandError(RENDER_FAILED, "Se ha parado.", "Repite."), KeyboardInterrupt()]
)
def test_a_stopped_renderer_leaves_no_version_and_can_be_repeated(
    ready: World, stopped: BaseException
) -> None:
    ready.renderer.fails = stopped

    found, document = ready.made.m.run(*ready.order_render())

    assert found != 0, document
    ready.nothing_registered()
    assert ready.status == "render"
    assert not ready.scratch.exists()
    ready.renderer.fails = None
    assert ready.render_ok()["render"]["version"] == 1


@pytest.mark.parametrize("stopped_at", ["copying", "recording", "registering"])
def test_a_render_stopped_while_being_kept_is_repeated_over_what_it_left(
    ready: World, monkeypatch: pytest.MonkeyPatch, stopped_at: str
) -> None:
    def stop(*args: object, **kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "no space left")

    with monkeypatch.context() as patched:
        if stopped_at == "copying":
            patched.setattr(render_store, "_copy", stop)
        elif stopped_at == "recording":
            patched.setattr(render_store.FileRenders, "write", stop)
        else:
            replace = manifest_files.ManifestFolder.replace

            def only_new_renders(self: Any, name: str, document: Any, mark: str) -> Any:
                if document.get("renders"):
                    stop()
                return replace(self, name, document, mark)

            patched.setattr(manifest_files.ManifestFolder, "replace", only_new_renders)
        found, document = ready.made.m.run(*ready.order_render())

    assert found != 0, document
    assert ready.manifest["renders"] == []
    assert ready.render_ok()["render"]["version"] == 1
    record = json.loads((ready.folder / "renders" / "v001.json").read_bytes())
    assert record["sha256"] == sha(ready.folder / "renders" / "v001.mp4")


def test_a_registered_version_is_never_replaced(ready: World) -> None:
    ready.render_ok()
    ready.made.m.ok(*video.move(ready.video_id, "production"))
    # A registered render under the name the next version would take.
    renders = ready.manifest["renders"]
    renders[0]["path"] = "renders/v002.mp4"
    video.edit(ready.folder / "video.json", renders=renders)
    (ready.folder / "renders" / "v002.mp4").write_bytes(b"seen")

    ready.failed(5, "ALREADY_EXISTS")

    assert (ready.folder / "renders" / "v002.mp4").read_bytes() == b"seen"


def test_a_scene_changed_while_rendering_discards_the_result(ready: World) -> None:
    def edit_the_scenes() -> None:
        (ready.folder / "scenes.js").write_bytes(compose.SCENES + b"// changed\n")

    ready.renderer.during = edit_the_scenes

    ready.failed(5, "REVISION_CONFLICT")

    ready.nothing_registered()
    assert not (ready.folder / "qa" / "quality.json").exists()
    assert not ready.scratch.exists()


def test_a_video_archived_while_rendering_takes_no_version(ready: World) -> None:
    ready.renderer.during = lambda: video.edit(ready.folder / "video.json", status="review")

    ready.failed(5, "INVALID_TRANSITION")

    ready.nothing_registered()


def test_one_render_of_a_video_at_a_time(ready: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wiring, "RENDER_TURN_S", 0.1)

    # The turn that a render of this video, in another process, would hold.
    with store_lock("uno", f"render-{ready.video_id}", timeout=1):
        ready.failed(5, "WRITE_LOCKED")

    assert ready.renderer.calls == []
    assert ready.status == "production"
    with store_lock("uno", "render-vid_00000000000000000000000000", timeout=1):
        assert ready.render_ok()["render"]["version"] == 1


def test_a_work_folder_that_cannot_be_written_is_said_clearly(
    ready: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "no space left")

    monkeypatch.setattr(render_files, "write_bytes", full)

    ready.failed(3, "WORK_DIR_NOT_USABLE")

    ready.nothing_registered()


def test_review_is_reached_only_with_the_control_of_the_current_render(ready: World) -> None:
    ready.made.m.ok(*video.move(ready.video_id, "render"))

    def refused(evidence: str) -> None:
        found, document = ready.move("review")
        assert (found, document["error"]["code"]) == (3, "EVIDENCE_MISSING"), document
        assert document["error"]["details"]["evidence"] == evidence

    # With no control at all.
    refused("quality_passed")
    ready.render_ok()
    record = ready.folder / "renders" / "v001.json"
    written = record.read_bytes()
    video.edit(ready.folder / "video.json", status="render")
    # The control of another version.
    ready.render_ok()
    video.edit(ready.folder / "video.json", status="render")
    second = ready.folder / "renders" / "v002.json"
    kept = second.read_bytes()
    second.write_bytes(written)
    refused("quality_passed")
    second.unlink()
    refused("quality_passed")
    second.write_bytes(kept)
    # A file that is no longer the one that passed.
    mp4 = ready.folder / "renders" / "v002.mp4"
    content = mp4.read_bytes()
    mp4.write_bytes(content + b"x")
    refused("quality_passed")
    mp4.write_bytes(content)
    # A composition that is no longer the one rendered.
    (ready.folder / "scenes.js").write_bytes(compose.SCENES + b"// later\n")
    refused("quality_passed")
    (ready.folder / "scenes.js").write_bytes(compose.SCENES)
    found, document = ready.move("review")
    assert (found, document["data"]["video"]["status"]) == (0, "review"), document


def test_a_rejected_render_does_not_pass_again(ready: World) -> None:
    ready.render_ok()
    ready.made.m.ok(
        "video", "reject", ready.video_id, "--project", "uno", "--reason", "no me gusta"
    )
    ready.made.m.ok(*video.move(ready.video_id, "production"))
    ready.made.m.ok(*video.move(ready.video_id, "render"))

    found, document = ready.move("review")

    assert (found, document["error"]["code"]) == (3, "EVIDENCE_MISSING"), document


def test_back_to_production_only_after_a_control_that_failed(ready: World) -> None:
    ready.made.m.ok(*video.move(ready.video_id, "render"))

    found, document = ready.move("production")

    assert (found, document["error"]["details"]["evidence"]) == (3, "quality_failed"), document


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(20.0, ["CONTAINER_DURATION", "AUDIO_DURATION"]), (0.6, ["AUDIO_DURATION"])],
)
def test_the_length_of_the_sound_is_checked(
    ready: World, seconds: float, expected: list[str]
) -> None:
    ready.renderer.made = {"audio_seconds": seconds}

    error = ready.failed(3, "QUALITY_FAILED")

    assert [f["code"] for f in error["details"]["failures"]] == expected
    measures = error["details"]["measures"]
    assert measures["audio_duration_s"] == pytest.approx(seconds, abs=0.05)
    assert measures["container_duration_s"] >= measures["video_duration_s"] - 0.05
    assert ready.status == "production"
    ready.nothing_registered()


def test_a_render_with_no_picture_goes_back_to_production(ready: World) -> None:
    ready.renderer.made = {"picture": False}

    error = ready.failed(3, "QUALITY_FAILED")

    assert "VIDEO_STREAM" in [f["code"] for f in error["details"]["failures"]]
    assert ready.status == "production"
    ready.nothing_registered()


@pytest.mark.parametrize("step", ["_unchanged", "_control"])
def test_a_file_swapped_after_it_was_measured_is_not_registered(
    ready: World, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    original = getattr(Renderer, step)

    def then_swap(self: Renderer, *args: Any) -> None:
        original(self, *args)
        make(ready.scratch / "final.mp4", size="320x240")

    with monkeypatch.context() as patched:
        patched.setattr(Renderer, step, then_swap)
        ready.failed(5, "RENDER_CHANGED")

    ready.nothing_registered()
    assert ready.render_ok()["render"]["version"] == 1


def test_without_a_network_namespace_the_result_says_so(ready: World) -> None:
    ready.renderer.network = "proxy"

    found, document = ready.made.m.run(*ready.order_render())

    assert found == 0, document
    (warning,) = [w for w in document["warnings"] if w["code"] == "ISOLATION_PROXY_ONLY"]
    assert "proxy" in warning["message"] and "UDP" in warning["message"]
    record = json.loads((ready.folder / "renders" / "v001.json").read_bytes())
    assert record["settings"]["network"] == "proxy"
    assert record["settings"]["network_warning"] == "ISOLATION_PROXY_ONLY"


def test_with_a_network_namespace_there_is_no_warning(ready: World) -> None:
    found, document = ready.made.m.run(*ready.order_render())

    assert found == 0, document
    assert "ISOLATION_PROXY_ONLY" not in [w["code"] for w in document["warnings"]]


def test_what_a_killed_render_left_in_the_store_is_cleaned(ready: World, tmp_path: Path) -> None:
    renders = ready.folder / "renders"
    renders.mkdir(exist_ok=True)
    stale = [renders / ".v001.mp4.ab12_cd3", renders / ".v007.json.zzzzzzzz"]
    kept = [renders / ".v001.mp4.short", renders / "notes.txt", renders / ".other.abcdefgh"]
    for file in (*stale, *kept):
        file.write_bytes(b"half")
    outside = tmp_path / "outside"
    outside.write_bytes(b"mine")
    link = renders / ".v002.mp4.abcdefgh"
    link.symlink_to(outside)

    ready.render_ok()

    assert not any(file.exists() for file in stale)
    assert all(file.exists() for file in kept)
    assert link.is_symlink() and outside.read_bytes() == b"mine"


def test_a_linked_renders_folder_is_not_cleaned(ready: World, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".v001.mp4.abcdefgh").write_bytes(b"mine")
    (ready.folder / "renders").symlink_to(elsewhere)

    ready.made.m.run(*ready.order_render())

    assert (elsewhere / ".v001.mp4.abcdefgh").read_bytes() == b"mine"


@pytest.mark.parametrize("name", ["renders/v001.mp4", "renders/v001.json"])
def test_a_link_where_the_next_version_goes_is_refused(
    ready: World, tmp_path: Path, name: str
) -> None:
    outside = tmp_path / "outside"
    outside.write_bytes(b"mine")
    link = ready.folder / name
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside)

    ready.failed(3, "PATH_OUTSIDE_PROJECT")

    assert link.is_symlink() and outside.read_bytes() == b"mine"
    assert ready.manifest["renders"] == []


@pytest.mark.parametrize("field_name", ["video_id", "project_id"])
def test_a_failed_control_of_another_video_does_not_send_back(
    ready: World, field_name: str
) -> None:
    ready.renderer.made = {"size": "720x1280"}
    ready.failed(3, "QUALITY_FAILED")
    ready.made.m.ok(*video.move(ready.video_id, "render"))
    quality = ready.folder / "qa" / "quality.json"
    other = "dos" if field_name == "project_id" else "vid_00000000000000000000000000"
    video.edit(quality, **{field_name: other})

    found, document = ready.move("production")

    assert (found, document["error"]["details"]["evidence"]) == (3, "quality_failed"), document


def test_a_final_render_with_no_profile_does_not_pass(ready: World) -> None:
    ready.render_ok()
    video.edit(ready.folder / "video.json", status="render")
    video.edit(ready.folder / "renders" / "v001.json", profile=None)

    found, document = ready.move("review")

    assert (found, document["error"]["details"]["evidence"]) == (3, "quality_passed"), document
