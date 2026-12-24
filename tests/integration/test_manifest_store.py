"""E02-REQ-07 and E02-REQ-09.2: how a manifest is written."""

import hashlib
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import FileManifests
from mcc.workspace.domain.project import NewProject, project_document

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
