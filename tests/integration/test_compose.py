"""E04-REQ-06, 07, INV-11 and INV-13: `mcc video compose`. Chrome is story 4.6, step 3."""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import keyring
import pytest

from mcc.cli import wiring as cli
from mcc.studio.adapters.outbound import scratch as scratch_files
from mcc.voice import wiring as voice
from tests.integration import test_project_state as state
from tests.integration import test_script as scripts
from tests.integration import test_video as video
from tests.integration import test_voice_take as takes
from tests.support import studio
from tests.support.audio import tone
from tests.support.contracts import load
from tests.support.elevenlabs import Fake, refuse_the_network
from tests.support.review import FakeReviewer

Machine = state.Machine
machine = state.machine
tree = state.tree

PARAGRAPHS = ["¿Qué pasaría si la Luna se fuera?", "Nada, de nada."]
SCENES = b"montar([[0, (u, t) => { cielo(); }]]);\n"


@dataclass
class Studio:
    m: Machine
    repository: Path
    scratch: Path

    def video(
        self,
        project_id: str = "uno",
        paragraphs: list[str] | None = None,
        scenes: bytes = SCENES,
        **changes: Any,
    ) -> tuple[str, Path]:
        """A video of that project with script, scenes and voice."""
        said = paragraphs or PARAGRAPHS
        content = scripts.script(paragraphs=said, pieces=["noche"]) | changes
        video_id, path = scripts.new(self.m, content, project_id)
        folder = path.parent
        (folder / "scenes.js").write_bytes(scenes)
        studio.voice(folder, said)
        return video_id, folder

    def compose(self, video_id: str, *extra: str, project: str = "uno") -> dict[str, Any]:
        order = ("video", "compose", video_id, "--project", project, *extra)
        data: dict[str, Any] = self.m.ok(*order)["data"]
        return data

    def refused(
        self, code: str, video_id: str, exit_code: int = 3, project: str = "uno"
    ) -> dict[str, Any]:
        """It fails and writes nothing anywhere."""
        store, scratch = tree(self.m.store), tree(self.scratch)
        order = ("video", "compose", video_id, "--project", project)
        found, document = self.m.run(*order)
        assert (found, document["error"]["code"]) == (exit_code, code), document
        assert (tree(self.m.store), tree(self.scratch)) == (store, scratch)
        error: dict[str, Any] = document["error"]
        return error


@pytest.fixture
def made(machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Studio:
    repository = studio.repository(tmp_path / "repo")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("MCC_SCRATCH_DIR", str(scratch))
    monkeypatch.setattr(cli, "project_root", lambda: repository)
    return Studio(machine, repository, scratch)


def composition(data: dict[str, Any]) -> dict[str, bytes]:
    folder = Path(data["path"])
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def marks(data: dict[str, Any]) -> dict[str, str]:
    return {item["path"]: item["sha256"] for item in data["inputs"]}


def test_it_writes_the_composition_in_the_work_folder_and_nothing_else(made: Studio) -> None:
    video_id, folder = made.video()
    store, repository = tree(made.m.store), tree(made.repository)

    data = made.compose(video_id)

    assert data["changed"] is True
    assert data["path"] == str(made.scratch / "studio" / "uno" / video_id / data["fingerprint"])
    files = composition(data)
    assert sorted(files) == [
        "assets/f.woff2",
        "assets/gsap.min.js",
        "assets/voz.wav",
        "index.html",
    ]
    assert files["assets/voz.wav"] == (folder / "voice" / "take-01.wav").read_bytes()
    assert files["assets/gsap.min.js"] == studio.GSAP
    assert files["assets/f.woff2"] == studio.FONT
    page = files["index.html"]
    pieces = (made.repository / "studio" / "pieces" / "noche.js").read_bytes()
    engine = (made.repository / "studio" / "engine" / "v1" / "motor.js").read_bytes()
    assert engine + b"\n" + pieces + SCENES + b"</script></body></html>" in page
    assert b'"\xc2\xbfQu\xc3\xa9 pasar\xc3\xada si la Luna se fuera?"' in page
    assert (tree(made.m.store), tree(made.repository)) == (store, repository)
    assert (data["width"], data["height"], data["fps"]) == (1080, 1920, 30)
    assert data["duration_s"] == studio.times(PARAGRAPHS).duration_s


def test_again_it_changes_nothing_and_a_damaged_folder_is_made_again(made: Studio) -> None:
    video_id, _ = made.video()
    first = made.compose(video_id)
    before = composition(first)

    assert made.compose(video_id) == first | {"changed": False}

    index = Path(first["path"]) / "index.html"
    for damage in (
        lambda: index.write_bytes(b"half"),
        lambda: (Path(first["path"]) / "extra").write_bytes(b"x"),
        lambda: (Path(first["path"]) / "assets" / "f.woff2").unlink(),
    ):
        damage()
        assert made.compose(video_id)["changed"] is True
        assert composition(first) == before
    assert [entry.name for entry in index.parent.parent.iterdir()] == [first["fingerprint"]]


def test_a_link_in_place_of_a_composition_is_not_written_through(made: Studio) -> None:
    video_id, _ = made.video()
    path = Path(made.compose(video_id, "--dry-run")["path"])
    path.parent.mkdir(parents=True)
    path.symlink_to(made.m.folder("uno"))

    made.refused("WORK_DIR_NOT_USABLE", video_id)


@pytest.mark.parametrize("where", ["studio", "studio/uno"])
def test_a_link_inside_the_work_folder_is_not_followed(made: Studio, where: str) -> None:
    video_id, _ = made.video()
    link = made.scratch / where
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(made.m.folder("uno"))

    made.refused("WORK_DIR_NOT_USABLE", video_id)


def test_a_failure_while_writing_leaves_nothing_half_done(
    made: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, _ = made.video()

    def full(new: Path, target: Path) -> None:
        raise OSError("no space")

    monkeypatch.setattr(scratch_files, "_swap", full)
    found, document = made.m.run("video", "compose", video_id, "--project", "uno")

    assert (found, document["error"]["code"]) == (3, "WORK_DIR_NOT_USABLE")
    assert list((made.scratch / "studio" / "uno" / video_id).iterdir()) == []


def test_the_same_composition_made_meanwhile_is_not_an_error(
    made: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, _ = made.video()
    swap = scratch_files._swap

    def beaten(new: Path, target: Path) -> None:
        shutil.copytree(new, target)
        raise OSError("not empty")

    monkeypatch.setattr(scratch_files, "_swap", beaten)

    data = made.compose(video_id)

    assert data["changed"] is False
    monkeypatch.setattr(scratch_files, "_swap", swap)
    assert [entry.name for entry in Path(data["path"]).parent.iterdir()] == [data["fingerprint"]]


def test_dry_run_writes_nothing_and_says_the_same_fingerprint(made: Studio) -> None:
    video_id, _ = made.video()

    planned = made.compose(video_id, "--dry-run")

    assert list(made.scratch.iterdir()) == []
    assert planned["changed"] is False
    assert planned["plan"]["creates"] == [
        f"{planned['path']}/{name}"
        for name in ("assets/f.woff2", "assets/gsap.min.js", "assets/voz.wav", "index.html")
    ]
    done = made.compose(video_id)
    assert (done["fingerprint"], "plan" in done) == (planned["fingerprint"], False)


@pytest.mark.parametrize(
    ("aspect", "size", "resolution"),
    [("9:16", (1080, 1920), "portrait"), ("16:9", (1920, 1080), "landscape")],
)
def test_the_two_formats_of_the_script(
    made: Studio, aspect: str, size: tuple[int, int], resolution: str
) -> None:
    video.project(made.m)
    video_id = video.new_video(made.m, "mi-video", "uno", "--aspect", aspect)
    folder = video.manifest(made.m).parent
    scripts.write(folder / "script.json", scripts.script(aspect=aspect, fps=25))
    (folder / "scenes.js").write_bytes(SCENES)
    studio.voice(folder, scripts.script()["paragraphs"])

    data = made.compose(video_id)

    assert (data["width"], data["height"], data["fps"], data["aspect"]) == (*size, 25, aspect)
    page = composition(data)["index.html"].decode()
    width, height = size
    assert f'data-resolution="{resolution}"' in page
    assert f'<canvas id="c" width="{width}" height="{height}">' in page
    assert f"window.ANCHO={width};window.ALTO={height};" in page


def test_a_format_that_is_not_the_one_of_the_video_is_refused(made: Studio) -> None:
    video_id, _ = made.video(aspect="16:9")

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["field"] == "/aspect"


@pytest.mark.parametrize(
    "changes",
    [
        {"engine": "v9"},
        {"engine": "V1"},
        {"engine": "../engine/v1"},
        {"pieces": ["playa"]},
        {"pieces": ["Noche"]},
        {"pieces": ["noche", "../pieces/noche"]},
        {"pieces": ["/etc/passwd"]},
        {"pieces": ["..", "noche"]},
        {"pieces": ["noche.js"]},
        {"pieces": ["noche", "noche"]},
    ],
)
def test_an_engine_or_a_piece_that_does_not_exist_lists_those_there_are(
    made: Studio, changes: dict[str, Any]
) -> None:
    video_id, _ = made.video(**changes)

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["engines"] == ["v1"]
    assert error["details"]["pieces"] == ["loteria", "noche"]
    assert "v1" in error["message"] and "loteria, noche" in error["message"]


def test_a_linked_piece_is_not_one_of_the_studio(made: Studio, tmp_path: Path) -> None:
    outside = tmp_path / "fuera.js"
    outside.write_text("fuera()", encoding="utf-8")
    (made.repository / "studio" / "pieces" / "fuera.js").symlink_to(outside)
    video_id, _ = made.video(pieces=["fuera"])

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["pieces"] == ["loteria", "noche"]


@pytest.mark.parametrize(
    "name", ["script.json", "scenes.js", "voice/timings.json", "voice/take-01.wav"]
)
def test_a_missing_file_of_the_video_is_named(made: Studio, name: str) -> None:
    video_id, folder = made.video()
    (folder / name).unlink()

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["path"] == str(folder / name)
    assert name in error["message"]


@pytest.mark.parametrize(
    ("name", "code", "exit_code"),
    [
        (studio.FONT_FILE, "COMPOSITION_INVALID", 3),
        ("node_modules/gsap/dist/gsap.min.js", "TOOL_MISSING", 7),
        ("templates/v1.html", "COMPOSITION_INVALID", 3),
        ("package-lock.json", "COMPOSITION_INVALID", 3),
    ],
)
def test_a_missing_file_of_the_studio_is_named(
    made: Studio, name: str, code: str, exit_code: int
) -> None:
    video_id, _ = made.video()
    (made.repository / "studio" / name).unlink()

    error = made.refused(code, video_id, exit_code)

    assert error["details"]["path"] == str(made.repository / "studio" / name)


def test_without_a_studio_it_says_where_it_looked(made: Studio) -> None:
    video_id, _ = made.video()
    shutil.rmtree(made.repository / "studio")

    made.refused("TOOL_MISSING", video_id, 7)


@pytest.mark.parametrize(
    "name", ["script.json", "scenes.js", "voice", "voice/timings.json", "voice/take-01.wav"]
)
def test_nothing_of_a_video_is_read_through_a_link(made: Studio, tmp_path: Path, name: str) -> None:
    video_id, folder = made.video()
    outside = tmp_path / "fuera"
    (folder / name).rename(outside)
    (folder / name).symlink_to(outside)

    # `script.json` through a link is refused by the reader of the composition.
    made.refused("COMPOSITION_INVALID", video_id)


def test_a_typeface_of_the_project_wins_and_only_there(made: Studio) -> None:
    video_id, _ = made.video()
    default = made.compose(video_id)
    own = made.m.folder("uno") / "library" / "assets" / "f.woff2"
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(b"own typeface")

    data = made.compose(video_id)

    assert composition(data)["assets/f.woff2"] == b"own typeface"
    assert data["fingerprint"] != default["fingerprint"]
    # With it, the one of the studio is not needed.
    (made.repository / "studio" / studio.FONT_FILE).unlink()
    assert made.compose(video_id)["fingerprint"] == data["fingerprint"]


@pytest.mark.parametrize("linked", ["library/assets/f.woff2", "library/assets", "library"])
def test_the_typeface_of_the_project_is_not_read_through_a_link(made: Studio, linked: str) -> None:
    video_id, _ = made.video()
    video.project(made.m, "dos")
    other = made.m.folder("dos") / "library" / "assets" / "f.woff2"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_bytes(b"of another project")
    link = made.m.folder("uno") / linked
    if link.exists():
        shutil.rmtree(link)
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(made.m.folder("dos") / linked)

    made.refused("COMPOSITION_INVALID", video_id)


def test_the_text_of_the_script_is_data(made: Studio) -> None:
    said = ["Di </script><script>alert('x')</script> \"ya\"."]
    video_id, _ = made.video(paragraphs=said)

    page = composition(made.compose(video_id))["index.html"]

    assert page.count(b"</script") == 2  # the two of the template
    literal = page.split(b"const T=")[1].split(b",FIN=")[0]
    assert [row[2] for row in json.loads(literal)] == [p.text for p in studio.times(said).phrases]


@pytest.mark.parametrize(
    "scenes",
    [b"", b"  \n", b"x='</SCRIPT>'", b"<!-- montar([])", b"\xff\xfe"],
)
def test_scenes_that_would_break_the_page_are_refused(made: Studio, scenes: bytes) -> None:
    video_id, folder = made.video(scenes=scenes)

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["path"] == str(folder / "scenes.js")


def test_scenes_are_never_run_here(made: Studio, tmp_path: Path) -> None:
    mark = tmp_path / "ran"
    scenes = f"require('fs').writeFileSync('{mark}','x')\n@@ENGINE@@ $(touch {mark})".encode()
    video_id, _ = made.video(scenes=scenes)

    page = composition(made.compose(video_id))["index.html"]

    assert not mark.exists()
    # Put in as it is: a mark of the template inside it is not filled in.
    assert scenes + b"</script>" in page


@pytest.mark.parametrize(
    "changed",
    [
        ["¿Qué pasaría si la Luna se fuese?", "Nada, de nada."],
        ["¿Qué pasaría si la Luna se fuera?", "Nada de nada."],
        ["¿Qué pasaría si la Luna se fuera?"],
        ["¿Qué pasaría si la Luna se fuera?", "Nada, de nada.", "Fin."],
    ],
)
def test_times_of_another_script_are_refused(made: Studio, changed: list[str]) -> None:
    video_id, folder = made.video()
    scripts.write(folder / "script.json", scripts.script(paragraphs=changed, pieces=["noche"]))

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["path"] == str(folder / "voice" / "timings.json")


def test_times_with_a_word_less_are_refused(made: Studio) -> None:
    video_id, folder = made.video()
    path = folder / "voice" / "timings.json"
    document = video.read(path)
    document["phrases"][0]["word_offsets_s"].pop()
    scripts.write(path, document)

    made.refused("COMPOSITION_INVALID", video_id)


@pytest.mark.parametrize("audio", [studio.wav(44_100), b"RIFF", studio.wav(200_000)[:-100]])
def test_audio_that_is_not_the_one_of_the_times_is_refused(made: Studio, audio: bytes) -> None:
    video_id, folder = made.video()
    (folder / "voice" / "take-01.wav").write_bytes(audio)

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["path"] == str(folder / "voice" / "take-01.wav")


@pytest.mark.parametrize(("verdict", "warned"), [("clean", []), ("review", ["TAKE_NOT_CLEAN"])])
def test_the_take_that_counts_is_the_reviewed_one(
    made: Studio, verdict: str, warned: list[str]
) -> None:
    video_id, folder = made.video()
    take = (folder / "voice" / "take-01.wav").read_bytes()
    second = take[:-2] + b"\x01\x00"
    (folder / "voice" / "take-02.wav").write_bytes(second)
    review = {
        "schema_version": 1,
        "take": 2,
        "seed": 1,
        "verdict": verdict,
        "findings": []
        if verdict == "clean"
        else [
            {
                "phrase": 0,
                "text": "x",
                "kind": "mismatch",
                "at_s": 0.0,
                "heard": ["y"],
                "word": None,
            },
        ],
        "reviewer": "fake",
        "model_sha256": "a" * 64,
    }
    scripts.write(folder / "voice" / "review.json", review)

    document = made.m.ok("video", "compose", video_id, "--project", "uno")

    assert composition(document["data"])["assets/voz.wav"] == second
    assert [warning["code"] for warning in document["warnings"]] == warned


@pytest.mark.parametrize(
    "name",
    [
        "script.json",
        "scenes.js",
        "audio",
        "piece",
        "engine",
        "template",
        "font",
        "gsap",
        "package.json",
        "package-lock.json",
    ],
)
def test_every_input_is_in_the_fingerprint(made: Studio, name: str) -> None:
    video_id, folder = made.video()
    before = made.compose(video_id, "--dry-run")
    root = made.repository / "studio"
    path, listed = {
        "script.json": (folder / "script.json", "script.json"),
        "scenes.js": (folder / "scenes.js", "scenes.js"),
        "audio": (folder / "voice" / "take-01.wav", "assets/voz.wav"),
        "piece": (root / "pieces" / "noche.js", "studio/pieces/noche.js"),
        "engine": (root / "engine" / "v1" / "motor.js", "studio/engine/v1/motor.js"),
        "template": (root / "templates" / "v1.html", "studio/templates/v1.html"),
        "font": (root / studio.FONT_FILE, "assets/f.woff2"),
        "gsap": (root / "node_modules/gsap/dist/gsap.min.js", "assets/gsap.min.js"),
        "package.json": (root / "package.json", "studio/package.json"),
        "package-lock.json": (root / "package-lock.json", "studio/package-lock.json"),
    }[name]
    content = path.read_bytes()
    if name == "audio":
        content = content[:-2] + b"\x01\x00"
    elif name == "script.json":
        content = content.replace(b'"La Luna"', b'"La Tierra"')
    else:
        content += b"\n"
    path.write_bytes(content)

    after = made.compose(video_id, "--dry-run")

    assert after["fingerprint"] != before["fingerprint"]
    assert marks(after)[listed] != marks(before)[listed]


def test_the_inputs_are_all_listed(made: Studio) -> None:
    video_id, _ = made.video()

    data = made.compose(video_id, "--dry-run")

    assert sorted(marks(data)) == [
        "assets/f.woff2",
        "assets/gsap.min.js",
        "assets/voz.wav",
        "index.html",
        "scenes.js",
        "script.json",
        "studio/engine/v1/motor.js",
        "studio/package-lock.json",
        "studio/package.json",
        "studio/pieces/noche.js",
        "studio/templates/v1.html",
        "voice/timings.json",
    ]


def test_the_fingerprint_does_not_depend_on_where_or_when(
    made: Studio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, _ = made.video()
    first = made.compose(video_id)
    other = studio.repository(tmp_path / "otro-sitio")
    copy = tmp_path / "otro-almacen"
    shutil.copytree(made.m.store, copy)
    scratch = tmp_path / "otro-trabajo"
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(copy))
    monkeypatch.setenv("MCC_SCRATCH_DIR", str(scratch))
    monkeypatch.setenv("LANG", "tr_TR.UTF-8")
    monkeypatch.setattr(cli, "project_root", lambda: other)
    for path in [*copy.rglob("*"), *other.rglob("*")]:
        if path.is_file():
            path.touch()

    again = made.compose(video_id)

    assert again["fingerprint"] == first["fingerprint"]
    assert again["inputs"] == first["inputs"]
    assert composition(again) == composition(first)


def test_a_second_project_brings_its_own_and_touches_no_other(made: Studio) -> None:
    first_id, _ = made.video()
    second_id, _ = made.video(
        "dos",
        paragraphs=["Otro nicho."],
        scenes=b"montar([[0, () => {}]]);\n",
        pieces=["loteria"],
    )
    own = made.m.folder("dos") / "library" / "assets" / "f.woff2"
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(b"typeface of dos")
    repository, store = tree(made.repository), tree(made.m.store)

    first = made.compose(first_id)
    second = made.compose(second_id, project="dos")

    assert tree(made.repository) == repository
    assert tree(made.m.store) == store
    assert composition(first)["assets/f.woff2"] == studio.FONT
    assert composition(second)["assets/f.woff2"] == b"typeface of dos"
    assert b"Otro nicho." not in composition(first)["index.html"]
    assert b"function bombo(" in composition(second)["index.html"]
    assert Path(second["path"]).is_relative_to(made.scratch / "studio" / "dos")


def test_a_video_of_another_project_is_not_found(made: Studio) -> None:
    video_id, _ = made.video()
    video.project(made.m, "dos")

    made.refused("VIDEO_NOT_FOUND", video_id, 4, project="dos")


@pytest.mark.parametrize("where", ["inside", "around"])
def test_a_work_folder_that_shares_a_tree_with_the_store_is_refused(
    made: Studio, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    video_id, _ = made.video()
    inside = made.m.store / "projects" / "uno"
    monkeypatch.setenv("MCC_SCRATCH_DIR", str(inside if where == "inside" else made.m.store.parent))

    made.refused("WORK_DIR_NOT_USABLE", video_id)


def test_a_work_folder_in_a_git_tree_is_refused(made: Studio) -> None:
    video_id, _ = made.video()
    (made.scratch / ".git").mkdir()

    made.refused("CONTENT_ROOT_IN_GIT", video_id)


def test_the_error_is_in_the_catalogue() -> None:
    assert load("error-codes.json")["errors"]["COMPOSITION_INVALID"] == {"exit_code": 3}


@pytest.mark.parametrize("single_take", [False, True])
def test_the_voice_that_voice_take_leaves_is_composed(
    made: Studio, monkeypatch: pytest.MonkeyPatch, single_take: bool
) -> None:
    """The times of a real `voice take` over a fake provider are those the composition
    expects of its script, one take per paragraph or one for all."""
    refuse_the_network(monkeypatch)
    monkeypatch.setattr(voice, "_reviewer", lambda: FakeReviewer(lambda take: takes.EVERYTHING))
    monkeypatch.setattr(keyring, "get_password", lambda service, name: None)
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")
    fake = Fake(lambda request: takes.voice_of(takes.spoken(request), tone(12.0)))
    monkeypatch.setattr(voice, "_transport", fake.transport)
    said = [f"...{takes.PARAGRAPHS[0]}", *takes.PARAGRAPHS[1:]]
    content = scripts.script(paragraphs=said, voice=scripts.VOICE | {"single_take": single_take})
    video_id, path = scripts.new(made.m, content)
    (path.parent / "scenes.js").write_bytes(SCENES)
    takes.budget(made.m)
    made.m.ok(*takes.take(video_id, "--execute"))

    data = made.compose(video_id)

    wav = (path.parent / "voice" / "take-01.wav").read_bytes()
    assert composition(data)["assets/voz.wav"] == wav


@pytest.mark.parametrize("what", ["folder", "too big"])
def test_something_else_in_place_of_the_scenes_is_refused(made: Studio, what: str) -> None:
    video_id, folder = made.video()
    scenes = folder / "scenes.js"
    if what == "folder":
        scenes.unlink()
        scenes.mkdir()
    else:
        scenes.write_bytes(b"//" + b"x" * 1024 * 1024)

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert error["details"]["path"] == str(scenes)


@pytest.mark.parametrize("content", ["{", "[]"])
def test_a_file_that_is_no_script_is_left_to_the_script_validation(
    made: Studio, content: str
) -> None:
    video_id, folder = made.video()
    scripts.write(folder / "script.json", content)

    made.refused("SCRIPT_INVALID", video_id)


def test_a_link_inside_a_composition_is_replaced_not_followed(made: Studio, tmp_path: Path) -> None:
    video_id, _ = made.video()
    first = made.compose(video_id)
    index = Path(first["path"]) / "index.html"
    outside = tmp_path / "fuera"
    outside.write_bytes(index.read_bytes())
    index.unlink()
    index.symlink_to(outside)

    assert made.compose(video_id)["changed"] is True

    assert not index.is_symlink()
    assert outside.read_bytes() == index.read_bytes()


def test_pieces_that_cannot_share_a_page_are_refused(made: Studio) -> None:
    video_id, _ = made.video(pieces=["noche", "loteria"])

    error = made.refused("COMPOSITION_INVALID", video_id)

    assert "«loteria» y «noche»" in error["message"]
