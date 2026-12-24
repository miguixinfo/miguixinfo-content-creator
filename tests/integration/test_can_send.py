"""INV-8 and INV-8.1: what `mcc.workspace.api` answers about sending."""

import os
from pathlib import Path

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import FileManifests
from mcc.workspace.api import SendBlock, can_send
from mcc.workspace.domain.project import NewProject, project_document


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "store"
    folder.mkdir()
    for name in [n for n in os.environ if n.startswith(("MCC_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(folder))
    return folder.resolve()


def project(store: Path, status: str) -> None:
    document = project_document(NewProject("uno", "Uno", "generated", None, "es-ES"))
    FileManifests(str(store)).project("uno").write("project.yaml", document | {"status": status})


@pytest.mark.parametrize(
    ("status", "block"),
    [
        ("active", None),
        ("paused", SendBlock.PROJECT_PAUSED),
        ("archived", SendBlock.PROJECT_ARCHIVED),
    ],
)
def test_only_an_active_project_can_send(store: Path, status: str, block: SendBlock | None) -> None:
    project(store, status)

    answer = can_send("uno")

    assert (answer.allowed, answer.block) == (block is None, block)


@pytest.mark.parametrize(
    "make",
    [Path.touch, Path.mkdir, lambda path: path.symlink_to("nowhere")],
    ids=["file", "folder", "broken link"],
)
def test_the_pause_file_stops_an_active_project(store: Path, make: object) -> None:
    project(store, "active")
    assert callable(make)
    make(store / "PAUSE")

    answer = can_send("uno")

    assert (answer.allowed, answer.block) == (False, SendBlock.STORE_PAUSED)


@pytest.mark.parametrize(
    ("project_id", "code"), [("nada", "PROJECT_NOT_FOUND"), ("../x", "INVALID_IDENTIFIER")]
)
def test_what_is_not_a_project_gets_no_permission(store: Path, project_id: str, code: str) -> None:
    with pytest.raises(CommandError) as raised:
        can_send(project_id)

    assert raised.value.code == code
