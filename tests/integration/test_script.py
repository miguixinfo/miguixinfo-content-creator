"""E04-REQ-02.8, 02.9, 02.10, INV-11 and INV-13: `mcc script validate` and the proof of a script."""

import json
import os
import signal
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.shared.api import CommandError
from mcc.voice import wiring as voice
from mcc.voice.adapters.outbound.script_file import ScriptFile
from mcc.voice.domain.speech import MAX_TEXT
from mcc.workspace.api import shared_folder, video_folder
from tests.integration import test_project_state as state
from tests.integration import test_video as video
from tests.support.contracts import load
from tests.support.elevenlabs import body

Machine = state.Machine
machine = state.machine
tree = state.tree
# In two pieces, so that the scanner does not take the fixture for a key.
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4

VOICE = {"provider": "elevenlabs", "voice_ref": "tony", "model": "eleven_multilingual_v2"}


def script(**changes: Any) -> dict[str, Any]:
    base = {
        "schema_version": 1,
        "title": "La Luna",
        "paragraphs": ["¿Qué pasaría?", "Nada, de nada."],
        "voice": dict(VOICE),
    }
    return base | changes


def voiced(**changes: Any) -> dict[str, Any]:
    return script(voice=VOICE | changes)


def new(m: Machine, content: object = None, project_id: str = "uno") -> tuple[str, Path]:
    """A video in `script`, with its `script.json` if there is content."""
    video.project(m, project_id)
    video_id = video.new_video(
        m, "mi-video", project_id, "--learning-id", "a", "--variable", "hook"
    )
    m.ok(*video.move(video_id, "script", project_id))
    path = video.manifest(m, "mi-video", project_id).parent / "script.json"
    if content is not None:
        write(path, content)
    return video_id, path


def write(path: Path, content: object) -> None:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def validate(video_id: str, project_id: str = "uno") -> tuple[str, ...]:
    return ("script", "validate", video_id, "--project", project_id)


def test_a_valid_script_is_accepted_and_nothing_is_written(machine: Machine) -> None:
    video_id, path = new(machine, script())
    before = tree(machine.store)

    first, second = (machine.ok(*validate(video_id))["data"] for _ in range(2))

    assert (
        first
        == second
        == {
            "video_id": video_id,
            "path": str(path),
            "paragraphs": 2,
            "characters": 27,
            "voice": "tony",
            "single_take": False,
        }
    )
    assert tree(machine.store) == before
    jsonschema.validate(script(), load("script.schema.json"))


def test_every_field_of_the_contract_is_accepted(machine: Machine) -> None:
    content = voiced(
        voice_ref="fernando",
        settings={"stability": 1.0, "style": 0, "use_speaker_boost": True},
        speed=1.1,
        seed=0,
        single_take=True,
    ) | {
        "phrase_split": "v1",
        "engine": "v1",
        "pieces": ["_noche", "loteria"],
        "sources": ["https://science.nasa.gov/venus"],
        "aspect": "16:9",
        "fps": 60,
    }
    video_id, _ = new(machine, content)

    machine.ok(*validate(video_id))

    jsonschema.validate(content, load("script.schema.json"))


def test_the_numbers_of_the_settings_arrive_as_written(machine: Machine) -> None:
    text = json.dumps(voiced(settings={"a": 0, "b": 0.0, "c": False, "d": 1}, speed=1))
    video_id, path = new(machine, text)

    read = ScriptFile().read(str(path.parent))

    assert read.settings is not None and read.speed is not None
    assert [(k, type(v)) for k, v in read.settings.items()] == [
        ("a", int),
        ("b", float),
        ("c", bool),
        ("d", int),
    ]
    assert type(read.speed) is int
    machine.ok(*validate(video_id))


WITHOUT_VOICE = {k: v for k, v in script().items() if k != "voice"}


@pytest.mark.parametrize(
    ("content", "pointer"),
    [
        (WITHOUT_VOICE, "/voice"),
        (voiced(voice_ref="carlos"), "/voice/voice_ref"),
        (voiced(voice_ref="Tony"), "/voice/voice_ref"),
        (voiced(provider="otro"), "/voice/provider"),
        (voiced(model="../x"), "/voice/model"),
        (voiced(extra=1), "/voice/extra"),
        (voiced(settings={}), "/voice/settings"),
        (voiced(settings={"style": "0"}), "/voice/settings/style"),
        (voiced(settings={"style": float("nan")}), "/voice/settings/style"),
        (voiced(settings={"style": 10**400}), "/voice/settings/style"),
        (voiced(settings={"Style": 1}), "/voice/settings/Style"),
        (voiced(settings={"speed": 1.1}), "/voice"),
        (voiced(speed=1.3), "/voice/speed"),
        (voiced(speed=True), "/voice/speed"),
        (voiced(seed=-1), "/voice/seed"),
        (voiced(seed=True), "/voice/seed"),
        (voiced(seed=1.0), "/voice/seed"),
        (voiced(single_take=1), "/voice/single_take"),
        (script(schema_version=2), "/schema_version"),
        (script(schema_version="1"), "/schema_version"),
        (script(schema_version=True), "/schema_version"),
        (script(schema_version=1.0), "/schema_version"),
        (script(title=""), "/title"),
        (script(title="x" * 201), "/title"),
        (script(paragraphs=[]), "/paragraphs"),
        (script(paragraphs=["Sí."] * 201), "/paragraphs"),
        (script(paragraphs=["Sí.", "sin punto"]), "/paragraphs/1"),
        (script(paragraphs=["Puntos…"]), "/paragraphs/0"),
        (script(paragraphs=["..."]), "/paragraphs/0"),
        (script(paragraphs=["— ."]), "/paragraphs/0"),
        (script(paragraphs=["Sí.", "¿—?"]), "/paragraphs/1"),
        (script(paragraphs=["Sí. "]), "/paragraphs/0"),
        (script(paragraphs=[" Sí."]), "/paragraphs/0"),
        (script(paragraphs=[""]), "/paragraphs/0"),
        (script(paragraphs=["Uno\ndos."]), "/paragraphs/0"),
        (script(paragraphs=["Uno\x00."]), "/paragraphs/0"),
        (script(paragraphs=["x" * 5000 + "."]), "/paragraphs/0"),
        (script(paragraphs=[f"La clave es {SECRET}."]), "/paragraphs/0"),
        (script(title=SECRET), "/title"),
        (script(pieces=["../fuera"]), "/pieces/0"),
        (script(pieces=["a/b"]), "/pieces/0"),
        (script(sources=["file:///etc/passwd"]), "/sources/0"),
        (script(engine="v2"), "/engine"),
        (script(phrase_split="v2"), "/phrase_split"),
        (script(aspect="1:1"), "/aspect"),
        (script(fps=0), "/fps"),
        (script(unknown=1), "/unknown"),
        (script(**{"a/b~c": 1}), "/a~1b~0c"),
        (script(**{SECRET: 1}), "/[oculto]"),
        (
            voiced(single_take=True) | {"paragraphs": ["x" * 4000 + "."] * 3},
            "",
        ),
        ([], ""),
        ('{"schema_version": 1, "schema_version": 1}', ""),
        ('{"title": "a",', ""),
        ("[" * 100_000, ""),
        ('{"fps": ' + "9" * 5000 + "}", ""),
        ("x" * (256 * 1024 + 1), ""),
    ],
)
def test_a_script_that_is_not_one_says_which_field(
    machine: Machine, content: object, pointer: str
) -> None:
    video_id, path = new(machine, content)

    document = video.refused(machine, 3, "SCRIPT_INVALID", *validate(video_id))

    error = document["error"]
    assert error["details"]["field"] == pointer, error
    assert error["details"]["path"] == str(path)
    assert error["details"]["errors"][0]["pointer"] == pointer
    assert SECRET not in json.dumps(document)


def test_long_paragraphs_fit_when_each_is_its_own_request(machine: Machine) -> None:
    paragraphs = ["x" * 4000 + "."] * 3
    assert sum(map(len, paragraphs)) > MAX_TEXT
    video_id, _ = new(machine, script(paragraphs=paragraphs))

    machine.ok(*validate(video_id))


@pytest.mark.parametrize("kind", ["missing", "link", "folder", "latin-1"])
def test_a_script_that_cannot_be_read_is_refused(machine: Machine, kind: str) -> None:
    video_id, path = new(machine)
    if kind == "link":
        write(path.parent / "other.json", script())
        path.symlink_to(path.parent / "other.json")
    elif kind == "folder":
        path.mkdir()
    elif kind == "latin-1":
        path.write_bytes(json.dumps(script(), ensure_ascii=False).encode("latin-1"))

    video.refused(machine, 3, "SCRIPT_INVALID", *validate(video_id))


def test_a_pipe_in_the_place_of_the_script_does_not_block(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "script.json")

    def late(*_: object) -> None:
        raise AssertionError("it is still waiting")

    previous = signal.signal(signal.SIGALRM, late)
    signal.alarm(5)
    try:
        with pytest.raises(CommandError) as refused:
            ScriptFile().read(str(tmp_path.resolve()))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)

    assert refused.value.code == "SCRIPT_INVALID"


def test_a_script_behind_a_link_to_a_folder_is_not_read(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    (root / "other").mkdir()
    write(root / "other" / "script.json", script())
    (root / "video").symlink_to(root / "other")

    with pytest.raises(CommandError) as refused:
        ScriptFile().read(str(root / "video"))

    assert refused.value.code == "SCRIPT_INVALID"
    assert "enlace" in refused.value.message


def test_a_video_of_another_project_is_not_found(machine: Machine) -> None:
    video_id, _ = new(machine, script())
    video.project(machine, "otro")

    video.refused(machine, 4, "VIDEO_NOT_FOUND", *validate(video_id, "otro"))
    with pytest.raises(CommandError):
        video_folder("otro", video_id)


@pytest.mark.parametrize("content", [None, "{", script(paragraphs=["sin punto"])])
def test_without_a_valid_script_there_is_no_production(machine: Machine, content: object) -> None:
    video_id, _ = new(machine, content)

    for extra in ((), ("--dry-run",)):
        document = video.refused(
            machine, 3, "EVIDENCE_MISSING", *video.move(video_id, "production"), *extra
        )
        assert document["error"]["details"]["evidence"] == "valid_script"
        assert "mcc script validate" in document["error"]["hint"]


def test_a_valid_script_lets_the_video_into_production(machine: Machine) -> None:
    video_id, _ = new(machine, script())
    before = tree(machine.store)

    plan = machine.ok(*video.move(video_id, "production"), "--dry-run")["data"]
    assert plan["changed"] is False and tree(machine.store) == before

    assert machine.ok(*video.move(video_id, "production"))["data"]["changed"] is True


def test_the_script_is_checked_as_it_is_at_that_moment(machine: Machine) -> None:
    video_id, path = new(machine, script())
    machine.ok(*validate(video_id))

    write(path, script(paragraphs=["sin punto"]))

    video.refused(machine, 3, "EVIDENCE_MISSING", *video.move(video_id, "production"))


def test_the_cache_of_the_store_is_the_same_for_every_project(machine: Machine) -> None:
    video.project(machine)
    video.project(machine, "otro")
    name = "tony-0123456789abcdef.json"
    projects = tree(machine.store / "projects")

    assert voice.voice_cache("uno", writes=False).read(name, "Sí.") is None
    assert not (machine.store / "shared").exists()
    paid = json.dumps(body("Sí.")).encode()
    assert voice.voice_cache("uno", writes=True).write(name, "Sí.", paid) is True

    assert (machine.store / "shared" / "voice-cache" / name).read_bytes() == paid
    assert voice.voice_cache("otro", writes=False).read(name, "Sí.") is not None
    assert voice.voice_cache("otro", writes=True).write(name, "Sí.", paid) is False
    assert tree(machine.store / "projects") == projects
    with pytest.raises(CommandError) as refused:
        voice.voice_cache("tres", writes=False)
    assert refused.value.code == "PROJECT_NOT_FOUND"
    with pytest.raises(ValueError):
        shared_folder("uno", "accounts", writes=False)
