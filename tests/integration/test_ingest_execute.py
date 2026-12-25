"""E07-REQ-01.2 to 01.8, 02, 02.2, INV-4.1, INV-11 and INV-13: `mcc media ingest --execute`,
`--reference` and `mcc media verify`."""

import contextlib
import errno
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.cli.api import create_app, execute
from mcc.editing.adapters.outbound import digests, library_files
from mcc.editing.adapters.outbound.source_folder import OpenFolder
from mcc.editing.application.plan import LeftOut
from tests.integration import test_project_state as state
from tests.integration.test_ingest_plan import ffmpeg_clip
from tests.support.contracts import load
from tests.support.footage import clip, fingerprint, only_reads, spy_on_opens, untouched

Machine = state.Machine
machine = state.machine


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("clips")
    return {
        "one": clip(folder / "one.mp4"),
        "two": clip(folder / "two.mp4", seconds=2),
        "three": clip(folder / "three.mp4", size="160x90"),
        "four": clip(folder / "four.mp4", size="160x90", seconds=2),
    }


@pytest.fixture
def source(tmp_path: Path) -> Path:
    folder = tmp_path / "Fulanita Mengana" / "Viaje"
    folder.mkdir(parents=True)
    return folder


def put(clips: dict[str, Path], folder: Path, names: dict[str, str]) -> Path:
    for name, kind in names.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(clips[kind], target)
    return folder


def project(m: Machine, project_id: str = "uno") -> None:
    m.ok("project", "create", project_id, "--kind", "footage")


def args(source: Path, *extra: str, project_id: str = "uno") -> tuple[str, ...]:
    return ("media", "ingest", str(source), "--project", project_id, "--execute", *extra)


def ingest(m: Machine, source: Path, *extra: str) -> dict[str, Any]:
    with untouched(source):
        document = m.ok(*args(source, *extra))
    assert document["meta"]["executed"] is True
    return document


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def library(m: Machine, project_id: str = "uno") -> Path:
    return m.folder(project_id) / "library"


def raw(m: Machine) -> list[str]:
    folder = library(m) / "raw"
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir())


def inventory(m: Machine, batch: str = "viaje") -> dict[str, Any]:
    content = (library(m) / "ingest" / f"{batch}.json").read_bytes()
    document: dict[str, Any] = json.loads(content)
    jsonschema.validate(document, load("ingest.schema.json"))
    return document


def recorded(document: dict[str, Any]) -> list[str]:
    return [f["path"] for a in document["assets"] for f in a["files"]]


def reasons(data: dict[str, Any]) -> dict[str, str]:
    return {entry["path"]: entry["reason"] for entry in data["skipped"]}


def assert_copies_are_whole(m: Machine, batch: str = "viaje") -> None:
    for asset in inventory(m, batch)["assets"]:
        for entry in asset["files"]:
            copy = library(m) / "raw" / batch / entry.get("stored_as", entry["path"])
            assert sha(copy) == entry["sha256"]
            assert copy.stat().st_size == entry["size_bytes"]


def test_each_clip_is_copied_verified_protected_and_recorded(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"100GOPRO/a.mp4": "one", "b.mp4": "two"})
    (source / "cut.mp4").write_bytes(clips["one"].read_bytes()[:4000])
    opens = spy_on_opens(monkeypatch, source)
    monkeypatch.setattr(digests, "_CHUNK", 1000)

    document = ingest(machine, source)

    data = document["data"]
    assert data["changed"] is True
    assert reasons(data) == {"cut.mp4": "unreadable"}
    assert raw(machine) == ["viaje/100GOPRO/a.mp4", "viaje/b.mp4"]
    for name in ("100GOPRO/a.mp4", "b.mp4"):
        copy = library(machine) / "raw/viaje" / name
        assert copy.read_bytes() == (source / name).read_bytes()
        assert not copy.stat().st_mode & 0o222
    first = data["assets"][0]
    assert first["sha256"] == first["files"][0]["sha256"] == sha(source / "100GOPRO/a.mp4")
    assert (first["storage"], first["volume"]) == ("copied", None)
    assert first["probe"]["tracks"][0]["codec"] == "h264"
    assert data["copied_bytes"] == data["total_bytes"] > 0
    assert inventory(machine)["assets"] == data["assets"]
    said = json.dumps(document) + json.dumps(inventory(machine))
    assert "Fulanita" not in said and str(source) not in said
    events = [e for e in machine.events() if e["type"] == "footage.ingested"]
    assert [(e["subject_id"], e["from"], e["to"], e["host_id"]) for e in events] == [
        ("viaje", "0", "2", "nube")
    ]
    # The source is only read, each name inside its folder already open, and no link followed.
    assert only_reads(opens)
    assert [name for name, _ in opens if name.startswith("/")] == [str(source.resolve())]

    before = fingerprint(machine.store)
    again = ingest(machine, source)

    assert again["data"]["changed"] is False
    assert again["data"]["copied_bytes"] == 0
    assert again["data"]["assets"] == data["assets"]
    assert again["data"]["skipped"] == data["skipped"]
    assert fingerprint(machine.store) == before


def test_a_cut_clip_is_not_registered_and_leaves_a_gap(
    machine: Machine, source: Path, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    whole = ffmpeg_clip(tmp_path / "w.mp4", "-movflags", "+faststart").read_bytes()
    put(clips, source, {"GX010042.MP4": "one", "GX030042.MP4": "three"})
    (source / "GX020042.MP4").write_bytes(whole[: len(whole) // 3])

    document = ingest(machine, source)

    assert reasons(document["data"]) == {"GX020042.MP4": "truncated"}
    assert recorded(document["data"]) == ["GX010042.MP4", "GX030042.MP4"]
    assert raw(machine) == ["viaje/GX010042.MP4", "viaje/GX030042.MP4"]
    codes = [w["code"] for w in document["warnings"]]
    assert codes == ["CHAPTER_MISSING", "CHAPTER_MISSING", "CLIPS_NOT_INGESTED"]


def test_chapters_are_one_asset_with_the_hash_of_their_hashes(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"GX010042.MP4": "one", "GX020042.MP4": "two"})

    (asset,) = ingest(machine, source)["data"]["assets"]

    hashes = [sha(source / "GX010042.MP4"), sha(source / "GX020042.MP4")]
    assert [f["sha256"] for f in asset["files"]] == hashes
    assert asset["sha256"] == hashlib.sha256("\n".join(hashes).encode()).hexdigest()
    assert ingest(machine, source)["data"]["changed"] is False


def failing_at(
    monkeypatch: pytest.MonkeyPatch, target: str, call: int, action: Callable[..., Any]
) -> None:
    """`action` takes the place of the `call`th call of `library_files.<target>`."""
    real = getattr(library_files, target)
    calls: list[int] = []

    def patched(*args: Any) -> Any:
        calls.append(1)
        return action(real, *args) if len(calls) == call else real(*args)

    monkeypatch.setattr(library_files, target, patched)


def altered(real: Any, handle: int, content: bytes) -> None:
    real(handle, bytes([content[0] ^ 1]) + content[1:])


def full(*_: Any) -> None:
    raise OSError(errno.ENOSPC, "full")


def denied(*_: Any) -> None:
    raise PermissionError


@pytest.mark.parametrize(
    ("action", "reason"), [(altered, "copy_mismatch"), (full, "no_space"), (denied, "write_failed")]
)
def test_a_copy_that_goes_wrong_leaves_nothing_and_the_rest_go_on(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    action: Callable[..., Any],
    reason: str,
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two", "c.mp4": "three"})
    failing_at(monkeypatch, "write_all", 2, action)

    data = ingest(machine, source)["data"]

    assert reasons(data) == {"b.mp4": reason}
    assert raw(machine) == ["viaje/a.mp4", "viaje/c.mp4"]
    assert recorded(inventory(machine)) == ["a.mp4", "c.mp4"]

    # The next run takes only what is missing and forgets the failure.
    again = ingest(machine, source)["data"]
    assert again["skipped"] == []
    assert again["copied_bytes"] == (source / "b.mp4").stat().st_size
    assert_copies_are_whole(machine)


def append(path: Path) -> None:
    with path.open("ab") as file:
        file.write(b"more")


def overwrite(path: Path) -> None:
    """Same size and file number: only its dates tell."""
    with path.open("r+b") as file:
        file.seek(-1, os.SEEK_END)
        file.write(b"\x7f")


def replace(path: Path) -> None:
    other = path.with_name(".new")
    other.write_bytes(path.read_bytes())
    other.replace(path)


@pytest.mark.parametrize("change", [append, overwrite, replace])
def test_a_source_that_changes_while_it_is_copied_is_a_failure(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Path], None],
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two"})

    def while_copying(real: Any, handle: int, content: bytes) -> None:
        real(handle, content)
        change(source / "a.mp4")

    failing_at(monkeypatch, "write_all", 1, while_copying)

    data = machine.ok(*args(source))["data"]

    assert reasons(data) == {"a.mp4": "source_changed"}
    assert raw(machine) == ["viaje/b.mp4"]


@pytest.mark.parametrize(("failure", "reason"), [(b"", "source_changed"), (None, "unreadable")])
def test_a_source_that_cannot_be_read_whole_is_a_failure(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    failure: bytes | None,
    reason: str,
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two"})
    first = (source / "a.mp4").stat().st_ino
    real = digests.read_chunk

    def short(handle: int) -> bytes:
        if os.fstat(handle).st_ino != first:
            return real(handle)
        if failure is None:
            raise OSError(errno.EIO, "bad sector")
        return failure

    monkeypatch.setattr(digests, "read_chunk", short)

    data = ingest(machine, source)["data"]

    assert reasons(data) == {"a.mp4": reason}
    assert raw(machine) == ["viaje/b.mp4"]


def test_the_hash_is_of_the_whole_file_wherever_the_descriptor_was(tmp_path: Path) -> None:
    (tmp_path / "f").write_bytes(b"whole content")
    handle = os.open(tmp_path / "f", os.O_RDONLY)
    try:
        os.lseek(handle, 6, os.SEEK_SET)
        assert digests.digest(handle) == (sha(tmp_path / "f"), 13)
    finally:
        os.close(handle)


def disk(monkeypatch: pytest.MonkeyPatch, free: Callable[[], int]) -> None:
    usage = shutil.disk_usage("/")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=free()))


def test_clips_that_do_not_fit_are_refused_before_copying(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two", "same.mp4": "one"})
    needed = sum((source / name).stat().st_size for name in ("a.mp4", "b.mp4"))
    margin = 5_000_000_000
    disk(monkeypatch, lambda: margin + needed - 1)

    with untouched(source):
        code, document = machine.run(*args(source))

    assert (code, document["error"]["code"]) == (3, "NOT_ENOUGH_SPACE")
    assert document["error"]["details"] == {
        "needed_bytes": needed,
        "free_bytes": margin + needed - 1,
        "margin_bytes": margin,
    }
    assert not library(machine).exists()

    disk(monkeypatch, lambda: margin + needed)
    assert ingest(machine, source)["data"]["copied_bytes"] == needed
    # With everything in, a full disk refuses nothing.
    disk(monkeypatch, lambda: 0)
    assert ingest(machine, source)["data"]["changed"] is False


def test_the_space_is_asked_again_before_each_file(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two"})
    answers = iter([10**12, 10**12, 0])
    disk(monkeypatch, lambda: next(answers))

    data = ingest(machine, source)["data"]

    assert reasons(data) == {"b.mp4": "no_space"}
    assert raw(machine) == ["viaje/a.mp4"]


# `mcc` in a process of its own, killed at one point while it takes the second clip.
CUT = """
import os, signal, sys
from mcc.cli.wiring import main
from mcc.editing.adapters.outbound import inventory_files, library_files

point = sys.argv.pop(1)
calls = []

def die():
    os.kill(os.getpid(), signal.SIGKILL)

def at_second(owner, name, act):
    real = getattr(owner, name)
    def patched(*args):
        calls.append(1)
        return act(real, *args) if len(calls) == 2 else real(*args)
    setattr(owner, name, patched)

def half(real, handle, content):
    real(handle, content[: len(content) // 2])
    die()

def placed(real, *args):
    real(*args)
    die()

if point == "copy":
    at_second(library_files, "write_all", half)
elif point == "verify":
    at_second(library_files, "_uncached", lambda *_: die())
elif point == "place":
    at_second(library_files, "add_whole", lambda *_: die())
elif point == "placed":
    at_second(library_files, "add_whole", placed)
else:
    at_second(inventory_files.InventoryFiles, "write", lambda *_: die())
main()
"""


@pytest.mark.parametrize("point", ["copy", "verify", "place", "placed", "record"])
def test_a_killed_ingest_is_resumed_without_partial_files_or_twins(
    machine: Machine, source: Path, clips: dict[str, Path], point: str
) -> None:
    project(machine)
    names = {"a.mp4": "one", "b.mp4": "two", "c.mp4": "three", "d.mp4": "four"}
    put(clips, source, names)

    with untouched(source):
        done = subprocess.run(
            [sys.executable, "-c", CUT, point, *args(source)],
            env=machine.env,
            capture_output=True,
            check=False,
            timeout=60,
        )

    assert done.returncode == -signal.SIGKILL, done.stderr
    assert recorded(inventory(machine)) == ["a.mp4"]
    assert_copies_are_whole(machine)
    final = [name for name in raw(machine) if "/." not in name]
    placed = point in ("placed", "record")
    assert final == ["viaje/a.mp4"] + (["viaje/b.mp4"] if placed else [])

    data = ingest(machine, source)["data"]

    sizes = {name: (source / name).stat().st_size for name in names}
    missing = ["c.mp4", "d.mp4"] if placed else ["b.mp4", "c.mp4", "d.mp4"]
    assert data["copied_bytes"] == sum(sizes[name] for name in missing)
    assert raw(machine) == [f"viaje/{name}" for name in names]
    assert recorded(inventory(machine)) == list(names)
    assert_copies_are_whole(machine)


def test_an_interrupted_copy_leaves_no_temporary(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})

    def interrupt(*_: Any) -> None:
        raise KeyboardInterrupt

    failing_at(monkeypatch, "write_all", 1, interrupt)

    with untouched(source), contextlib.suppress(KeyboardInterrupt):
        assert execute(create_app(), args(source)) != 0

    assert raw(machine) == []
    assert not (library(machine) / "ingest").exists()


def test_the_same_content_is_kept_once(
    machine: Machine, source: Path, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "one"})

    data = ingest(machine, source)["data"]

    (asset,) = data["assets"]
    assert data["skipped"] == [
        {"path": "b.mp4", "reason": "duplicate", "duplicate_of": asset["asset_id"]}
    ]
    card = put(clips, tmp_path / "Otra", {"z.mp4": "one"})
    other = ingest(machine, card)["data"]
    assert (other["assets"], other["copied_bytes"]) == ([], 0)
    assert other["skipped"][0]["duplicate_of"] == asset["asset_id"]
    assert inventory(machine, "otra")["skipped"] == other["skipped"]
    assert raw(machine) == ["viaje/a.mp4"]
    assert ingest(machine, card)["data"]["changed"] is False


def test_the_same_name_with_other_content_is_kept_apart(
    machine: Machine, source: Path, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    put(clips, source, {"100GOPRO/a.mp4": "one"})
    second = put(clips, tmp_path / "card", {"100GOPRO/a.mp4": "two"})
    third = put(clips, tmp_path / "third", {"100GOPRO/A.MP4": "three"})

    for card in (source, second, third):
        ingest(machine, card, "--batch", "viaje")

    assert raw(machine) == [
        "viaje/100GOPRO/A~3.MP4",
        "viaje/100GOPRO/a.mp4",
        "viaje/100GOPRO/a~2.mp4",
    ]
    assert_copies_are_whole(machine)
    assert [a["files"][0].get("stored_as") for a in inventory(machine)["assets"]] == [
        None,
        "100GOPRO/a~2.mp4",
        "100GOPRO/A~3.MP4",
    ]
    assert machine.ok("media", "verify", "--project", "uno")["data"]["problems"] == []
    assert ingest(machine, second, "--batch", "viaje")["data"]["changed"] is False


def test_a_file_already_in_the_library_is_never_written_over(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    stranger = library(machine) / "raw/viaje/a.mp4"
    stranger.parent.mkdir(parents=True)
    stranger.write_bytes(b"not mine")

    data = ingest(machine, source)["data"]

    assert stranger.read_bytes() == b"not mine"
    assert data["assets"][0]["files"][0]["stored_as"] == "a~2.mp4"
    assert_copies_are_whole(machine)


def test_a_disk_without_hard_links_still_never_writes_over(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two"})
    stranger = library(machine) / "raw/viaje/a.mp4"
    stranger.parent.mkdir(parents=True)
    stranger.write_bytes(b"not mine")

    def refused(*_: Any, **__: Any) -> None:
        raise OSError(errno.EPERM, "no hard links")

    monkeypatch.setattr(os, "link", refused)

    ingest(machine, source)

    assert stranger.read_bytes() == b"not mine"
    assert raw(machine) == ["viaje/a.mp4", "viaje/a~2.mp4", "viaje/b.mp4"]
    assert_copies_are_whole(machine)


def test_a_repeated_order_tells_when_a_copy_is_gone(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    ingest(machine, source)
    (library(machine) / "raw/viaje/a.mp4").unlink()

    document = ingest(machine, source)

    assert codes(document) == ["COPY_MISSING"]
    assert document["data"]["copied_bytes"] == (source / "a.mp4").stat().st_size
    assert raw(machine) == ["viaje/a.mp4"]
    assert_copies_are_whole(machine)
    assert_kept(document, source)


def test_only_the_project_of_the_order_is_written(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    project(machine, "otro")
    put(clips, source, {"a.mp4": "one"})
    before = fingerprint(machine.folder("otro"))

    ingest(machine, source)
    machine.ok("media", "verify", "--project", "uno")

    assert fingerprint(machine.folder("otro")) == before
    # What another project holds is not a repeat in this one.
    other = machine.ok(*args(source, project_id="otro"))["data"]
    assert len(other["assets"]) == 1


def test_a_linked_library_is_not_written_through(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    project(machine, "otro")
    put(clips, source, {"a.mp4": "one"})
    library(machine, "otro").mkdir()
    library(machine).symlink_to(library(machine, "otro"))
    before = fingerprint(machine.folder("otro"))

    with untouched(source):
        code, document = machine.run(*args(source))

    assert (code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT")
    assert fingerprint(machine.folder("otro")) == before


def test_a_source_that_is_read_only_is_ingested(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"DCIM/a.mp4": "one"})
    for path in (source / "DCIM/a.mp4", source / "DCIM", source):
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        assert recorded(ingest(machine, source)["data"]) == ["DCIM/a.mp4"]
    finally:
        for path in (source, source / "DCIM"):
            path.chmod(0o755)


def test_an_archived_project_takes_nothing(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    machine.ok("project", "archive", "uno")

    code, _ = machine.run(*args(source))

    assert code != 0
    assert not library(machine).exists()


def test_an_inventory_that_cannot_be_understood_stops_the_order(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    (library(machine) / "ingest").mkdir(parents=True)
    (library(machine) / "ingest/otra.json").write_text('{"schema_version": 1}')

    for command in (args(source), ("media", "verify", "--project", "uno")):
        code, document = machine.run(*command)
        assert (code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert raw(machine) == []


def test_an_inventory_changed_by_another_is_not_replaced(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    ingest(machine, source)
    target = library(machine) / "ingest/viaje.json"
    put(clips, source, {"b.mp4": "two"})

    def meanwhile(real: Any, handle: int, content: bytes) -> None:
        real(handle, content)
        changed = json.loads(target.read_text()) | {"revision": 7}
        target.write_text(json.dumps(changed))

    failing_at(monkeypatch, "write_all", 1, meanwhile)

    code, document = machine.run(*args(source))

    assert (code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert json.loads(target.read_text())["revision"] == 7


@pytest.mark.parametrize("command", ["ingest", "verify"])
def test_footage_stays_on_its_machine(
    machine: Machine,
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    project(machine)
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    before = fingerprint(tmp_path)
    full_args = args(source) if command == "ingest" else ("media", "verify", "--project", "uno")

    code, document = machine.run(*full_args)

    assert (code, document["error"]["code"]) == (7, "LOCAL_ONLY")
    assert fingerprint(tmp_path) == before


def configure(tmp_path: Path, text: str) -> None:
    config = tmp_path / "home/.config/mcc/config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(text)


def test_a_referenced_clip_is_recorded_where_it_is_and_verified(
    machine: Machine, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    volume = tmp_path / "Viajes"
    folder = put(clips, volume / "2026/oslo", {"a.mp4": "one", "b.mp4": "two", "c.mp4": "three"})
    configure(tmp_path, f'[volumes]\nviajes = "{volume}"\n')
    before = fingerprint(tmp_path)
    machine.ok("media", "ingest", str(folder), "--project", "uno", "--reference", "viajes")
    assert fingerprint(tmp_path) == before

    data = ingest(machine, folder, "--reference", "viajes")["data"]

    assert [(a["storage"], a["volume"]) for a in data["assets"]] == [("referenced", "viajes")] * 3
    assert recorded(data) == ["2026/oslo/a.mp4", "2026/oslo/b.mp4", "2026/oslo/c.mp4"]
    assert not (library(machine) / "raw").exists()
    assert str(tmp_path) not in json.dumps(inventory(machine, "oslo"))
    assert ingest(machine, folder, "--reference", "viajes")["data"]["changed"] is False

    verify = ("media", "verify", "--project", "uno")

    def checked() -> tuple[int, dict[str, Any], dict[str, str]]:
        kept = fingerprint(tmp_path)
        code, document = machine.run(*verify)
        assert fingerprint(tmp_path) == kept
        said = {p["path"]: p["status"] for p in document["data"]["problems"]}
        return code, document, said

    assert checked()[::2] == (0, {})
    (folder / "b.mp4").unlink()
    code, document, said = checked()
    assert (code, document["error"]["code"]) == (4, "ORIGINAL_MISSING")
    assert said == {"2026/oslo/b.mp4": "missing"}
    overwrite(folder / "a.mp4")
    (folder / "c.mp4").unlink()
    (folder / "c.mp4").symlink_to(clips["three"])
    code, document, said = checked()
    assert (code, document["error"]["code"]) == (5, "ORIGINAL_CHANGED")
    assert said == {
        "2026/oslo/a.mp4": "changed",
        "2026/oslo/b.mp4": "missing",
        "2026/oslo/c.mp4": "changed",
    }
    volume.rename(tmp_path / "desmontado")
    code, _, said = checked()
    assert code == 4 and set(said.values()) == {"volume_unavailable"} and len(said) == 3


def test_verify_names_changed_missing_and_unrecorded_copies(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "b.mp4": "two"})
    ingest(machine, source)
    copies = library(machine) / "raw/viaje"
    (copies / "a.mp4").chmod(0o644)
    overwrite(copies / "a.mp4")
    (copies / "b.mp4").unlink()
    (copies / "suelto.mp4").write_bytes(b"x")
    (copies / ".mcc-ingest.left").write_bytes(b"x")
    before = fingerprint(machine.store)

    with untouched(source):
        code, document = machine.run("media", "verify", "--project", "uno")

    assert (code, document["error"]["code"]) == (5, "ORIGINAL_CHANGED")
    assert {p["path"]: p["status"] for p in document["data"]["problems"]} == {
        "viaje/a.mp4": "changed",
        "viaje/b.mp4": "missing",
    }
    assert document["data"]["extra"] == ["viaje/.mcc-ingest.left", "viaje/suelto.mp4"]
    assert fingerprint(machine.store) == before


@pytest.mark.parametrize(
    ("config", "volume", "folder", "code", "exit_code"),
    [
        ("", "viajes", "Viajes", "VOLUME_UNKNOWN", 3),
        ('[volumes]\nviajes = "{tmp}/no-esta"\n', "viajes", "Viajes", "ORIGINAL_MISSING", 4),
        ('[volumes]\nviajes = "{tmp}/Viajes"\n', "viajes", "fuera", "SOURCE_FOLDER_INVALID", 3),
        ('[volumes]\nviajes = "relativa"\n', "viajes", "Viajes", "CONFIG_INVALID", 3),
    ],
)
def test_a_reference_that_cannot_be_made(
    machine: Machine,
    tmp_path: Path,
    config: str,
    volume: str,
    folder: str,
    code: str,
    exit_code: int,
) -> None:
    project(machine)
    (tmp_path / "Viajes").mkdir()
    (tmp_path / "fuera").mkdir()
    configure(tmp_path, config.replace("{tmp}", str(tmp_path)))

    for extra in (("--execute",), ()):
        command = ("media", "ingest", str(tmp_path / folder), "--project", "uno")
        done, document = machine.run(*command, "--reference", volume, *extra)
        assert (done, document["error"]["code"]) == (exit_code, code)
    assert not library(machine).exists()


def test_the_text_for_people_says_what_was_copied(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "f.JPG": "two"})

    assert execute(create_app(), (*args(source), "--human")) == 0
    assert execute(create_app(), ("media", "verify", "--project", "uno", "--human")) == 0

    said = capsys.readouterr().out
    assert "1 clips registrados" in said and "fuera: f.JPG (photo)" in said
    assert "1 archivos comprobados" in said


def codes(document: dict[str, Any]) -> list[str]:
    return [w["code"] for w in document["warnings"]]


def assert_kept(document: dict[str, Any], source: Path) -> None:
    """The command may only let the source be erased with a verified copy of each clip."""
    data = document["data"]
    assert (data["complete"], data["without_copy"]) == (True, [])
    assert "CLIPS_NOT_INGESTED" not in codes(document)


def test_a_referenced_clip_is_copied_by_a_later_copy_run(
    machine: Machine, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    card = put(clips, tmp_path / "card/DCIM", {"a.mp4": "one"})
    configure(tmp_path, f'[volumes]\ncard = "{card.parent}"\n')
    referenced = ingest(machine, card, "--reference", "card")
    assert referenced["data"]["without_copy"] == ["a.mp4"]
    assert referenced["data"]["complete"] is False
    assert codes(referenced) == ["CLIPS_NOT_INGESTED"]

    document = ingest(machine, card)

    size = (card / "a.mp4").stat().st_size
    assert (document["data"]["copied_bytes"], document["data"]["skipped"]) == (size, [])
    (asset,) = inventory(machine, "dcim")["assets"]
    assert asset["asset_id"] == referenced["data"]["assets"][0]["asset_id"]
    assert (asset["storage"], asset["volume"], recorded(document["data"])) == (
        "copied",
        None,
        ["a.mp4"],
    )
    assert_copies_are_whole(machine, "dcim")
    assert_kept(document, card)
    assert ingest(machine, card)["data"]["changed"] is False


def test_a_reference_of_another_batch_is_copied_where_it_is_recorded(
    machine: Machine, clips: dict[str, Path], tmp_path: Path
) -> None:
    project(machine)
    card = put(clips, tmp_path / "card/DCIM", {"a.mp4": "one"})
    configure(tmp_path, f'[volumes]\ncard = "{card.parent}"\n')
    ingest(machine, card, "--reference", "card")

    document = ingest(machine, card, "--batch", "otra")

    (asset,) = inventory(machine, "dcim")["assets"]
    assert asset["storage"] == "copied"
    assert inventory(machine, "dcim")["revision"] == 2
    assert_copies_are_whole(machine, "dcim")
    assert document["data"]["copied_bytes"] > 0
    assert_kept(document, card)
    assert ingest(machine, card, "--batch", "otra")["data"]["changed"] is False


@pytest.mark.parametrize("damage", ["deleted", "corrupt"])
@pytest.mark.parametrize("batch", ["viaje", "otra"])
def test_a_lost_copy_is_told_and_made_again(
    machine: Machine, source: Path, clips: dict[str, Path], damage: str, batch: str
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    first = ingest(machine, source)["data"]["assets"][0]
    copy = library(machine) / "raw/viaje/a.mp4"
    copy.chmod(0o644)
    if damage == "deleted":
        copy.unlink()
    else:
        overwrite(copy)

    document = ingest(machine, source, "--batch", batch)

    assert codes(document) == ["COPY_MISSING"]
    assert document["data"]["copied_bytes"] == (source / "a.mp4").stat().st_size
    (asset,) = inventory(machine)["assets"]
    assert asset["asset_id"] == first["asset_id"]
    stored = "a.mp4" if damage == "deleted" else "a~2.mp4"
    assert asset["files"][0].get("stored_as", "a.mp4") == stored
    assert_copies_are_whole(machine)
    assert_kept(document, source)


def test_a_clip_with_no_copy_that_cannot_be_made_again_is_listed(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    ingest(machine, source)
    (library(machine) / "raw/viaje/a.mp4").unlink()
    failing_at(monkeypatch, "write_all", 1, full)

    document = ingest(machine, source, "--batch", "otra")

    assert reasons(document["data"]) == {"a.mp4": "no_space"}
    assert document["data"]["without_copy"] == ["a.mp4"]
    assert codes(document) == ["COPY_MISSING", "CLIPS_NOT_INGESTED"]


@pytest.mark.parametrize(
    "reason",
    ["timeout", "not_downloaded", "unsupported_name", "too_deep", "no_video", "link", "video_360",
     "a_reason_of_tomorrow"],
)  # fmt: skip
def test_whatever_may_be_a_clip_and_has_no_copy_is_told(
    machine: Machine,
    source: Path,
    clips: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one", "f.JPG": "two"})
    real = OpenFolder.walk

    def walk(folder: OpenFolder) -> Any:
        yield from real(folder)
        yield LeftOut("b.mp4", reason)

    monkeypatch.setattr(OpenFolder, "walk", walk)

    document = ingest(machine, source)

    assert document["data"]["complete"] is False
    assert document["data"]["without_copy"] == ["b.mp4"]
    assert codes(document) == ["CLIPS_NOT_INGESTED"]
    capsys.readouterr()
    assert execute(create_app(), (*args(source), "--human")) == 0
    said = capsys.readouterr().out
    assert "NO BORRES EL ORIGEN" in said and "sin copia: b.mp4" in said


def test_what_is_no_clip_does_not_make_the_ingest_incomplete(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    for name in ("f.JPG", "a.LRV", "a.THM", "a.WAV", "._a.mp4"):
        (source / name).write_bytes(b"x")

    assert_kept(ingest(machine, source), source)


@pytest.mark.parametrize("recorded_before", [False, True])
def test_a_hard_link_to_the_source_is_never_taken_as_a_copy_nor_touched(
    machine: Machine, source: Path, clips: dict[str, Path], recorded_before: bool
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    link = library(machine) / "raw/viaje/a.mp4"
    if recorded_before:
        ingest(machine, source)
        link.unlink()
    link.parent.mkdir(parents=True, exist_ok=True)
    os.link(source / "a.mp4", link)

    document = ingest(machine, source)  # `untouched` compares mode and ctime of the source

    assert "DESTINATION_SHARED" in codes(document)
    assert document["data"]["assets"][0]["files"][0]["stored_as"] == "a~2.mp4"
    assert_copies_are_whole(machine)
    assert_kept(document, source)


def test_a_file_of_the_source_is_shared_even_with_one_name(tmp_path: Path) -> None:
    raw_folder = tmp_path.resolve() / "library/raw/b"
    raw_folder.mkdir(parents=True)
    (raw_folder / "a").write_bytes(b"x")
    status = (raw_folder / "a").stat()
    files = library_files.LibraryFiles(tmp_path.resolve() / "library")

    assert files.shared("b/a", {(status.st_dev, status.st_ino)})
    assert not files.shared("b/a", set())


def stranger_like(source: Path) -> bytes:
    content = source.read_bytes()
    return content[:-1] + bytes([content[-1] ^ 1])


def test_a_stranger_of_the_same_size_is_not_adopted(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    stranger = library(machine) / "raw/viaje/a.mp4"
    stranger.parent.mkdir(parents=True)
    stranger.write_bytes(stranger_like(source / "a.mp4"))

    data = ingest(machine, source)["data"]

    assert data["assets"][0]["files"][0]["stored_as"] == "a~2.mp4"
    assert_copies_are_whole(machine)


def test_a_stranger_that_takes_the_name_meanwhile_is_not_adopted(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})

    def meanwhile(real: Any, handle: int, content: bytes) -> None:
        real(handle, content)
        (library(machine) / "raw/viaje/a.mp4").write_bytes(stranger_like(source / "a.mp4"))

    failing_at(monkeypatch, "write_all", 1, meanwhile)

    data = ingest(machine, source)["data"]

    assert data["assets"][0]["files"][0]["stored_as"] == "a~2.mp4"
    assert_copies_are_whole(machine)


@pytest.mark.parametrize("reference", [False, True])
@pytest.mark.parametrize("late", ["GX010042.MP4", "GX020042.MP4"])
def test_a_chapter_read_later_completes_its_asset(
    machine: Machine,
    clips: dict[str, Path],
    tmp_path: Path,
    late: str,
    reference: bool,
) -> None:
    project(machine)
    source = put(clips, tmp_path / "vol/viaje", {"GX010042.MP4": "one", "GX020042.MP4": "one"})
    shutil.copyfile(clips["two"], source / "GX020042.MP4")
    configure(tmp_path, f'[volumes]\nvol = "{source.parent}"\n')
    extra = ("--reference", "vol") if reference else ()
    content = (source / late).read_bytes()
    (source / late).write_bytes(b"unreadable for now")
    (first,) = ingest(machine, source, *extra)["data"]["assets"]
    (source / late).write_bytes(content)

    data = ingest(machine, source, *extra)["data"]

    (asset,) = data["assets"]
    assert asset["asset_id"] == first["asset_id"]
    assert [Path(f["path"]).name for f in asset["files"]] == ["GX010042.MP4", "GX020042.MP4"]
    assert not any("stored_as" in f for f in asset["files"])
    if not reference:
        assert raw(machine) == ["viaje/GX010042.MP4", "viaje/GX020042.MP4"]
        assert_copies_are_whole(machine)
        assert (data["complete"], data["copied_bytes"]) == (True, len(content))

    # A chapter that cannot be read any more takes nothing twice.
    (source / late).write_bytes(b"unreadable again")
    again = ingest(machine, source, *extra)["data"]
    assert again["assets"] == [asset]
    assert again["copied_bytes"] == 0


def test_a_copy_that_cannot_be_protected_is_tried_and_told_every_time(
    machine: Machine, source: Path, clips: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    with monkeypatch.context() as patch:
        patch.setattr(os, "fchmod", denied)
        for _ in range(2):
            assert codes(ingest(machine, source)) == ["COPY_NOT_PROTECTED"]

    assert codes(ingest(machine, source)) == []
    assert not (library(machine) / "raw/viaje/a.mp4").stat().st_mode & 0o222


def test_a_copy_left_unrecorded_does_not_make_a_reference_a_copy(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"a.mp4": "one"})
    configure(source.parent.parent, f'[volumes]\ncard = "{source}"\n')
    ingest(machine, source, "--reference", "card")
    put(clips, library(machine) / "raw/viaje", {"a.mp4": "one"})

    document = ingest(machine, source)

    (asset,) = inventory(machine)["assets"]
    assert (asset["storage"], document["data"]["copied_bytes"]) == ("copied", 0)
    assert_kept(document, source)


def test_a_partial_asset_that_lost_its_copy_is_told(
    machine: Machine, source: Path, clips: dict[str, Path]
) -> None:
    project(machine)
    put(clips, source, {"GX010042.MP4": "one"})
    (source / "GX020042.MP4").write_bytes(b"unreadable for now")
    ingest(machine, source)
    (library(machine) / "raw/viaje/GX010042.MP4").unlink()
    shutil.copyfile(clips["two"], source / "GX020042.MP4")

    document = ingest(machine, source)

    assert codes(document) == ["COPY_MISSING"]
    assert_copies_are_whole(machine)
    assert_kept(document, source)
