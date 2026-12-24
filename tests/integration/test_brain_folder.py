"""INV-13.1: the text documents of each scope, and nothing outside its folder."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.api import TextStore, brain_folder, repository_brain
from tests.support.brain import Sandbox, sandbox, snapshot


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    return sandbox(tmp_path, monkeypatch, capsys)


def code_of(order: Callable[[], object]) -> str:
    with pytest.raises(CommandError) as failure:
        order()
    return failure.value.code


def test_documents_are_created_listed_and_replaced_only_as_expected(box: Sandbox) -> None:
    folder = brain_folder("viajes", writes=True)
    assert (folder.names("tools"), folder.read("tools/a.md")) == ([], None)

    assert folder.write("tools/a.md", b"one", None).changed
    assert not folder.write("tools/a.md", b"one", None).changed
    assert code_of(lambda: folder.write("tools/a.md", b"two", None)) == "REVISION_CONFLICT"
    assert code_of(lambda: folder.write("tools/a.md", b"two", b"old")) == "REVISION_CONFLICT"
    assert folder.read("tools/a.md") == b"one"
    assert folder.write("tools/a.md", b"two", b"one").changed
    assert code_of(lambda: folder.write("tools/b.md", b"x", b"gone")) == "REVISION_CONFLICT"

    assert folder.names("tools") == ["tools/a.md"]
    assert brain_folder("astro", writes=False).names("tools") == []
    assert [p.name for p in (box.brain("viajes") / "tools").iterdir()] == ["a.md"]


def test_the_project_must_exist_and_the_guard_goes_first(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert code_of(lambda: brain_folder("nadie", writes=True)) == "PROJECT_NOT_FOUND"
    assert code_of(lambda: brain_folder("..", writes=True)) == "INVALID_IDENTIFIER"

    monkeypatch.setenv("MCC_CONTENT_ROOT", str(box.repo))
    assert code_of(lambda: brain_folder("viajes", writes=True)) == "CONTENT_ROOT_IN_GIT"


def test_an_archived_project_says_so(box: Sandbox) -> None:
    assert not brain_folder("viajes", writes=False).archived
    assert box.run("project", "archive", "viajes")[0] == 0

    assert brain_folder("viajes", writes=False).archived


@pytest.mark.parametrize(
    ("link", "target", "name"),
    [
        ("tools/a.md", "astro/brain/tools/a.md", "tools/a.md"),
        ("tools/a.md", "viajes/brain/b.md", "tools/a.md"),
        ("tools", "astro/brain/tools", "tools/a.md"),
        ("", "astro/brain", "tools/a.md"),
        (None, None, "../../astro/brain/tools/a.md"),
        (None, None, "/etc/hostname"),
    ],
    ids=["other-project", "same-folder", "group", "brain", "dots", "absolute"],
)
def test_nothing_outside_the_folder_is_read_or_written(
    box: Sandbox, link: str | None, target: str | None, name: str
) -> None:
    brain_folder("astro", writes=True).write("tools/a.md", b"theirs", None)
    brain_folder("viajes", writes=True).write("b.md", b"mine", None)
    if link is not None and target is not None:
        path = box.brain("viajes") / link
        if not link:
            (box.brain("viajes") / "b.md").unlink()
            path.rmdir()
        path.parent.mkdir(exist_ok=True)
        path.symlink_to(box.store / "projects" / target)
    before = snapshot(box.store)

    folder = brain_folder("viajes", writes=True)
    assert code_of(lambda: folder.read(name)) == "PATH_OUTSIDE_PROJECT"
    assert code_of(lambda: folder.check(name)) == "PATH_OUTSIDE_PROJECT"
    assert code_of(lambda: folder.write(name, b"new", b"theirs")) == "PATH_OUTSIDE_PROJECT"
    if link in ("", "tools"):
        assert code_of(lambda: folder.names("tools")) == "PATH_OUTSIDE_PROJECT"
    assert snapshot(box.store) == before


def test_a_pipe_is_refused_without_waiting(box: Sandbox) -> None:
    (box.brain("viajes")).mkdir()
    os.mkfifo(box.brain("viajes") / "voice.md")

    folder = brain_folder("viajes", writes=False)
    assert code_of(lambda: folder.read("voice.md")) == "MANIFEST_INVALID"


def test_the_general_scope_is_brain_of_a_repository(box: Sandbox, tmp_path: Path) -> None:
    folder: TextStore = repository_brain(str(box.repo))
    assert folder.write("tools/a.md", b"one", None).changed
    assert (box.repo / "brain" / "tools" / "a.md").read_bytes() == b"one"
    assert not list(box.store.rglob("a.md"))

    loose = tmp_path / "loose"
    (loose / "brain").mkdir(parents=True)
    assert code_of(lambda: repository_brain(str(loose))) == "BRAIN_NOT_FOUND"
    (loose / ".git").mkdir()
    (loose / "brain").rmdir()
    assert code_of(lambda: repository_brain(str(loose))) == "BRAIN_NOT_FOUND"
    (loose / "brain").symlink_to(box.brain("astro"))
    assert code_of(lambda: repository_brain(str(loose))) == "PATH_OUTSIDE_PROJECT"
