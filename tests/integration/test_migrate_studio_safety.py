"""`migrate studio` against cuts, simultaneous runs and bad input (INV-2, INV-4, INV-7)."""

import json
import multiprocessing
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcc.migration.adapters.outbound.legacy_folder import LegacyFolder
from mcc.migration.adapters.outbound.store import WorkspaceStore
from mcc.migration.application.source import Unreadable
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound import additions
from mcc.workspace.adapters.outbound.additions import FileAdditions
from mcc.workspace.domain.adoption import with_publication
from tests.integration import test_migrate_studio as studio
from tests.support import legacy as old
from tests.support import studio_legacy as new
from tests.support.elevenlabs import body

Machine = studio.Machine
machine = studio.machine
today = studio.today
source = studio.source
PROJECT = studio.PROJECT
run, lines, command, videos, folder = (
    studio.run,
    studio.lines,
    studio.command,
    studio.videos,
    studio.folder,
)
everything = studio.everything
ROOT = new.ROOT

SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4

# Run in a process of its own, with no hard links, and killed at one point of the write.
CUT = """
import os, signal, sys
from pathlib import Path
from mcc.workspace.adapters.outbound.additions import FileAdditions

root, point = sys.argv[1], sys.argv[2]

def refuse(*args):
    raise OSError("no hard links")

def die():
    os.kill(os.getpid(), signal.SIGKILL)

os.link = refuse
real, opened = os.fdopen, []

def fdopen(handle, mode="r", *args, **kwargs):
    file = real(handle, mode, *args, **kwargs)
    if "w" not in mode:
        return file
    opened.append(file)
    if point != "write-%d" % len(opened):
        return file
    write = file.write

    def half(content):
        write(content[: len(content) // 2])
        file.flush()
        die()

    file.write = half
    return file

os.fdopen = fdopen
if point == "publish":
    Path.replace = lambda self, target: die()
FileAdditions().add(root, "a/b.json", b"whole content")
"""


@pytest.mark.parametrize("point", ["write-1", "write-2", "publish"])
def test_a_cut_without_hard_links_never_leaves_a_short_file(tmp_path: Path, point: str) -> None:
    done = subprocess.run(
        [sys.executable, "-c", CUT, str(tmp_path), point], check=False, timeout=60
    )
    target = tmp_path / "a/b.json"

    # There is one write only: a second one would be a write over the target itself.
    assert done.returncode == (0 if point == "write-2" else -signal.SIGKILL)
    assert not target.exists() or target.read_bytes() == b"whole content"
    found = FileAdditions().add(str(tmp_path), "a/b.json", b"whole content")
    assert found.outcome == ("identical" if point == "write-2" else "copied")
    assert target.read_bytes() == b"whole content"
    assert [p.name for p in target.parent.iterdir()] == ["b.json"]


def test_only_its_own_stale_temporaries_are_cleaned_and_no_link_is_followed(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside"
    outside.write_bytes(b"keep me")
    at = tmp_path / "a"
    at.mkdir()
    (at / ".mcc-add.old.json.x1").write_bytes(b"half")
    (at / ".mcc-add.link").symlink_to(outside)
    (at / ".other.tmp").write_bytes(b"not ours")

    FileAdditions().add(str(tmp_path), "a/b.json", b"one")

    assert outside.read_bytes() == b"keep me"
    assert sorted(p.name for p in at.iterdir()) == [".mcc-add.link", ".other.tmp", "b.json"]


def _order(args: tuple[str, ...], m: Machine, said: Any) -> None:
    exit_code, document = m.run(*args)
    said.put((exit_code, document))


def test_three_first_imports_at_once_all_end_well(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = multiprocessing.get_context("fork")
    together, said = context.Barrier(3), context.Queue()
    real = WorkspaceStore.videos

    def seen(self: WorkspaceStore, project_id: str, writes: bool) -> Any:
        found = real(self, project_id, writes)
        # All three have looked before any of them writes.
        together.wait(timeout=60)
        return found

    monkeypatch.setattr(WorkspaceStore, "videos", seen)
    orders = [context.Process(target=_order, args=(command(source), machine, said)) for _ in "abc"]
    for order in orders:
        order.start()
    results = [said.get(timeout=120) for _ in orders]
    for order in orders:
        order.join(timeout=60)
    monkeypatch.setattr(WorkspaceStore, "videos", real)

    assert [code for code, _ in results] == [0, 0, 0], results
    documents = [document for _, document in results]
    assert all(d["data"]["failures"] == 0 for d in documents)
    assert all(d["data"]["summary"]["conflict"] == 0 for d in documents)
    created = [v for d in documents for v in d["data"]["videos"] if v["outcome"] == "created"]
    assert len(created) == 3  # 2, 21 and the long one, each said as made once
    assert len(list(machine.folder(PROJECT).glob("videos/*-miraras-*/video.json"))) == 2
    assert not list(machine.store.rglob(".mcc-add.*"))
    assert run(machine, source)["data"]["changed"] is False


@pytest.mark.parametrize(
    ("stored", "seen", "after"),
    [
        ("unknown", "unknown", None),
        ("unknown", "none", None),
        ("unknown", "queued", None),
        ("unknown", "published", "published"),
        ("none", "unknown", "unknown"),
        ("published", "unknown", None),
        ("sent_unknown", "unknown", None),
    ],
)
def test_an_unknown_publication_has_its_place(stored: str, seen: str, after: str | None) -> None:
    found = with_publication({"publication": stored}, {"publication": seen})

    assert (None if found is None else found["publication"]) == after


@pytest.mark.parametrize(("stored", "seen"), [("gone", "none"), ("none", "gone")])
def test_a_publication_state_that_is_not_known_stops_the_write(stored: str, seen: str) -> None:
    with pytest.raises(CommandError) as refused:
        with_publication({"publication": stored}, {"publication": seen})

    assert refused.value.code == "MANIFEST_INVALID"


def test_a_new_video_does_not_say_it_never_went_out(machine: Machine, source: Path) -> None:
    report = run(machine, source)

    manifest = json.loads((folder(machine, report, "2") / "video.json").read_text())

    # INV-7.
    assert manifest["legacy"] == {"source": "estudio/videos/2.json", "publication": "unknown"}


def test_a_credential_behind_an_escape_is_left_out(machine: Machine, source: Path) -> None:
    hidden = "".join(f"\\u{ord(c):04x}" for c in SECRET)
    text = json.dumps(new.SCRIPTS["12"] | {"titulo": "HERE"}).replace("HERE", hidden)
    old.write(source, "videos/12.json", text)

    report = run(machine, source)

    assert lines(report)["videos/12.json"]["reason"] == "secret_like_value"
    assert SECRET not in json.dumps(report) + everything(machine.store, machine.state)


def test_a_credential_in_the_text_of_a_voice_is_left_out(machine: Machine, source: Path) -> None:
    name = "tony-1111111111111111.json"
    old.write(source, f"cache-voz/{name}", body(f"La clave es {SECRET}."))

    report = run(machine, source)

    assert lines(report)[f"cache-voz/{name}"]["reason"] == "secret_like_value"
    assert not (machine.store / "shared/voice-cache" / name).exists()


def test_a_credential_in_a_file_name_is_never_said(machine: Machine, source: Path) -> None:
    old.write(source, f"{SECRET}.txt", "x")
    old.write(source, f"{SECRET}/dentro.txt", "x")

    report = run(machine, source)

    assert SECRET not in json.dumps(report) + everything(machine.store, machine.state)
    reasons = {e["reason"] for s, e in lines(report).items() if "#" in s}
    assert reasons == {"secret_like_name", "unknown_folder"}


@pytest.mark.parametrize("variable", ["MCC_STATE_DIR", "MCC_CACHE_DIR", "MCC_SCRATCH_DIR"])
def test_a_work_folder_inside_the_source_is_refused(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    monkeypatch.setenv(variable, str(source / "trabajo"))

    exit_code, document = machine.run(*command(source))

    assert (exit_code, document["error"]["code"]) == (3, "SOURCE_OVERLAPS_STORE")
    assert document["error"]["details"]["reason"] == "work_folder_inside_source"
    assert not (source / "trabajo").exists()


def test_what_cannot_be_read_is_named_and_the_rest_comes_in(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old.write(source, "videos/40.json", b"{" + b" " * (256 * 1024) + b"}")
    old.write(source, "videos/41.json", b"\xff\xfe")
    old.write(source, "videos/42.json", '{"titulo": "Raro \\ud800", "parrafos": ["Uno."]}')
    old.write(source, "videos/43.json", '{"titulo": "Raro", "parrafos": ["Uno."], "\\ud800": 1}')
    os.mkfifo(source / "videos/44.json")
    (source / "videos/45.json").symlink_to(source / "nada")
    old.write(source, "videos/46.json", "{}")
    real = LegacyFolder.content

    def broken(self: LegacyFolder, path: str, limit: int) -> bytes | None:
        if path == "videos/46.json":
            raise Unreadable("unreadable")
        return real(self, path, limit)

    monkeypatch.setattr(LegacyFolder, "content", broken)

    report = run(machine, source)

    found = lines(report)
    assert {n: found[f"videos/{n}.json"]["reason"] for n in range(40, 47)} == {
        40: "too_large",
        41: "not_utf8",
        42: "invalid_script",
        43: "invalid_script",
        44: "not_a_file",
        45: "broken_link",
        46: "unreadable",
    }
    assert found["videos/10.json"]["outcome"] == "copied"


def test_a_folder_that_cannot_be_listed_is_named(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = LegacyFolder.entries

    def broken(self: LegacyFolder, path: str) -> list[tuple[str, str]]:
        if path == "assets":
            raise Unreadable("unreadable")
        return real(self, path)

    monkeypatch.setattr(LegacyFolder, "entries", broken)

    assert lines(run(machine, source))["assets/"]["reason"] == "unreadable"


def test_a_write_that_fails_is_counted_and_said(
    machine: Machine, source: Path, tmp_path: Path
) -> None:
    (tmp_path / "elsewhere").mkdir()
    assets = machine.folder(PROJECT) / "library/assets"
    assets.parent.mkdir(exist_ok=True)
    assets.symlink_to(tmp_path / "elsewhere")

    report = run(machine, source)

    assert lines(report)["assets/f.woff2"]["reason"] == "PATH_OUTSIDE_PROJECT"
    assert report["data"]["failures"] == 1
    assert [w["code"] for w in report["warnings"]].count("IMPORT_INCOMPLETE") == 1


def test_a_video_that_cannot_be_made_is_counted(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object) -> None:
        raise CommandError("WRITE_LOCKED", "ocupado", "espera")

    monkeypatch.setattr(WorkspaceStore, "video", refuse)

    report = run(machine, source)

    assert report["data"]["failures"] == 3
    assert lines(report)["videos/2.json"]["reason"] == "WRITE_LOCKED"


def test_what_was_written_is_read_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def garbled(target: Path, content: bytes) -> bool:
        target.write_bytes(content[:-1])
        return True

    monkeypatch.setattr(additions, "_create", garbled)

    with pytest.raises(CommandError) as refused:
        FileAdditions().add(str(tmp_path), "b.json", b"one")

    assert refused.value.code == "CONTENT_ROOT_NOT_WRITABLE"


def test_a_disk_that_fails_is_said_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(handle: int) -> None:
        raise OSError("full")

    monkeypatch.setattr(os, "fsync", full)

    with pytest.raises(CommandError) as refused:
        FileAdditions().add(str(tmp_path), "b.json", b"one")

    assert refused.value.code == "CONTENT_ROOT_NOT_WRITABLE"
    assert list(tmp_path.iterdir()) == []
