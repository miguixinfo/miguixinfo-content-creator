"""E07-REQ-01.1, 01.9 to 01.12, 02, 02.1, 02.3, 03, INV-4, INV-11 and INV-13: the plan of
`mcc media ingest`."""

import contextlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.editing.adapters.outbound.inventory_models import InventoryModel
from mcc.editing.application import plan as planning
from mcc.media.adapters.outbound import files as media_files
from tests.integration import test_project_state as state
from tests.support.contracts import load
from tests.support.footage import clip, fingerprint, only_reads, spy_on_opens, untouched
from tests.support.video_files import ffmpeg

Machine = state.Machine
machine = state.machine

PLACE = "+40.4168-003.7038/"


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Made once: each test copies what it needs."""
    folder = tmp_path_factory.mktemp("clips")
    return {
        "plain": clip(folder / "plain.mp4"),
        "long": clip(folder / "long.mp4", seconds=2),
        "small": clip(folder / "small.mp4", size="160x90"),
        "placed": clip(folder / "placed.mp4", location=PLACE),
    }


def put(clips: dict[str, Path], folder: Path, **names: str) -> Path:
    """`names` are `path="kind"`, with `__` for `/` and `_dot_` for `.`."""
    for name, kind in names.items():
        target = folder / name.replace("__", "/").replace("_dot_", ".")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(clips[kind], target)
    return folder


@pytest.fixture
def source(tmp_path: Path) -> Path:
    folder = tmp_path / "Fulanita Mengana" / "Viaje a Cádiz"
    folder.mkdir(parents=True)
    return folder


def project(m: Machine, project_id: str = "uno", kind: str = "footage") -> None:
    m.ok("project", "create", project_id, "--kind", kind)


def plan(m: Machine, source: Path, *extra: str) -> dict[str, Any]:
    with untouched(source):
        data: dict[str, Any] = m.ok(
            "media", "ingest", str(source), "--project", "uno", *extra
        )["data"]  # fmt: skip
    return data


def paths(data: dict[str, Any]) -> list[list[str]]:
    return [[f["path"] for f in c["files"]] for c in data["clips"]]


def reasons(data: dict[str, Any]) -> dict[str, str]:
    return {entry["path"]: entry["reason"] for entry in data["skipped"]}


def test_the_plan_lists_clips_and_bytes_and_writes_nothing(
    machine: Machine, source: Path, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    put(clips, source, b_dot_mp4="plain", a_dot_mp4="long")
    (source / "cut.mp4").write_bytes(clips["plain"].read_bytes()[:4000])
    # Nothing of the machine is written either: not even its identifier.
    machine.env.pop("MCC_HOST_ID")
    before = fingerprint(tmp_path)

    data = plan(machine, source)

    assert fingerprint(tmp_path) == before
    assert data["changed"] is False
    assert data["batch_id"] == "viaje-a-cadiz"
    assert paths(data) == [["a.mp4"], ["b.mp4"]]
    sizes = [(source / name).stat().st_size for name in ("a.mp4", "b.mp4")]
    assert [c["size_bytes"] for c in data["clips"]] == sizes
    assert data["total_bytes"] == sum(sizes)
    assert data["clips"][0]["duration_s"] == pytest.approx(2, abs=0.1)
    assert data["clips"][0]["recorded_at"].startswith("2026-05-04T10:11:12")
    assert data["clips"][0]["clock"] == "claimed"
    assert reasons(data) == {"cut.mp4": "unreadable"}
    # Same order, same answer.
    assert plan(machine, source) == data


def test_neither_the_place_nor_the_path_of_the_folder_is_said(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="placed", b_dot_mp4="plain")

    exit_code, document = machine.run("media", "ingest", str(source), "--project", "uno")

    assert exit_code == 0
    assert [c["has_location"] for c in document["data"]["clips"]] == [True, False]
    human = ("media", "ingest", str(source), "--project", "uno", "--human")
    execute(create_app(), human)
    said = capsys.readouterr()
    everything = json.dumps(document, ensure_ascii=False) + said.out + said.err
    for secret in ("40.4168", "003.7038", "Fulanita", str(source)):
        assert secret not in everything


def test_the_kind_is_what_the_content_says_not_the_extension(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, video_dot_dat="plain")
    (source / "texto.mp4").write_text("no soy un vídeo", encoding="utf-8")
    ffmpeg("-f", "lavfi", "-i", "sine=d=1", "-f", "mp4", str(source / "sonido.mp4"))
    # A list of files that ffprobe would open others with.
    (source / "lista.mov").write_text(f"ffconcat version 1.0\nfile {clips['plain']}\n")
    (source / "lista.m3u8").write_text(f"#EXTM3U\n#EXTINF:1,\n{clips['plain']}\n")
    with (source / "enorme.mp4").open("wb") as sparse:
        sparse.truncate(5 * 1024**3)

    data = plan(machine, source)

    assert paths(data) == [["video.dat"]]
    assert reasons(data) == {
        "enorme.mp4": "unreadable",
        "lista.m3u8": "unreadable",
        "lista.mov": "unreadable",
        "sonido.mp4": "no_video",
        "texto.mp4": "unreadable",
    }


def test_every_file_left_out_is_named_with_its_reason(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project(machine)
    outside = put(clips, tmp_path / "fuera", ajeno_dot_mp4="plain")
    put(clips, source, DCIM__a_dot_mp4="plain")
    for name in ("g.LRV", "g.THM", "g.WAV", "f.JPG", "s.360", ".n.mp4.icloud", ".DS_Store"):
        (source / name).write_bytes(b"x")
    put(clips, source / ".Trashes", b_dot_mp4="plain")
    (source / "/".join("d" * 17)).mkdir(parents=True)
    (source / "enlace.mp4").symlink_to(source / "DCIM" / "a.mp4")
    (source / "carpeta").symlink_to(outside)
    (source / "roto").symlink_to(tmp_path / "nada")
    os.mkfifo(source / "tubo.mp4")
    (source / os.fsdecode(b"mal\xff.mp4")).write_bytes(b"x")
    opens = spy_on_opens(monkeypatch, source)

    data = plan(machine, source)

    assert paths(data) == [["DCIM/a.mp4"]]
    assert reasons(data) == {
        ".DS_Store": "hidden",
        ".Trashes": "hidden",
        ".n.mp4.icloud": "not_downloaded",
        "carpeta": "link",
        "/".join("d" * 16): "too_deep",
        "enlace.mp4": "link",
        "f.JPG": "photo",
        "g.LRV": "low_res_copy",
        "g.THM": "thumbnail",
        "g.WAV": "audio_sidecar",
        "mal\\xff.mp4": "unsupported_name",
        "roto": "link",
        "s.360": "video_360",
        "tubo.mp4": "not_a_file",
    }
    assert [entry["path"] for entry in data["skipped"]] == sorted(reasons(data))
    # Only the folders and the candidate are opened, to read and without following links.
    opened = sorted(name for name, _ in opens)
    assert opened == sorted([str(source.resolve()), "DCIM", "a.mp4", *"d" * 15])
    assert only_reads(opens)


def test_the_technical_data_of_a_phone_and_hdr_clip(
    machine: Machine, source: Path, tmp_path: Path
) -> None:
    project(machine)
    flat = tmp_path / "flat.mp4"
    # Ten frames at 30 per second and twenty at 15.
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=1", "-f", "lavfi", "-i", "sine=d=1",
           "-f", "lavfi", "-i", "sine=f=880:d=1", "-map", "0", "-map", "1", "-map", "2",
           "-vf", "setpts='if(lt(N,10),N,10+(N-10)*2)/30/TB'", "-fps_mode", "vfr",
           "-c:v", "libx265", "-preset", "ultrafast", "-x265-params",
           "log-level=none:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc",
           "-pix_fmt", "yuv420p10le", "-color_primaries", "bt2020",
           "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", "-c:a", "aac",
           str(flat))  # fmt: skip
    ffmpeg("-display_rotation", "90", "-i", str(flat), "-map", "0", "-c", "copy",
           str(source / "hdr.mp4"))  # fmt: skip

    (found,) = plan(machine, source)["clips"]

    video, *audios = found["probe"]["tracks"]
    assert (video["codec"], video["bits"], video["rotation"]) == ("hevc", 10, 90)
    assert video["color_transfer"] == "arib-std-b67"
    assert video["color_primaries"] == "bt2020" and video["color_space"] == "bt2020nc"
    assert video["rate_nominal"] == "30/1" and video["rate_average"] != "30/1"
    assert [a["codec"] for a in audios] == ["aac", "aac"]
    assert found["probe"]["start_s"] == 0.0 and found["duration_s"] > 1


def test_chapters_make_one_clip_and_a_gap_is_warned(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(
        clips,
        source,
        a__GX010042_dot_MP4="long",
        a__GX020042_dot_MP4="plain",
        a__GX010043_dot_MP4="plain",
        a__GX030042_dot_MP4="small",
        b__GX020042_dot_MP4="plain",
    )
    command = ("media", "ingest", str(source), "--project", "uno")

    with untouched(source):
        document = machine.ok(*command)

    data = document["data"]
    assert paths(data) == [
        ["a/GX010042.MP4", "a/GX020042.MP4"],
        ["a/GX010043.MP4"],
        ["a/GX030042.MP4"],
        ["b/GX020042.MP4"],
    ]
    joined = data["clips"][0]
    assert joined["files"][1]["start_s"] == joined["files"][0]["duration_s"]
    assert joined["duration_s"] == pytest.approx(3, abs=0.2)
    assert [c["warnings"] for c in data["clips"]] == [[], [], [], ["CHAPTER_MISSING"]]
    assert [w["code"] for w in document["warnings"]] == ["CHAPTER_MISSING"]


@pytest.mark.parametrize(("kind", "code"), [("footage", 7), ("mixed", 0)])
def test_footage_that_stays_on_its_machine_is_not_read_from_the_cloud(
    machine: Machine,
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    code: int,
) -> None:
    project(machine, kind=kind)
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    before = fingerprint(tmp_path)
    opens = spy_on_opens(monkeypatch, source)

    exit_code, document = machine.run("media", "ingest", str(source), "--project", "uno")

    assert exit_code == code
    assert fingerprint(tmp_path) == before
    if code:
        assert document["error"]["code"] == "LOCAL_ONLY"
        assert not opens


@pytest.mark.parametrize(
    ("folder", "code", "exit_code"),
    [
        ("nada", "SOURCE_FOLDER_INVALID", 3),
        ("un-fichero", "SOURCE_FOLDER_INVALID", 3),
        ("store", "SOURCE_OVERLAPS_STORE", 3),
        ("store/projects/otro", "SOURCE_OVERLAPS_STORE", 3),
        (".", "SOURCE_OVERLAPS_STORE", 3),
    ],
)
def test_a_folder_that_cannot_be_the_source(
    machine: Machine, tmp_path: Path, folder: str, code: str, exit_code: int
) -> None:
    project(machine)
    project(machine, "otro")
    (tmp_path / "un-fichero").write_bytes(b"x")
    before = fingerprint(tmp_path)

    done, document = machine.run("media", "ingest", str(tmp_path / folder), "--project", "uno")

    assert (done, document["error"]["code"]) == (exit_code, code)
    assert str(tmp_path) not in json.dumps(document)
    assert fingerprint(tmp_path) == before


def test_only_the_project_of_the_order(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    project(machine, "otro")
    put(clips, source, a_dot_mp4="plain")
    before = fingerprint(machine.store)

    plan(machine, source)
    missing, document = machine.run("media", "ingest", str(source), "--project", "tres")

    assert (missing, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")
    assert fingerprint(machine.store) == before


def test_the_batch_may_be_named(machine: Machine, source: Path) -> None:
    project(machine)

    assert plan(machine, source, "--batch", "dia-1")["batch_id"] == "dia-1"
    command = ("media", "ingest", str(source), "--project", "uno", "--batch", "../../otro")
    exit_code, document = machine.run(*command)

    assert (exit_code, document["error"]["code"]) == (3, "INVALID_IDENTIFIER")


def test_a_source_that_is_read_only(machine: Machine, source: Path, clips: dict[str, Path]) -> None:
    project(machine)
    put(clips, source, DCIM__a_dot_mp4="plain")
    for path in (source / "DCIM" / "a.mp4", source / "DCIM", source):
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        assert paths(plan(machine, source)) == [["DCIM/a.mp4"]]
    finally:
        for path in (source, source / "DCIM"):
            path.chmod(0o755)


@pytest.mark.parametrize("failure", [RuntimeError("provocado"), KeyboardInterrupt()])
def test_a_plan_that_is_cut_leaves_the_source_and_no_descriptor(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
) -> None:
    project(machine)
    put(clips, source, DCIM__a_dot_mp4="plain")

    def cut(*_: object) -> None:
        raise failure

    # A failure of one file is its own; this cuts the whole plan.
    monkeypatch.setattr(planning, "group_clips", cut)
    open_before = sum(1 for _ in os.scandir("/dev/fd"))

    command = ("media", "ingest", str(source), "--project", "uno")

    # An interruption may come out as it is or as an exit code: either way, nothing changed.
    with untouched(source), contextlib.suppress(KeyboardInterrupt):
        assert execute(create_app(), command) != 0

    assert sum(1 for _ in os.scandir("/dev/fd")) == open_before


def test_a_folder_inside_that_cannot_be_listed_does_not_stop_the_rest(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="plain", cerrada__b_dot_mp4="plain", cerrada_dot_mp4="plain")
    real = os.open

    # Permissions do not stop root, which may be who runs this.
    def refused(path: Any, flags: int, mode: int = 0o777, *, dir_fd: int | None = None) -> int:
        if path in ("cerrada", "cerrada.mp4"):
            raise PermissionError
        return real(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", refused)

    data = plan(machine, source)

    assert paths(data) == [["a.mp4"]]
    assert reasons(data) == {"cerrada": "unreadable", "cerrada.mp4": "unreadable"}


def test_without_ffprobe_the_order_says_what_is_missing(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project(machine)
    (source / "a.mp4").write_bytes(b"x")
    monkeypatch.setenv("PATH", str(tmp_path))

    exit_code, document = machine.run("media", "ingest", str(source), "--project", "uno")

    assert (exit_code, document["error"]["code"]) == (7, "TOOL_MISSING")


def test_the_schema_of_the_inventory_takes_what_is_planned_and_nothing_personal(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="placed", b_dot_LRV="plain")
    data = plan(machine, source)
    schema = load("ingest.schema.json")
    (planned,) = data["clips"]
    # What copying will add to each clip.
    asset = {
        **planned,
        "asset_id": "ast_" + "0" * 26,
        "storage": "copied",
        "volume": None,
        "sha256": "0" * 64,
        "files": [{**f, "sha256": "0" * 64} for f in planned["files"]],
    }
    inventory = {
        "schema_version": 1,
        "revision": 1,
        "batch_id": data["batch_id"],
        "assets": [asset],
        "skipped": data["skipped"],
    }

    jsonschema.validate(inventory, schema)
    InventoryModel.model_validate_json(json.dumps(inventory))
    for extra in ({"latitude": 40.4}, {"serial": "C3441"}, {"source": str(source)}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**inventory, "assets": [{**asset, **extra}]}, schema)
    assert yaml.safe_dump(inventory)


def ffmpeg_clip(target: Path, *extra: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=6", "-c:v", "libx264", "-preset",
           "ultrafast", "-pix_fmt", "yuv420p", "-g", "30", *extra, str(target))  # fmt: skip
    return target


@pytest.mark.parametrize("value", ["inf", "nan", "1e400", "de lado"])
def test_metadata_that_cannot_be_parsed_loses_only_its_file(
    machine: Machine, source: Path, clips: dict[str, Path], value: str
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="plain")
    # ffmpeg does not write a `rotate` tag: another name of the same length is renamed.
    hostile = ffmpeg_clip(source / "b.mkv", "-metadata:s:v:0", f"rotatx={value}")
    content = hostile.read_bytes()
    assert b"ROTATX" in content
    hostile.write_bytes(content.replace(b"ROTATX", b"ROTATE"))

    data = plan(machine, source)

    assert paths(data) == [["a.mp4"]]
    assert reasons(data) == {"b.mkv": "unreadable"}


@pytest.mark.parametrize("failure", [OverflowError(), RecursionError(), OSError(), RuntimeError()])
def test_no_file_can_abort_the_plan(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="plain", b_dot_mp4="long")
    real = media_files.FileTools.inspect
    small = (source / "a.mp4").stat().st_size

    def hostile(self: media_files.FileTools, descriptor: int) -> Any:
        if os.fstat(descriptor).st_size == small:
            raise failure
        return real(self, descriptor)

    monkeypatch.setattr(media_files.FileTools, "inspect", hostile)

    data = plan(machine, source)

    assert paths(data) == [["b.mp4"]]
    assert reasons(data) == {"a.mp4": "unreadable"}


def test_a_clip_that_is_cut_is_never_said_to_be_healthy(
    machine: Machine, source: Path, tmp_path: Path
) -> None:
    project(machine)
    whole = tmp_path / "enteros"
    made = [
        ffmpeg_clip(whole / "rapido.mp4", "-movflags", "+faststart"),
        ffmpeg_clip(whole / "camara.mov"),
        ffmpeg_clip(whole / "cine.mkv"),
        ffmpeg_clip(whole / "viejo.avi"),
        ffmpeg_clip(whole / "tele.ts"),
    ]
    for path in made:
        content = path.read_bytes()
        (source / f"entero_{path.name}").write_bytes(content)
        part = len(content) // (3 if path.suffix == ".mp4" else 2)
        (source / f"cortado_{path.name}").write_bytes(content[:part])

    with untouched(source):
        document = machine.ok("media", "ingest", str(source), "--project", "uno")

    said = {c["files"][0]["path"]: c["completeness"] for c in document["data"]["clips"]}
    assert said == {
        "entero_rapido.mp4": "complete",
        "entero_camara.mov": "complete",
        "entero_cine.mkv": "complete",
        "entero_viejo.avi": "complete",
        "entero_tele.ts": "unverified",
        "cortado_rapido.mp4": "truncated",
        "cortado_cine.mkv": "truncated",
        "cortado_viejo.avi": "truncated",
        "cortado_tele.ts": "unverified",
    }
    assert reasons(document["data"]) == {"cortado_camara.mov": "unreadable"}
    assert [w["code"] for w in document["warnings"]] == ["CLIP_TRUNCATED"] * 3


@pytest.mark.parametrize("folder", ["", "   ", "\t\n"])
def test_an_empty_folder_is_not_the_current_one(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    folder: str,
) -> None:
    project(machine)
    put(clips, source, a_dot_mp4="plain")
    monkeypatch.chdir(source)

    exit_code, document = machine.run("media", "ingest", folder, "--project", "uno")

    assert (exit_code, document["error"]["code"]) == (3, "SOURCE_FOLDER_INVALID")


def test_a_name_cannot_fake_a_line_of_the_text(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    project(machine)
    fake = "a\n  fuera: boda.mp4 \x1b[2K\u202e.mp4"
    shutil.copyfile(clips["plain"], source / fake)
    shutil.copyfile(clips["plain"], source / "GX020001\r.JPG")
    shutil.copyfile(clips["plain"], source / "GX020042.MP4")

    data = plan(machine, source)
    execute(create_app(), ("media", "ingest", str(source), "--project", "uno", "--human"))
    said = capsys.readouterr().out

    assert [fake] in paths(data)
    assert not set("\x1b\r\u202e") & set(said)
    assert "a\\n  fuera: boda.mp4 \\x1b[2K\\u202e.mp4" in said
    assert not [line for line in said.splitlines() if line.startswith("  fuera: boda")]


def test_a_name_that_is_not_utf8_is_stored_so_that_it_can_be_read_back(
    machine: Machine, source: Path
) -> None:
    project(machine)
    raw = [b"mal\xff\\x41.mp4", b".oculto\xfe", b"carpeta\xc3"]
    for name in raw[:2]:
        (source / os.fsdecode(name)).write_bytes(b"x")
    (source / os.fsdecode(raw[2])).mkdir()
    # A valid name that looks escaped is left as it is, and told apart by its reason.
    (source / "mal\\xff.jpg").write_bytes(b"x")

    data = plan(machine, source)

    found = reasons(data)
    assert found.pop("mal\\xff.jpg") == "photo"
    assert set(found.values()) == {"unsupported_name"}
    escape = re.compile(rb"\\(\\|x[0-9a-f]{2})")

    def read_back(path: str) -> bytes:
        return escape.sub(
            lambda m: b"\\" if m[1] == b"\\" else bytes([int(m[1][1:], 16)]), path.encode()
        )

    assert sorted(map(read_back, found)) == sorted(raw)


def fake_ffprobe(monkeypatch: pytest.MonkeyPatch, folder: Path, command: str) -> None:
    folder.mkdir()
    tool = folder / "ffprobe"
    tool.write_text(f"#!/bin/sh\nexec {command}\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))


@pytest.mark.parametrize(
    ("command", "reason"), [("/bin/sleep 60", "timeout"), ("/usr/bin/yes", "unreadable")]
)
def test_a_tool_that_hangs_or_floods_is_stopped_and_the_plan_goes_on(
    machine: Machine,
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    reason: str,
) -> None:
    project(machine)
    (source / "a.mp4").write_bytes(b"x")
    (source / "b.mp4").write_bytes(b"x")
    fake_ffprobe(monkeypatch, tmp_path / "bin", command)
    # The flood must be stopped by its size long before any time limit.
    limit = 0.5 if reason == "timeout" else 20.0
    monkeypatch.setattr(media_files, "INSPECT_TIMEOUT_S", limit)
    started = time.monotonic()

    data = plan(machine, source)

    assert reasons(data) == {"a.mp4": reason, "b.mp4": reason}
    assert time.monotonic() - started < 15


def test_ffprobe_is_given_an_open_file_and_only_some_formats(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, DCIM__a_dot_mp4="plain")
    ffmpeg_clip(source / "b.flv")
    seen: list[list[str]] = []
    real = subprocess.Popen

    def spied(arguments: list[str], *rest: Any, **named: Any) -> Any:
        seen.append(list(arguments))
        return real(arguments, *rest, **named)

    monkeypatch.setattr(subprocess, "Popen", spied)

    data = plan(machine, source)

    assert paths(data) == [["DCIM/a.mp4"]]
    assert reasons(data) == {"b.flv": "unreadable"}
    probes = [argv for argv in seen if argv[0].endswith("ffprobe")]
    assert len(probes) == 2
    for argv in probes:
        assert re.fullmatch(r"file:/dev/fd/\d+", argv[-1])
        assert not [a for a in argv if str(source) in a or "a.mp4" in a or "b.flv" in a]
        assert "-format_whitelist" in argv
