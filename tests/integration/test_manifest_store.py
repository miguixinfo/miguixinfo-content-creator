"""E02-REQ-07 and E02-REQ-09.2: how a manifest is written."""

import errno
import hashlib
import os
import signal
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import Disk, FileManifests
from mcc.workspace.domain.project import NewProject, project_document, store_document

NAME = "project.yaml"
# Writes a new name and dies right before the file would be replaced.
KILLED_WRITER = """
import os, signal, sys
from mcc.workspace.adapters.outbound.manifests import FileManifests

folder = FileManifests(sys.argv[1]).project("uno")
document = dict(folder.read("project.yaml"), name="Nuevo")
os.replace = lambda *args: os.kill(os.getpid(), signal.SIGKILL)
folder.write("project.yaml", document)
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "store"
    folder.mkdir()
    return folder.resolve()


def document() -> dict[str, Any]:
    return project_document(NewProject("uno", "Uno", "generated", None, "es-ES"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_process_killed_before_replacing_keeps_the_previous_manifest(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    folder.write(NAME, document())
    target = root / "projects" / "uno" / NAME
    before = digest(target)

    killed = subprocess.run([sys.executable, "-c", KILLED_WRITER, str(root)], timeout=60)

    assert killed.returncode == -signal.SIGKILL
    assert digest(target) == before
    assert folder.read(NAME) == document()
    assert len(list(target.parent.glob("*.tmp"))) == 1
    # What was left behind does not get in the way of the next write.
    folder.write(NAME, document() | {"name": "Otro"})
    assert folder.read(NAME) == document() | {"name": "Otro"}


def test_a_document_that_is_not_valid_never_replaces_the_manifest(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    folder.write(NAME, document())
    target = root / "projects" / "uno" / NAME
    before = digest(target)

    with pytest.raises(CommandError) as raised:
        folder.write(NAME, document() | {"kind": "podcast"})

    assert raised.value.code == "MANIFEST_INVALID"
    assert raised.value.details["field"] == "kind"
    assert digest(target) == before
    assert [path.name for path in target.parent.iterdir()] == [NAME]


class FailingFolderSync(Disk):
    def __init__(self, error: int) -> None:
        self.error = error

    def sync(self, handle: int) -> None:
        if stat.S_ISDIR(os.fstat(handle).st_mode):
            raise OSError(self.error, "no")
        super().sync(handle)


def test_unknown_fields_survive_a_rewrite(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    folder.write(NAME, document())
    target = root / "projects" / "uno" / NAME
    added = "mine:\n  note: hecho a mano, sí\n  at: 2026-12-24T10:00:00Z\n"
    target.write_text(
        target.read_text(encoding="utf-8").replace("sync:\n", "sync:\n  extra: 1\n") + added,
        encoding="utf-8",
    )
    read = folder.read(NAME)
    assert read is not None

    folder.write(NAME, dict(read, name="Cambiado"))

    rewritten = folder.read(NAME)
    assert rewritten is not None
    assert rewritten["name"] == "Cambiado"
    assert rewritten["mine"] == {"note": "hecho a mano, sí", "at": "2026-12-24T10:00:00Z"}
    assert rewritten["sync"]["extra"] == 1
    assert "sí" in target.read_text(encoding="utf-8")


def test_a_rewrite_keeps_the_permissions_of_the_file(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    folder.write(NAME, document())
    target = root / "projects" / "uno" / NAME
    assert target.stat().st_mode & 0o777 == 0o644
    target.chmod(0o640)

    folder.write(NAME, document())

    assert target.stat().st_mode & 0o777 == 0o640


# Controls, line breaks, byte order marks and what YAML could take for something else.
AWKWARD = [chr(code) for code in range(0xA1)] + [
    *("\u00ad", "\u2028", "\u2029", "\u200b", "\ufeff", "\ufffd", "\ufffe", "\uffff"),
    *("\U0001f600", "\U000e0001", "\U0010ffff", "\r\n", "\n\n", "  ", ": ", " #", "\\"),
    *("'", '"', "- ", "---", "...", "<<", "=", "null", "yes", "0x1", "1:30", "2026-12-24"),
]


def test_every_text_is_read_back_exactly(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    long = "palabra " * 30
    values = [
        text
        for char in AWKWARD
        for text in (char, f"a{char}b", f"{char}a", f"a{char}", f"{long}{char} {char}{long}")
    ]
    extra = {"values": values, "keys": {value: value for value in values}}

    folder.write(NAME, document() | extra)

    assert folder.read(NAME) == document() | extra
    # And once more, from what was read.
    folder.write(NAME, document() | extra)
    assert folder.read(NAME) == document() | extra


def test_a_document_that_would_change_on_the_way_is_not_written(root: Path) -> None:
    store = FileManifests(str(root)).root()
    identity = store_document("sto_1", "2026-12-24T10:00:00+00:00")
    store.write("store.json", identity)
    before = digest(root / "store.json")

    with pytest.raises(CommandError) as raised:
        store.write("store.json", identity | {"mine": {1: "a"}})

    assert raised.value.code == "MANIFEST_INVALID"
    assert digest(root / "store.json") == before
    assert [path.name for path in root.iterdir()] == ["store.json"]


@pytest.mark.parametrize(
    "extra", [{"kind": "podcast"}, {"mine": "x" * 1_048_576}], ids=["invalid", "too big"]
)
def test_a_rejected_first_write_creates_nothing(root: Path, extra: dict[str, str]) -> None:
    folder = FileManifests(str(root)).project("uno")

    with pytest.raises(CommandError) as raised:
        folder.write(NAME, document() | extra)

    assert raised.value.code == "MANIFEST_INVALID"
    assert list(root.iterdir()) == []


class RecordingDisk(Disk):
    def __init__(self) -> None:
        self.events: list[tuple[str, int]] = []

    def sync(self, handle: int) -> None:
        status = os.fstat(handle)
        kind = "folder" if stat.S_ISDIR(status.st_mode) else "file"
        self.events.append((f"sync {kind}", status.st_ino))
        super().sync(handle)

    def replace(self, source: Path, target: Path) -> None:
        self.events.append(("replace", source.stat().st_ino))
        super().replace(source, target)


def test_the_file_is_synced_before_replacing_and_its_folder_after(root: Path) -> None:
    disk = RecordingDisk()

    FileManifests(str(root), disk).project("uno").write(NAME, document())

    folder = root / "projects" / "uno"
    written = (folder / NAME).stat().st_ino
    assert disk.events == [
        ("sync file", written),
        ("replace", written),
        ("sync folder", folder.stat().st_ino),
    ]


@pytest.mark.parametrize(("error", "synced"), [(errno.EINVAL, True), (errno.EIO, False)])
def test_a_folder_that_cannot_be_synced_does_not_undo_the_write(
    root: Path, error: int, synced: bool
) -> None:
    folder = FileManifests(str(root), FailingFolderSync(error)).project("uno")

    created = folder.create(NAME, document())
    snapshot = folder.load(NAME)
    assert snapshot is not None
    replaced = folder.replace(NAME, document() | {"name": "Otro"}, snapshot.fingerprint)

    # The file is already in place: it is reported as written, and whether it was synced.
    assert (created.changed, created.synced) == (True, synced)
    assert (replaced.changed, replaced.synced) == (True, synced)
    assert folder.read(NAME) == document() | {"name": "Otro"}


class ChangingDisk(Disk):
    """Someone else writes the manifest while the temporary file is being written."""

    def __init__(self, target: Path, content: str) -> None:
        self.target, self.content = target, content

    def sync(self, handle: int) -> None:
        if stat.S_ISREG(os.fstat(handle).st_mode):
            self.target.parent.mkdir(parents=True, exist_ok=True)
            self.target.write_text(self.content, encoding="utf-8")
        super().sync(handle)


@pytest.mark.parametrize("order", ["replace", "create"])
def test_a_change_made_while_the_temporary_file_is_written_is_seen(root: Path, order: str) -> None:
    target = root / "projects" / "uno" / NAME
    folder = FileManifests(str(root), ChangingDisk(target, "ajeno")).project("uno")

    with pytest.raises(CommandError) as raised:
        if order == "create":
            folder.create(NAME, document())
        else:
            FileManifests(str(root)).project("uno").create(NAME, document())
            snapshot = folder.load(NAME)
            assert snapshot is not None
            folder.replace(NAME, document() | {"name": "Mío"}, snapshot.fingerprint)

    assert raised.value.code == "REVISION_CONFLICT"
    assert target.read_text(encoding="utf-8") == "ajeno"
    assert [path.name for path in target.parent.iterdir()] == [NAME]


def test_creating_what_is_already_there_word_for_word_changes_nothing(root: Path) -> None:
    folder = FileManifests(str(root)).project("uno")
    folder.create(NAME, document())
    target = root / "projects" / "uno" / NAME
    before = target.stat().st_ino

    again = folder.create(NAME, document())

    assert again.changed is False
    assert target.stat().st_ino == before


def test_a_pause_file_that_cannot_be_looked_at_pauses(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.write_text("")

    assert FileManifests(str(store)).paused() is True


@pytest.mark.parametrize(
    ("name", "text", "key"),
    [
        ("project.yaml", "status: paused\nstatus: active\n", "status"),
        ("project.yaml", "status: paused\n'status': active\n", "status"),
        ("project.yaml", "sync:\n  remote: a\n  remote: b\n", "remote"),
        ("store.json", '{"revision": 1, "revision": 2}', "revision"),
    ],
)
def test_a_repeated_key_is_not_a_manifest(root: Path, name: str, text: str, key: str) -> None:
    (root / name).write_text(text, encoding="utf-8")

    with pytest.raises(CommandError) as raised:
        FileManifests(str(root)).root().read(name)

    assert raised.value.code == "MANIFEST_INVALID"
    assert raised.value.details == {"path": str(root / name), "field": key}
    assert name in raised.value.message and f"`{key}`" in raised.value.message
