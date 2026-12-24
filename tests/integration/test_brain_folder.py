"""INV-13.1: the text documents of each scope, and nothing outside its folder."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import Disk, TextFolder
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
    assert code_of(lambda: folder.read("voice.md")) == "CARD_INVALID"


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


def test_the_notes_of_the_folder_are_not_cards(box: Sandbox) -> None:
    folder = repository_brain(str(box.repo))
    for name in ("AGENTS.md", "INDEX.md", "a.md"):
        (box.repo / "brain" / name).write_text("x", encoding="utf-8")

    assert folder.names("") == ["a.md"]


class SpyLocks:
    def __init__(self) -> None:
        self.held: list[str] = []
        self.taken: list[str] = []

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        self.held.append(key)
        self.taken.append(key)
        try:
            yield
        finally:
            self.held.remove(key)


@dataclass
class HookDisk(Disk):
    on_sync: Callable[[], None] = lambda: None
    on_replace: Callable[[], None] = lambda: None

    def sync(self, handle: int) -> None:
        hook, self.on_sync = self.on_sync, lambda: None
        hook()
        super().sync(handle)

    def replace(self, source: Path, target: Path) -> None:
        self.on_replace()
        super().replace(source, target)


def test_a_document_is_swapped_in_while_its_turn_is_held(tmp_path: Path) -> None:
    folder = tmp_path.resolve()
    locks = SpyLocks()
    held: list[list[str]] = []
    disk = HookDisk(on_replace=lambda: held.append(list(locks.held)))

    TextFolder(folder, locks, disk=disk).write("a.md", b"one", None)

    assert held == [[str(folder / "a.md")]]
    assert (locks.held, locks.taken) == ([], [str(folder / "a.md")])


@pytest.mark.parametrize("previous", [None, b"old"], ids=["new", "replaced"])
def test_who_writes_just_before_the_swap_is_not_overwritten(
    tmp_path: Path, previous: bytes | None
) -> None:
    folder = tmp_path.resolve()
    target = folder / "a.md"
    if previous is not None:
        target.write_bytes(previous)

    def other_writer() -> None:
        target.write_bytes(b"theirs")

    disk = HookDisk(on_sync=other_writer)
    store = TextFolder(folder, SpyLocks(), disk=disk)

    assert code_of(lambda: store.write("a.md", b"mine", previous)) == "REVISION_CONFLICT"
    assert target.read_bytes() == b"theirs"
    assert [path.name for path in folder.iterdir()] == ["a.md"]


def test_folders_and_links_that_are_not_markdown_names_are_listed_apart(box: Sandbox) -> None:
    folder = brain_folder("viajes", writes=True)
    folder.write("tools/sub/a.md", b"x", None)
    folder.write("tools/B.MD", b"x", None)
    (box.brain("viajes") / "tools" / "dir.md").mkdir()
    (box.brain("viajes") / "tools" / "nota.txt").write_text("x", encoding="utf-8")
    (box.brain("viajes") / "enlace").symlink_to(box.brain("astro"))

    assert folder.names("tools") == ["tools/B.MD", "tools/dir.md"]
    assert folder.others("tools") == ["tools/sub"]
    assert folder.others("") == ["enlace", "tools"]
    assert folder.others("niches") == []


@pytest.mark.parametrize("order", ["names", "others", "read"])
def test_a_permission_error_asks_for_the_permissions(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch, order: str
) -> None:
    folder = brain_folder("viajes", writes=True)
    folder.write("tools/a.md", b"x", None)

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError("denied")

    # Injected: the mode does not stop root.
    if order == "read":
        monkeypatch.setattr("mcc.workspace.adapters.outbound.manifests._content", denied)
    else:
        monkeypatch.setattr(Path, "iterdir", denied)

    with pytest.raises(CommandError) as failure:
        getattr(folder, order)("tools/a.md" if order == "read" else "tools")

    assert failure.value.code == "CARD_INVALID"
    assert "Revisa los permisos" in failure.value.hint
