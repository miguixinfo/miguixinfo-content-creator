"""E04-REQ-08, 09 and INV-13: `mcc video frames` and the proof of `production` to `render`,
with the browser replaced. Chrome is in `tests/chrome/test_frames.py`."""

import hashlib
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.studio import wiring
from mcc.studio.application import frames as application
from mcc.studio.application.frames import Sample
from mcc.studio.domain.frames import Observation, Observed, PageError
from tests.integration import test_compose as compose
from tests.integration import test_project_state as state
from tests.integration import test_script as scripts
from tests.integration import test_video as video
from tests.support import studio
from tests.support.contracts import load

machine = state.machine
tree = state.tree
made = compose.made
PARAGRAPHS = compose.PARAGRAPHS
PHRASES = studio.times(PARAGRAPHS).phrases
SECONDS = [round((p.start_s + 2 * p.end_s) / 3, 3) for p in PHRASES]


@dataclass
class FakeSampler:
    """Draws nothing: the sheet says what was asked for."""

    calls: list[tuple[dict[str, bytes], tuple[float, ...]]] = field(default_factory=list)
    errors: tuple[PageError, ...] = ()

    def __call__(self, *args: object) -> "FakeSampler":
        return self

    def sample(
        self,
        files: Mapping[str, bytes],
        seconds: Sequence[float],
        width: int,
        height: int,
        family: str,
    ) -> Sample:
        self.calls.append((dict(files), tuple(seconds)))
        frames = tuple(Observed(s, (width, height), False, True) for s in seconds)
        mark = hashlib.sha256(files["index.html"]).hexdigest()
        sheet = f"sheet {mark} {list(seconds)}".encode()
        return Sample(Observation(True, True, self.errors, (), frames), sheet, (900, 577))


@pytest.fixture
def sampler(monkeypatch: pytest.MonkeyPatch) -> FakeSampler:
    fake = FakeSampler()
    monkeypatch.setattr(wiring, "NodeSampler", fake)
    return fake


@dataclass
class World:
    made: compose.Studio
    sampler: FakeSampler
    video_id: str
    folder: Path

    def order(self, *extra: str, project: str = "uno") -> tuple[str, ...]:
        return ("video", "frames", self.video_id, "--project", project, *extra)

    def sheet(self, *extra: str) -> dict[str, Any]:
        data: dict[str, Any] = self.made.m.ok(*self.order(*extra))["data"]
        return data

    def note(self, sheet: str = "qa/sheet-v001.jpg", by: str = "agent") -> dict[str, Any]:
        data: dict[str, Any] = self.sheet("--reviewed-by", by, "--sheet", sheet)
        return data

    def refused(self, exit_code: int, code: str, *args: str) -> dict[str, Any]:
        """It fails and leaves the store as it was."""
        error: dict[str, Any] = video.refused(self.made.m, exit_code, code, *args)["error"]
        return error

    def refused_note(
        self, exit_code: int, code: str, sheet: str = "qa/sheet-v001.jpg"
    ) -> dict[str, Any]:
        return self.refused(
            exit_code, code, *self.order("--reviewed-by", "agent", "--sheet", sheet)
        )

    def render(self, ok: bool = True) -> dict[str, Any]:
        order = video.move(self.video_id, "render")
        if ok:
            data: dict[str, Any] = self.made.m.ok(*order)["data"]
            assert data["video"]["status"] == "render"
            return data
        error = self.refused(3, "EVIDENCE_MISSING", *order)
        assert error["details"]["evidence"] == "reviewed_frames"
        return error

    @property
    def note_file(self) -> Path:
        return self.folder / "qa" / "frames-review.json"


@pytest.fixture
def world(made: compose.Studio, sampler: FakeSampler) -> World:
    video_id, folder = made.video()
    made.m.ok(*video.move(video_id, "production"))
    return World(made, sampler, video_id, folder)


def test_a_sheet_has_one_frame_per_phrase_and_is_kept_in_qa(world: World) -> None:
    before = tree(world.made.scratch)

    data = world.sheet()

    jpg = world.folder / "qa" / "sheet-v001.jpg"
    assert data["changed"] is True
    assert (data["sheet"], data["path"]) == ("qa/sheet-v001.jpg", str(jpg))
    assert data["seconds"] == SECONDS
    assert data["sheet_sha256"] == hashlib.sha256(jpg.read_bytes()).hexdigest()
    assert (data["width"], data["height"]) == (900, 577)
    composed = world.made.compose(world.video_id, "--dry-run")
    assert data["fingerprint"] == composed["fingerprint"]
    record = json.loads((world.folder / "qa" / "sheet-v001.json").read_bytes())
    jsonschema.validate(record, load("frames-sheet.schema.json"))
    assert record["fingerprint"] == data["fingerprint"]
    ((files, seconds),) = world.sampler.calls
    assert sorted(files) == ["assets/f.woff2", "assets/gsap.min.js", "assets/voz.wav", "index.html"]
    assert list(seconds) == SECONDS
    assert before == {}


def test_another_sheet_keeps_the_earlier_ones(world: World) -> None:
    world.sheet()
    first = (world.folder / "qa" / "sheet-v001.jpg").read_bytes()

    data = world.sheet()

    assert data["sheet"] == "qa/sheet-v002.jpg"
    assert (world.folder / "qa" / "sheet-v001.jpg").read_bytes() == first
    assert (world.folder / "qa" / "sheet-v002.jpg").read_bytes() == first


def test_the_seconds_can_be_chosen(world: World) -> None:
    data = world.sheet("--at", "1.5", "--at", "0.5")

    assert data["seconds"] == [0.5, 1.5]


@pytest.mark.parametrize("value", ["-1", "1000", "nan", "inf"])
def test_a_second_outside_the_video_is_a_wrong_use(world: World, value: str) -> None:
    world.refused(2, "USAGE_ERROR", *world.order("--at", value))


@pytest.mark.parametrize(
    "extra",
    [
        ("--reviewed-by", "agent"),
        ("--sheet", "qa/sheet-v001.jpg"),
        ("--reviewed-by", "standing", "--sheet", "qa/sheet-v001.jpg"),
        ("--reviewed-by", "agent", "--sheet", "qa/sheet-v001.jpg", "--at", "1"),
    ],
)
def test_the_options_of_the_note_go_together(world: World, extra: tuple[str, ...]) -> None:
    world.sheet()

    world.refused(2, "USAGE_ERROR", *world.order(*extra))


def test_dry_run_writes_nothing_and_draws_nothing(world: World) -> None:
    store = tree(world.made.m.store)

    data = world.sheet("--dry-run")

    assert data["changed"] is False
    assert data["plan"]["creates"] == ["qa/sheet-v001.jpg", "qa/sheet-v001.json"]
    assert (tree(world.made.m.store), tree(world.made.scratch)) == (store, {})
    assert world.sampler.calls == []

    world.sheet()
    store = tree(world.made.m.store)
    planned = world.sheet("--reviewed-by", "agent", "--sheet", "qa/sheet-v001.jpg", "--dry-run")
    assert planned["plan"]["creates"] == ["qa/frames-review.json"]
    assert tree(world.made.m.store) == store


def test_a_composition_that_fails_stops_with_every_failure_and_no_sheet(world: World) -> None:
    world.sampler.errors = (PageError("page", "boom", SECONDS[1]),)

    error = world.refused(3, "FRAMES_FAILED", *world.order())

    assert error["details"]["failures"] == [
        {"code": "PAGE_ERROR", "second": SECONDS[1], "message": "boom"}
    ]
    assert "boom" in error["message"] and not (world.folder / "qa").exists()


def test_a_project_only_sees_its_own_videos(world: World) -> None:
    video.project(world.made.m, "dos")
    world.sheet()

    for extra in ((), ("--reviewed-by", "agent", "--sheet", "qa/sheet-v001.jpg")):
        world.refused(4, "VIDEO_NOT_FOUND", *world.order(*extra, project="dos"))


def test_an_archived_project_takes_no_sheet(world: World) -> None:
    world.made.m.ok("project", "archive", "uno")

    world.refused(5, "INVALID_TRANSITION", *world.order())
    assert world.sampler.calls == []


def test_a_linked_qa_folder_is_not_written_through(world: World) -> None:
    (world.folder / "qa").symlink_to(world.made.m.folder("uno"))

    world.refused(3, "CONTENT_ROOT_NOT_WRITABLE", *world.order())


def test_without_a_note_the_video_does_not_go_to_render(world: World) -> None:
    world.render(ok=False)
    world.sheet()
    error = world.render(ok=False)
    assert "mcc video frames" in error["hint"]


def test_reviewed_the_video_goes_to_render(world: World) -> None:
    sheet = world.sheet()

    data = world.note(by="owner")

    note = json.loads(world.note_file.read_bytes())
    jsonschema.validate(note, load("frames-review.schema.json"))
    assert data["changed"] is True and data["review"] == note
    assert note | {"reviewed_at": None} == {
        "schema_version": 1,
        "project_id": "uno",
        "video_id": world.video_id,
        "reviewed_by": "owner",
        "reviewed_at": None,
        "fingerprint": sheet["fingerprint"],
        "sheets": [{"sheet": "qa/sheet-v001.jpg", "sheet_sha256": sheet["sheet_sha256"]}],
    }
    assert world.note(by="owner")["changed"] is False
    world.render()


def test_the_time_of_the_note_is_the_one_of_the_clock(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wiring, "_now", lambda: "2026-01-02T03:04:05+00:00")
    world.sheet()

    assert world.note()["review"]["reviewed_at"] == "2026-01-02T03:04:05+00:00"


def test_the_full_path_of_the_sheet_is_the_same_sheet(world: World) -> None:
    path = world.sheet()["path"]

    assert world.note(sheet=path)["review"]["sheets"][0]["sheet"] == "qa/sheet-v001.jpg"


def change_scene(world: World) -> None:
    (world.folder / "scenes.js").write_bytes(b"montar([[0, (u, t) => {}]]);\n")


def change_script(world: World) -> None:
    path = world.folder / "script.json"
    content = json.loads(path.read_bytes())
    scripts.write(path, content | {"fps": 25})


def change_audio(world: World) -> None:
    take = world.folder / "voice" / "take-01.wav"
    samples = (len(take.read_bytes()) - 44) // 2
    take.write_bytes(studio.wav(samples, b"\x01\x00"))


def change_timings(world: World) -> None:
    path = world.folder / "voice" / "timings.json"
    content = json.loads(path.read_bytes())
    content["phrases"][0]["end_s"] -= 0.01
    path.write_text(json.dumps(content), encoding="utf-8")


def change_piece(world: World) -> None:
    path = world.made.repository / "studio" / "pieces" / "noche.js"
    path.write_bytes(path.read_bytes() + b"\n")


def change_engine(world: World) -> None:
    path = world.made.repository / "studio" / "engine" / "v1" / "motor.js"
    path.write_bytes(path.read_bytes() + b"\n")


def change_typeface(world: World) -> None:
    path = world.made.m.folder("uno") / "library" / "assets" / "f.woff2"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"another typeface")


CHANGES = [
    change_scene,
    change_script,
    change_audio,
    change_timings,
    change_piece,
    change_engine,
    change_typeface,
]


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_after_the_sheet_refuses_the_note(world: World, change: Any) -> None:
    world.sheet()
    change(world)

    world.refused_note(5, "SHEET_STALE")

    assert not world.note_file.exists()


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_after_the_note_leaves_it_without_value(world: World, change: Any) -> None:
    world.sheet()
    world.note()
    change(world)

    world.render(ok=False)


def test_a_sheet_of_chosen_seconds_is_not_enough(world: World) -> None:
    world.sheet("--at", str(SECONDS[0]))

    world.refused_note(3, "SHEET_INCOMPLETE")


def test_a_sheet_with_every_phrase_and_more_is_enough(world: World) -> None:
    world.sheet(*[arg for s in [*SECONDS, 0.5] for arg in ("--at", str(s))])

    world.note()
    world.render()


def test_an_edited_sheet_is_refused_before_and_after_the_note(world: World) -> None:
    world.sheet()
    jpg = world.folder / "qa" / "sheet-v001.jpg"
    good = jpg.read_bytes()
    jpg.write_bytes(good + b"x")
    world.refused_note(5, "SHEET_CHANGED")

    jpg.write_bytes(good)
    world.note()
    jpg.write_bytes(good + b"x")
    world.render(ok=False)


@pytest.mark.parametrize(
    "name",
    [
        "qa/sheet-v002.jpg",
        "sheet-v001.jpg",
        "../qa/sheet-v001.jpg",
        "/etc/passwd",
        "qa/frames-review.json",
        "qa/sheet-v001.json",
    ],
)
def test_what_is_not_a_sheet_of_this_video_is_not_found(world: World, name: str) -> None:
    world.sheet()

    world.refused_note(4, "SHEET_NOT_FOUND", name)


def test_the_sheet_of_another_video_is_refused(world: World) -> None:
    other = world.made.m.ok("video", "create", "otro", "--project", "uno", "--date", "20261224")[
        "data"
    ]["video"]["id"]
    theirs = world.folder.parent / "20261224-otro"
    for name in ("script.json", "scenes.js"):
        shutil.copy(world.folder / name, theirs / name)
    shutil.copytree(world.folder / "voice", theirs / "voice")
    path = world.sheet()["path"]
    order = ("video", "frames", other, "--project", "uno", "--reviewed-by", "agent", "--sheet")

    world.refused(4, "SHEET_NOT_FOUND", *order, path)
    # Copied over, it still says whose it is, although the composition is the same.
    shutil.copytree(world.folder / "qa", theirs / "qa")
    world.refused(5, "SHEET_CHANGED", *order, "qa/sheet-v001.jpg")


def test_a_note_copied_from_another_project_does_not_count(world: World) -> None:
    world.sheet()
    world.note()
    content = json.loads(world.note_file.read_bytes())

    for change in ({"project_id": "dos"}, {"video_id": "vid_" + "0" * 26}):
        world.note_file.write_text(json.dumps(content | change), encoding="utf-8")
        world.render(ok=False)


@pytest.mark.parametrize(
    "damage",
    [
        lambda text: text[: len(text) // 2],
        lambda text: b"",
        lambda text: b"[]",
        lambda text: b"[" * 100_000,
        lambda text: text.replace(b'"agent"', b'"standing"'),
        lambda text: text.replace(b'"schema_version": 1', b'"schema_version": 2'),
        lambda text: text.replace(b'"sheet": "qa/', b'"sheet": "qa/../qa/'),
    ],
)
def test_a_damaged_note_does_not_count(world: World, damage: Any) -> None:
    world.sheet()
    world.note()
    good = world.note_file.read_bytes()
    assert damage(good) != good
    world.note_file.write_bytes(damage(good))

    world.render(ok=False)


@pytest.mark.parametrize("name", ["frames-review.json", "sheet-v001.jpg", "sheet-v001.json"])
def test_a_link_in_place_of_a_file_of_qa_does_not_count(
    world: World, tmp_path: Path, name: str
) -> None:
    world.sheet()
    world.note()
    file = world.folder / "qa" / name
    outside = tmp_path / name
    shutil.move(file, outside)
    file.symlink_to(outside)

    world.render(ok=False)


def test_a_linked_qa_folder_does_not_count(world: World, tmp_path: Path) -> None:
    world.sheet()
    world.note()
    shutil.move(world.folder / "qa", tmp_path / "qa")
    (world.folder / "qa").symlink_to(tmp_path / "qa")

    world.render(ok=False)


def test_a_note_is_not_written_through_a_link(world: World, tmp_path: Path) -> None:
    world.sheet()
    outside = tmp_path / "outside"
    outside.write_bytes(b"mine")
    world.note_file.symlink_to(outside)

    world.refused(
        3,
        "CONTENT_ROOT_NOT_WRITABLE",
        *world.order("--reviewed-by", "agent", "--sheet", "qa/sheet-v001.jpg"),
    )
    assert outside.read_bytes() == b"mine"


def test_a_missing_studio_package_does_not_let_the_video_through(world: World) -> None:
    world.sheet()
    world.note()
    (world.made.repository / "studio" / "node_modules" / "gsap" / "dist" / "gsap.min.js").unlink()

    error = world.refused(7, "TOOL_MISSING", *video.move(world.video_id, "render"))

    assert "gsap" in error["message"]


def test_the_sampler_is_not_asked_when_the_composition_cannot_be_made(world: World) -> None:
    (world.folder / "scenes.js").unlink()

    world.refused(3, "COMPOSITION_INVALID", *world.order())

    assert world.sampler.calls == []


def test_a_sheet_replaced_together_with_its_record_voids_the_note(world: World) -> None:
    world.sheet()
    world.note()
    world.sheet(*[arg for s in [*SECONDS, 0.5] for arg in ("--at", str(s))])
    for suffix in ("jpg", "json"):
        shutil.copy(
            world.folder / "qa" / f"sheet-v002.{suffix}",
            world.folder / "qa" / f"sheet-v001.{suffix}",
        )

    world.render(ok=False)


PAGES = [SECONDS[start : start + 2] for start in range(0, len(SECONDS), 2)]
NAMES = [f"qa/sheet-v{number:03d}.jpg" for number in range(1, len(PAGES) + 1)]


@pytest.fixture
def paged(world: World, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Sheets of two frames: the phrases take more than one."""
    monkeypatch.setattr(application, "MAX_FRAMES", 2)
    assert len(PAGES) > 1
    return NAMES


def all_of(sheets: Sequence[str]) -> list[str]:
    return ["--reviewed-by", "agent", *[arg for name in sheets for arg in ("--sheet", name)]]


def test_a_long_script_takes_several_sheets_of_contiguous_seconds(
    world: World, paged: list[str]
) -> None:
    planned = world.sheet("--dry-run")
    assert planned["plan"]["creates"] == [
        file for name in paged for file in (name, name.replace("jpg", "json"))
    ]

    data = world.sheet()

    assert [page["sheet"] for page in data["sheets"]] == paged
    assert [page["seconds"] for page in data["sheets"]] == PAGES
    assert data["seconds"] == SECONDS and data["sheet"] == paged[0]


def test_the_note_of_several_sheets_covers_them_all(world: World, paged: list[str]) -> None:
    pages = world.sheet()["sheets"]
    world.refused(3, "SHEET_INCOMPLETE", *world.order(*all_of(paged[:-1])))

    data = world.sheet(*all_of([paged[-1], *paged]))

    assert data["review"]["sheets"] == [
        {"sheet": page["sheet"], "sheet_sha256": page["sheet_sha256"]} for page in pages
    ]
    jsonschema.validate(data["review"], load("frames-review.schema.json"))
    world.render()


@pytest.mark.parametrize("page", range(len(NAMES)))
def test_every_page_is_bound_to_the_note(world: World, paged: list[str], page: int) -> None:
    world.sheet()
    world.sheet(*all_of(paged))
    jpg = world.folder / paged[page]
    jpg.write_bytes(jpg.read_bytes() + b"x")

    world.render(ok=False)


def test_pages_of_two_compositions_do_not_make_a_note(world: World, paged: list[str]) -> None:
    world.sheet()
    change_scene(world)
    world.sheet()

    newer = f"qa/sheet-v{2 * len(paged):03d}.jpg"
    world.refused(5, "SHEET_STALE", *world.order(*all_of([paged[0], newer])))


def test_one_page_with_a_failure_leaves_no_sheet(world: World, paged: list[str]) -> None:
    world.sampler.errors = (PageError("page", "boom", None),)

    error = world.refused(3, "FRAMES_FAILED", *world.order())

    # What happens while loading is said once, not once for each page.
    assert len(error["details"]["failures"]) == 1
    assert not (world.folder / "qa").exists()


def test_more_phrases_than_one_sheet_holds_still_reach_render(world: World) -> None:
    at = [arg for n in range(201) for arg in ("--at", str(n / 1000))]
    seconds = [*at, *[arg for s in SECONDS for arg in ("--at", str(s))]]

    names = [page["sheet"] for page in world.sheet(*seconds)["sheets"]]

    assert len(names) == 2
    world.sheet(*all_of(names))
    world.render()


def edit_note(world: World, **changes: Any) -> None:
    content = json.loads(world.note_file.read_bytes())
    world.note_file.write_text(json.dumps(content | changes), encoding="utf-8")


def test_a_note_of_another_fingerprint_does_not_count(world: World) -> None:
    world.sheet()
    world.note()
    edit_note(world, fingerprint="0" * 64)

    world.render(ok=False)


def test_a_note_of_a_sheet_without_every_phrase_does_not_count(world: World) -> None:
    world.sheet()
    partial = world.sheet("--at", str(SECONDS[0]))
    world.note()
    edit_note(world, sheets=[{"sheet": partial["sheet"], "sheet_sha256": partial["sheet_sha256"]}])

    world.render(ok=False)


@pytest.mark.parametrize(
    "damage",
    [
        lambda text: text.replace(b"{", b'{"reviewed_by": "owner",', 1),
        lambda text: text.replace(b'"sheet":', b'"sheet": "qa/sheet-v001.jpg", "sheet":'),
        lambda text: text.replace(b"{", b'{"approved": true,', 1),
        lambda text: re.sub(rb'"reviewed_at": "[^"]*"', b'"reviewed_at": "banana 2999"', text),
    ]
    + [
        lambda text, value=value: re.sub(
            rb'"reviewed_at": "[^"]*"', b'"reviewed_at": "' + value + b'"', text
        )
        for value in (
            b"2999-01-01T00:00:00+00:00",
            b"2026-02-30T00:00:00+00:00",
            b"2026-01-01T00:00:00",
            b"2026-01-01T00:00:00+02:00",
        )
    ],
)
def test_a_note_edited_by_hand_is_read_strictly(world: World, damage: Any) -> None:
    world.sheet()
    world.note()
    good = world.note_file.read_bytes()
    assert damage(good) != good
    world.note_file.write_bytes(damage(good))

    world.render(ok=False)
    # It counts for nothing, so the review writes it again.
    assert world.note()["changed"] is True
    world.render()
