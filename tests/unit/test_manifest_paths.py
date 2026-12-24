"""INV-13 and INV-13.1: a `ManifestStore` never leaves the project it was opened for."""

from pathlib import Path

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import FileManifests
from mcc.workspace.domain.project import NewProject, project_document

DOCUMENT = project_document(NewProject("uno", "Uno", "generated", None, "es-ES"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    store = tmp_path / "store"
    for name in ("projects/uno", "projects/dos"):
        (store / name).mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    return store.resolve()


def files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.rglob("*") if not path.is_dir())


def assert_rejected(root: Path, name: str, project_id: str = "uno") -> None:
    before = files(root.parent)

    for action in ("write", "read"):
        with pytest.raises(CommandError) as raised:
            folder = FileManifests(str(root)).project(project_id)
            if action == "write":
                folder.write(name, DOCUMENT)
            else:
                folder.read(name)
        assert raised.value.code == "PATH_OUTSIDE_PROJECT"
    assert files(root.parent) == before


@pytest.mark.parametrize(
    "name",
    ["../dos/project.yaml", "a/../../dos/project.yaml", "../project.yaml", "..", "", ".", "a\0b"],
)
def test_dot_dot_and_empty_names(root: Path, name: str) -> None:
    assert_rejected(root, name)


def test_an_absolute_path(root: Path) -> None:
    assert_rejected(root, str(root / "projects" / "uno" / "project.yaml"))


def test_a_link_to_the_outside(root: Path) -> None:
    (root / "projects" / "uno" / "away").symlink_to(root.parent / "outside")

    assert_rejected(root, "away/project.yaml")


def test_a_linked_file_that_points_outside(root: Path) -> None:
    (root / "projects" / "uno" / "project.yaml").symlink_to(root.parent / "outside" / "x.yaml")

    assert_rejected(root, "project.yaml")


def test_a_project_folder_that_is_a_link(root: Path) -> None:
    (root / "projects" / "tres").symlink_to(root / "projects" / "dos")

    assert_rejected(root, "project.yaml", "tres")


@pytest.mark.parametrize("project_id", ["..", ".", "", "uno/../dos", "/tmp"])
def test_a_project_identifier_that_is_not_one_folder(root: Path, project_id: str) -> None:
    with pytest.raises(CommandError) as raised:
        FileManifests(str(root)).project(project_id)

    assert raised.value.code == "PATH_OUTSIDE_PROJECT"
