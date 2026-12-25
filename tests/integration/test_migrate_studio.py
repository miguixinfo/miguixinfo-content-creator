"""E04-REQ-01, INV-2, INV-4, INV-11 and INV-13: `migrate studio`, over a synthetic studio."""

import builtins
import hashlib
import io
import json
import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from mcc.migration import wiring
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound import additions
from mcc.workspace.adapters.outbound.additions import FileAdditions
from mcc.workspace.adoption_api import adopt_file
from tests.integration import test_project_state as state
from tests.support import legacy as old
from tests.support import studio_legacy as new

Machine = state.Machine
machine = state.machine
tree = state.tree

PROJECT = "cuenta-inventada"
DAY = date(2026, 3, 10)


@pytest.fixture(autouse=True)
def today(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    days = [DAY]
    monkeypatch.setattr(wiring, "_today", lambda: days[-1])
    return days


@pytest.fixture
def source(tmp_path: Path, machine: Machine) -> Path:
    """The studio, with the project and the videos of the cards already imported."""
    cards = old.legacy(tmp_path / "antigua")
    new.legacy_cards(cards)
    machine.ok("migrate", "legacy", "--from", str(cards))
    return new.studio(tmp_path / "estudio")


def command(source: Path, *extra: str, project: str = PROJECT) -> tuple[str, ...]:
    return ("migrate", "studio", "--from", str(source), "--project", project, *extra)


def run(m: Machine, source: Path, *extra: str) -> dict[str, Any]:
    return m.ok(*command(source, *extra))


def lines(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["source"]: entry for entry in document["data"]["files"]}


def videos(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {Path(v["script"]).stem: v for v in document["data"]["videos"]}


def folder(m: Machine, document: dict[str, Any], script: str) -> Path:
    name: str = videos(document)[script]["folder"]
    return m.folder(PROJECT) / name


def fingerprints(root: Path) -> dict[str, tuple[int, int, str]]:
    return {
        path.relative_to(root).as_posix(): (
            path.lstat().st_mode,
            path.lstat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "",
        )
        for path in root.rglob("*")
    }


def everything(*folders: Path) -> str:
    return "\n".join(
        path.read_bytes().decode("utf-8", "replace")
        for root in folders
        for path in root.rglob("*")
        if path.is_file()
    )


def test_every_file_has_a_line_with_a_destination_or_a_reason(
    machine: Machine, source: Path
) -> None:
    report = run(machine, source)
    found = lines(report)

    assert set(found) == {
        p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()
    }
    assert {s: e["reason"] for s, e in found.items() if e["outcome"] == "excluded"} == (
        new.NOT_COPIED
    )
    assert all(e["destination"] for e in found.values() if e["outcome"] == "copied")
    assert report["data"]["changed"] is True
    assert report["data"]["summary"] == {
        "copied": len(found) - len(new.NOT_COPIED),
        "identical": 0,
        "excluded": len(new.NOT_COPIED),
        "conflict": 0,
    }


def test_scenes_typeface_and_every_voice_keep_their_bytes(machine: Machine, source: Path) -> None:
    report = run(machine, source)

    for path in new.SCENES:
        name = Path(path).name.split(".")[0]
        assert (folder(machine, report, name) / "scenes.js").read_bytes() == (
            source / path
        ).read_bytes()
    font = machine.folder(PROJECT) / "library/assets/f.woff2"
    assert font.read_bytes() == (source / "assets/f.woff2").read_bytes()
    stored = machine.store / "shared/voice-cache"
    assert {p.name: p.read_bytes() for p in stored.iterdir()} == {
        p.name: p.read_bytes() for p in (source / "cache-voz").iterdir()
    }
    assert set(new.cached()) == {p.name for p in stored.iterdir()}


def test_the_body_wins_over_the_joined_file_and_declares_its_piece(
    machine: Machine, source: Path
) -> None:
    report = run(machine, source)

    pieces = {
        name: json.loads((folder(machine, report, name) / "script.json").read_text())["pieces"]
        for name in new.SCRIPTS
    }
    assert pieces == {
        "10": ["loteria"],
        "11": [],
        "12": ["noche"],
        "2": [],
        "21": [],
        # It defines its own `noche`.
        "venus-largo": [],
    }
    assert (folder(machine, report, "10") / "scenes.js").read_text() == new.BODY


def test_a_joined_file_that_is_not_piece_and_body_is_named(machine: Machine, source: Path) -> None:
    (source / "videos/10.js").write_text("// changed by hand\n")

    report = run(machine, source)

    assert lines(report)["videos/10.js"]["reason"] == "differs_from_body"
    assert any("videos/10.js" in w["message"] for w in report["warnings"])


def test_a_script_changes_its_field_names_and_nothing_else(machine: Machine, source: Path) -> None:
    report = run(machine, source)

    text = (folder(machine, report, "10") / "script.json").read_text(encoding="utf-8")
    script = json.loads(text)
    assert script["paragraphs"] == new.SCRIPTS["10"]["parrafos"]
    assert script["voice"] == {
        "provider": "elevenlabs",
        "voice_ref": "tony",
        "model": "eleven_multilingual_v2",
        "settings": {"stability": 1.0, "similarity_boost": 0.5, "style": 0},
        "speed": 1.1,
        "seed": 1,
        "single_take": True,
    }
    # `1.0` and `0` are not written the same, and the key depends on it.
    assert '"stability": 1.0' in text and '"style": 0\n' in text
    long = json.loads((folder(machine, report, "venus-largo") / "script.json").read_text())
    assert long["paragraphs"] == ["Primera parte.", "Sigue la parte.", "Segunda parte."]
    assert long["aspect"] == "16:9"
    assert script["aspect"] == "9:16"


@pytest.mark.parametrize("name", ["10", "11", "12"])
def test_the_voice_of_an_imported_script_costs_nothing(
    machine: Machine, source: Path, name: str
) -> None:
    report = run(machine, source)
    video_id = videos(report)[name]["video_id"]
    if videos(report)[name]["status"] == "archived":
        # It takes no voice (the next test): its script is asked from a video made here,
        # which is what shows that the key of its voices is the one paid.
        script = (folder(machine, report, name) / "script.json").read_bytes()
        made_order = ("video", "create", "rehecho", "--project", PROJECT)
        video_id = machine.ok(*made_order)["data"]["video"]["id"]
        made = next(machine.folder(PROJECT).glob("videos/*-rehecho"))
        (made / "script.json").write_bytes(script)

    order = ("voice", "take", video_id, "--project", PROJECT, "--max-takes", "1")
    plan = machine.ok(*order)["data"]["plan"]

    assert plan["missing"] == 0
    assert plan["cached"] > 0
    assert plan["estimated_credits"] == 0


@pytest.mark.parametrize("name", ["12", "21"])
def test_by_default_an_imported_script_is_estimated_at_nothing(
    machine: Machine, source: Path, name: str
) -> None:
    video_id = videos(run(machine, source))[name]["video_id"]

    document = machine.ok("voice", "take", video_id, "--project", PROJECT)

    plan = document["data"]["plan"]
    assert (plan["max_takes"], plan["max_takes_reason"]) == (1, "imported_video")
    assert (plan["missing"], plan["estimated_credits"]) == (0, 0)


@pytest.mark.parametrize("execute", [(), ("--execute",)])
def test_an_archived_imported_video_takes_no_voice(
    machine: Machine, source: Path, execute: tuple[str, ...]
) -> None:
    found = videos(run(machine, source))["11"]
    assert found["status"] == "archived"
    before = fingerprints(machine.store)

    order = ("voice", "take", found["video_id"], "--project", PROJECT, *execute)
    exit_code, document = machine.run(*order)

    assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    assert document["error"]["details"] == {"from": "archived", "allowed": []}
    assert fingerprints(machine.store) == before


def test_a_script_that_would_not_validate_is_imported_and_named(
    machine: Machine, source: Path
) -> None:
    broken = new.SCRIPTS["12"] | {"parrafos": ["Hay 2 faros."]}
    old.write(source, "videos/12.json", broken)

    report = run(machine, source)

    assert lines(report)["videos/12.json"]["outcome"] == "copied"
    assert [p["pointer"] for p in lines(report)["videos/12.json"]["problems"]] == ["/paragraphs/0"]
    assert [p["pointer"] for p in lines(report)["videos/2.json"]["problems"]] == ["/voice"]
    written = json.loads((folder(machine, report, "12") / "script.json").read_text())
    assert written["paragraphs"] == ["Hay 2 faros."]
    needing = [w for w in report["warnings"] if w["code"] == "SCRIPT_NEEDS_ATTENTION"]
    assert len(needing) == 3  # 2, 12 and the long one, with no voice
    assert lines(report)["videos/venus-largo.json"]["dropped_fields"] == [
        {"field": "velocidad", "reason": "only_for_voice_c"},
        {"field": "capitulos[].titulo", "reason": "chapters_are_joined"},
    ]


def test_scripts_join_their_video_by_title_and_the_table(machine: Machine, source: Path) -> None:
    found = videos(run(machine, source))

    assert found["10"]["folder"] == "videos/20260306-el-gordo"
    assert found["11"]["folder"] == f"videos/{_folder(old.MISSING)}"
    assert found["12"]["folder"] == f"videos/{_folder(old.QUEUED)}"
    assert {found[n]["outcome"] for n in ("10", "11", "12")} == {"matched"}


def _folder(card: str) -> str:
    return f"{card[:10].replace('-', '')}-{card[11:]}"


def test_a_script_without_a_card_gets_a_video_in_idea(
    machine: Machine, source: Path, today: list[date]
) -> None:
    report = run(machine, source)
    found = videos(report)

    assert found["2"]["folder"] == "videos/20260310-que-pasaria-si-miraras-un-faro-2"
    assert found["21"]["folder"] == "videos/20260310-que-pasaria-si-miraras-un-faro-21"
    shown = machine.ok("video", "show", found["21"]["video_id"], "--project", PROJECT)["data"]
    assert shown["video"]["status"] == "idea"
    assert shown["video"]["renders"] == [] and shown["video"]["approval"] is None
    manifest = (folder(machine, report, "venus-largo") / "video.json").read_text()
    assert json.loads(manifest)["aspect"] == "16:9"
    assert json.loads(manifest)["legacy"]["source"] == "estudio/videos/venus-largo.json"
    # `legacy.source` finds them again another day.
    today.append(date(2026, 4, 1))
    again = run(machine, source)
    assert again["data"]["changed"] is False
    assert videos(again)["2"] == videos(again)["2"] | {
        "outcome": "existing",
        "folder": found["2"]["folder"],
    }


def test_two_scripts_that_claim_one_video_are_not_guessed(machine: Machine, source: Path) -> None:
    old.write(source, "videos/13.json", new.SCRIPTS["12"])

    found = lines(run(machine, source))

    assert found["videos/13.json"]["reason"] == "ambiguous_title"
    assert found["videos/12.json"]["reason"] == "ambiguous_title"
    assert found["videos/12.body.js"]["reason"] == "ambiguous_title"


def test_no_video_changes_its_manifest(machine: Machine, source: Path) -> None:
    manifests = sorted(machine.folder(PROJECT).glob("videos/*/video.json"))
    before = {path: path.read_bytes() for path in manifests}
    assert any(b'"approved"' in content for content in before.values())

    run(machine, source)

    assert {path: path.read_bytes() for path in before} == before


def test_the_source_is_read_only_and_never_opened_to_write(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in [source, *source.rglob("*")]:
        path.chmod(0o555 if path.is_dir() else 0o444)
    before = fingerprints(source)
    real = os.open
    written: list[str] = []

    def spy(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if str(path).startswith(str(source)) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            written.append(str(path))
        return real(path, flags, *args, **kwargs)

    opened = io.open

    def spy_io(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if str(file).startswith(str(source)) and set(mode) & set("wax+"):
            written.append(str(file))
        return opened(file, mode, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy)
    monkeypatch.setattr(io, "open", spy_io)
    monkeypatch.setattr(builtins, "open", spy_io)
    try:
        report = run(machine, source)
        assert report["data"]["failures"] == 0
        assert written == []
        assert fingerprints(source) == before
    finally:
        monkeypatch.undo()
        for path in [source, *source.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)


def test_importing_again_changes_nothing(machine: Machine, source: Path) -> None:
    run(machine, source)
    before = fingerprints(machine.store)

    again = run(machine, source)

    assert again["data"]["changed"] is False
    assert again["data"]["summary"]["copied"] == 0
    assert again["data"]["summary"]["conflict"] == 0
    assert fingerprints(machine.store) == before


def test_what_is_in_the_store_with_another_content_stays_and_is_named(
    machine: Machine, source: Path
) -> None:
    first = run(machine, source)
    scenes = folder(machine, first, "11") / "scenes.js"
    scenes.write_text("// made better with mcc\n")
    old.write(source, "videos/12.json", new.SCRIPTS["12"] | {"parrafos": ["Otra cosa."]})
    cache = sorted((source / "cache-voz").iterdir())[0]
    cache.write_bytes(cache.read_bytes() + b"\n")
    stored = machine.store / "shared/voice-cache" / cache.name
    paid = stored.read_bytes()

    again = run(machine, source)

    assert scenes.read_text() == "// made better with mcc\n"
    assert stored.read_bytes() == paid
    script = json.loads((folder(machine, first, "12") / "script.json").read_text())
    assert script["paragraphs"] == ["Hay dos faros."]
    found = lines(again)
    conflicts = {s for s, e in found.items() if e["outcome"] == "conflict"}
    assert conflicts == {"videos/11.js", "videos/12.json", f"cache-voz/{cache.name}"}
    assert sum(w["code"] == "IMPORT_CONFLICT" for w in again["warnings"]) == 3
    assert again["data"]["changed"] is False


def test_a_dry_run_says_the_same_and_writes_nothing(machine: Machine, source: Path) -> None:
    before = fingerprints(machine.store)
    state_before = tree(machine.state)

    dry = run(machine, source, "--dry-run")

    assert fingerprints(machine.store) == before
    assert tree(machine.state) == state_before
    assert dry["data"]["changed"] is False
    real = run(machine, source)
    assert dry["data"]["files"] == real["data"]["files"]
    assert dry["data"]["summary"] == real["data"]["summary"]
    assert [v | {"video_id": None} for v in dry["data"]["videos"]] == [
        v | {"video_id": None} for v in real["data"]["videos"]
    ]
    assert len(dry["data"]["plan"]["creates"]) == dry["data"]["summary"]["copied"] + 3


def test_what_is_unknown_or_broken_is_named_and_the_rest_comes_in(
    machine: Machine, source: Path, tmp_path: Path
) -> None:
    outside = old.write(tmp_path, "fuera/secreto.json", {"titulo": "De fuera"})
    old.write(source, "notas.txt", "apuntes")
    old.write(source, "videos/30.json", "{roto")
    old.write(source, "videos/31.js", new.PLAIN)
    old.write(source, "otra/cosa.txt", "no se recorre")
    old.write(source, "cache-voz/tony-0000000000000000.json", {"audio_base64": ""})
    (source / "videos/32.json").symlink_to(outside)

    report = run(machine, source)

    found = lines(report)
    assert {
        path: found[path]["reason"]
        for path in (
            "notas.txt",
            "videos/30.json",
            "videos/31.js",
            "otra/",
            "cache-voz/tony-0000000000000000.json",
            "videos/32.json",
        )
    } == {
        "notas.txt": "unknown_file",
        "videos/30.json": "invalid_json",
        "videos/31.js": "no_script",
        "otra/": "unknown_folder",
        "cache-voz/tony-0000000000000000.json": "invalid_voice",
        "videos/32.json": "outside_source",
    }
    assert found["videos/10.json"]["outcome"] == "copied"
    assert "De fuera" not in everything(machine.store)


def test_what_looks_like_a_credential_is_left_out_and_never_said(
    machine: Machine, source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "sk-" + "Zq7Lm2Xv9Tb4" * 4
    old.write(source, "videos/11.js", f"const clave='{secret}';\n")
    old.write(source, "videos/12.json", new.SCRIPTS["12"] | {"titulo": f"Faro {secret}"})

    report = run(machine, source)

    assert lines(report)["videos/11.js"]["reason"] == "secret_like_value"
    assert lines(report)["videos/12.json"]["reason"] == "secret_like_value"
    assert secret not in json.dumps(report)
    assert secret not in everything(machine.store, machine.state)


def test_another_project_is_not_touched(machine: Machine, source: Path) -> None:
    other = machine.create("otro")
    before = fingerprints(other)

    report = run(machine, source)

    assert fingerprints(other) == before
    assert all(
        e["destination"].startswith((f"projects/{PROJECT}/", "shared/voice-cache/"))
        for e in lines(report).values()
        if e["destination"]
    )


def test_a_project_that_does_not_exist_writes_nothing(machine: Machine, source: Path) -> None:
    before = fingerprints(machine.store)

    exit_code, document = machine.run(*command(source, project="nadie"))

    assert (exit_code, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")
    assert fingerprints(machine.store) == before


@pytest.mark.parametrize("where", ["store", "repository", "parent"])
def test_a_source_that_crosses_the_store_or_the_repository_is_refused(
    machine: Machine, source: Path, where: str
) -> None:
    at = {
        "store": machine.store / "estudio",
        "repository": new.ROOT / "studio",
        "parent": machine.store.parent,
    }[where]
    if where == "store":
        shutil.copytree(source, at)

    exit_code, document = machine.run(*command(at))

    assert (exit_code, document["error"]["code"]) == (3, "SOURCE_OVERLAPS_STORE")


def test_a_folder_that_is_not_a_studio_is_refused(machine: Machine, source: Path) -> None:
    empty = source.parent / "vacia"
    empty.mkdir()

    exit_code, document = machine.run(*command(empty))

    assert (exit_code, document["error"]["code"]) == (3, "LEGACY_SOURCE_INVALID")


# The writer under it.


def test_without_hard_links_nothing_is_written_over_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object) -> None:
        raise OSError("no hard links")

    monkeypatch.setattr(os, "link", refuse)
    files, root = FileAdditions(), str(tmp_path)

    assert files.add(root, "a/b.json", b"one").outcome == "copied"
    assert files.add(root, "a/b.json", b"one").outcome == "identical"
    assert files.add(root, "a/b.json", b"two").outcome == "conflict"
    assert (tmp_path / "a/b.json").read_bytes() == b"one"
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["b.json"]


@pytest.mark.parametrize("linked", [True, False])
def test_a_file_that_appears_meanwhile_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, linked: bool
) -> None:
    target = tmp_path / "b.json"
    real = additions._create

    def late(path: Path, content: bytes) -> bool:
        target.write_bytes(b"theirs")
        return real(path, content)

    monkeypatch.setattr(additions, "_create", late)
    if not linked:
        monkeypatch.setattr(os, "link", lambda *args: (_ for _ in ()).throw(OSError()))

    assert FileAdditions().add(str(tmp_path), "b.json", b"mine").outcome == "conflict"
    assert target.read_bytes() == b"theirs"


def test_nothing_is_added_through_a_link(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "root").mkdir()
    (tmp_path / "root/videos").symlink_to(tmp_path / "elsewhere")

    with pytest.raises(CommandError) as refused:
        FileAdditions().add(str(tmp_path / "root"), "videos/b.json", b"one")

    assert refused.value.code == "PATH_OUTSIDE_PROJECT"
    assert list((tmp_path / "elsewhere").iterdir()) == []


@pytest.mark.parametrize(
    "path",
    ["project.yaml", "videos/20260101-a/video.json", "../x", "voice-cache/../x.json"],
)
def test_the_adoption_adds_only_the_inputs(machine: Machine, path: str) -> None:
    with pytest.raises(ValueError, match="adopted"):
        adopt_file("uno", path, b"x", dry_run=False)
