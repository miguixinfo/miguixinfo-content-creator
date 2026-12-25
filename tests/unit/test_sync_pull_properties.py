"""E06-REQ-03.6, 03.12 and INV-12: properties of `pull`, with the port over a folder."""

import hashlib
import os
import random
import shutil
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError, CommandResult
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application.pull import Hooks, PullOrder, pull
from mcc.storage.application.push import Order, push
from mcc.storage.application.status import RemoteFile, project_parts
from mcc.storage.domain.compare import Base, FileState

REMOTE = "mccdrive:contenido"
UNIT = "p"


class Cut(Exception):
    """The process stops here."""


class FolderCloud:
    """The port over a local folder. `tamper` changes what a download delivers."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.tamper: Callable[[bytes], bytes] = lambda content: content
        self.cut_after: int | None = None

    def check_type(self) -> None: ...

    def list_files(self, folder: str) -> tuple[RemoteFile, ...] | None:
        return self._list(folder, "**/*")

    def list_folder(self, folder: str) -> tuple[RemoteFile, ...] | None:
        return self._list(folder, "*")

    def _list(self, folder: str, pattern: str) -> tuple[RemoteFile, ...] | None:
        top = self.root / folder
        if not top.is_dir():
            return None
        return tuple(
            RemoteFile(
                file.relative_to(top).as_posix(),
                file.stat().st_size,
                hashlib.sha256(file.read_bytes()).hexdigest(),
            )
            for file in sorted(top.glob(pattern))
            if file.is_file()
        )

    def read(self, folder: str, path: str, count: int | None = None) -> Iterator[bytes]:
        yield (self.root / folder / path).read_bytes()[:count]

    def download(self, folder: str, path: str) -> Iterator[bytes]:
        if self.cut_after is not None:
            if not self.cut_after:
                self.cut_after = None
                yield b"half"
                raise Cut
            self.cut_after -= 1
        yield self.tamper((self.root / folder / path).read_bytes())

    def upload(self, source: str, folder: str, path: str, versions: str, *, replace: bool) -> None:
        target = self.root / folder / path
        if target.is_file():
            kept = self.root / versions / target.name
            kept.parent.mkdir(parents=True, exist_ok=True)
            target.rename(kept)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


class Machine:
    def __init__(self, store: Path, host: str, cloud: FolderCloud) -> None:
        store.mkdir(parents=True, exist_ok=True)
        self.store, self.host, self.cloud = store, host, cloud
        self.local = LocalTree(str(store))
        self.runs = 0

    def path(self, name: str) -> Path:
        return self.store / "projects" / UNIT / name

    def write(self, name: str, content: bytes) -> None:
        self.path(name).parent.mkdir(parents=True, exist_ok=True)
        self.path(name).write_bytes(content)

    def files(self) -> dict[str, bytes]:
        top = self.path("")
        return {
            f.relative_to(top).as_posix(): f.read_bytes() for f in top.rglob("*") if f.is_file()
        }

    def run_id(self) -> str:
        self.runs += 1
        return f"run-{self.host}-{self.runs}"

    def push(self) -> CommandResult:
        order = Order(UNIT, project_parts(UNIT), REMOTE, True, True, True, self.run_id())
        return push(order, self.cloud, self.local, nullcontext)

    def pull(self, execute: bool = True) -> CommandResult:
        order = PullOrder(
            UNIT, project_parts(UNIT), REMOTE, True, execute, self.host, self.run_id()
        )
        hooks = Hooks(
            lambda path: nullcontext(), lambda path, content: None, lambda: None, lambda paths: ()
        )
        return pull(order, self.cloud, self.local, hooks)


@pytest.fixture
def cloud(tmp_path: Path) -> FolderCloud:
    return FolderCloud(tmp_path / "cloud")


@pytest.fixture
def one(tmp_path: Path, cloud: FolderCloud) -> Machine:
    return Machine(tmp_path / "one", "one", cloud)


def in_cloud(cloud: FolderCloud, name: str, content: bytes) -> None:
    target = cloud.root / "projects" / UNIT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def cloud_files(cloud: FolderCloud) -> dict[str, bytes]:
    top = cloud.root / "projects" / UNIT
    return {f.relative_to(top).as_posix(): f.read_bytes() for f in top.rglob("*") if f.is_file()}


def state(content: bytes) -> FileState:
    return FileState(hashlib.sha256(content).hexdigest(), len(content))


@pytest.mark.parametrize("seed", range(6))
def test_no_line_of_two_machines_is_ever_lost_or_repeated(
    tmp_path: Path, cloud: FolderCloud, seed: int
) -> None:
    chance = random.Random(seed)
    machines = [Machine(tmp_path / name, name, cloud) for name in ("one", "two")]
    written: list[bytes] = []
    seen: dict[tuple[str, str], bytes] = {}

    def check() -> None:
        places = [(m.host, m.files()) for m in machines]
        for host, files in places:
            for name, content in files.items():
                lines = content.splitlines()
                assert max(Counter(lines).values()) == 1, (host, name)
                # Nothing that was there goes away.
                assert content.startswith(seen.get((host, name), b"")), (host, name)
                seen[host, name] = content

    for step in range(60):
        machine = chance.choice(machines)
        action = chance.choice(["spend", "events", "push", "pull", "cut"])
        if action in ("spend", "events"):
            name = f"{action}/202612-{machine.host}.jsonl"
            line = f"{machine.host}-{step}\n".encode()
            old = machine.path(name).read_bytes() if machine.path(name).exists() else b""
            machine.write(name, old + line)
            written.append(line.strip())
        elif action == "push":
            machine.push()
        else:
            cloud.cut_after = chance.randrange(3) if action == "cut" else None
            try:
                if (cloud.root / "projects").is_dir():
                    machine.pull()
            except Cut:
                pass
            cloud.cut_after = None
        check()

    for machine in (*machines, *machines):
        machine.push()
        machine.pull()
        check()
    for machine in machines:
        lines = [line for content in machine.files().values() for line in content.splitlines()]
        assert sorted(lines) == sorted(written)


@pytest.mark.parametrize("seed", range(8))
def test_conflicts_never_lose_or_repeat_a_line(
    tmp_path: Path, cloud: FolderCloud, seed: int
) -> None:
    """Both machines also append to a shared file and edit the same manifest, and each one a
    note of its own: what is not in conflict is copied all the same."""
    chance = random.Random(seed)
    machines = [Machine(tmp_path / name, name, cloud) for name in ("one", "two")]
    # By machine, the lines it wrote in logs; only it writes them.
    written: dict[str, list[tuple[str, bytes]]] = {m.host: [] for m in machines}
    shared = "metrics/account.jsonl"
    conflicts, copied_beside_a_conflict = 0, 0

    for step in range(80):
        machine = chance.choice(machines)
        action = chance.choice(
            ["spend", "events", "shared", "note", "project.yaml", "push", "pull"]
        )
        line = f"{machine.host}-{step}\n".encode()
        # The project is edited by both only later: from then on its conflict freezes all.
        if action == "project.yaml" and step < 60:
            action = "note"
        if action in ("spend", "events", "shared"):
            name = shared if action == "shared" else f"{action}/202612-{machine.host}.jsonl"
            old = machine.path(name).read_bytes() if machine.path(name).exists() else b""
            machine.write(name, old + line)
            if action != "shared":
                written[machine.host].append((name, line))
        elif action == "note":
            machine.write(f"{machine.host}.md", line)
        elif action == "project.yaml":
            machine.write(action, line)
        else:
            before, there = machine.files(), cloud_files(cloud)
            base = machine.local.base(UNIT)[0]
            known = base.files if base else {}
            conflicting: list[str] | None = None
            try:
                if action == "push":
                    machine.push()
                elif (cloud.root / "projects").is_dir():
                    machine.pull()
            except CommandError as error:
                assert error.code in ("SYNC_CONFLICT", "REVISION_CONFLICT")
                conflicts += error.code == "SYNC_CONFLICT"
                after = machine.files()
                if error.code != "SYNC_CONFLICT":
                    assert after == before
                else:
                    assert error.data is not None
                    conflicting = [item["path"] for item in error.data["conflicts"]]
                    for path in conflicting:
                        assert after.get(path) == before.get(path)
            # Unless the conflict freezes everything, what changed on one side alone arrives.
            if conflicting is not None and not any(
                p == "project.yaml" or p.startswith(("events/", "spend/")) for p in conflicting
            ):
                source, target = (before, there) if action == "push" else (there, before)
                arrived = cloud_files(cloud) if action == "push" else machine.files()
                for name, content in source.items():
                    was = known.get(name)
                    unchanged = target.get(name)
                    if (
                        name not in conflicting
                        and was != state(content)
                        and (None if unchanged is None else state(unchanged)) == was
                    ):
                        assert arrived.get(name) == content, (machine.host, action, name)
                        copied_beside_a_conflict += 1
        for place in machines:
            files = place.files()
            for name, content in files.items():
                lines = content.splitlines()
                assert len(set(lines)) == len(lines), (place.host, name)
            for name, mine in written[place.host]:
                assert files[name].splitlines().count(mine.strip()) == 1, (place.host, name)
    assert conflicts and copied_beside_a_conflict


def test_every_byte_that_was_here_stays_in_place_or_in_versions(tmp_path: Path) -> None:
    """500 combinations of here, the cloud and the base, with a fixed seed."""
    chance = random.Random(20261225)
    names = ("a.md", "library/raw/r.mp4", "spend/202612-x.jsonl", "videos/v/f.bin")
    contents = (None, b"1\n", b"1\n2\n", b"3\n")
    replaced = 0
    for number in range(500):
        cloud = FolderCloud(tmp_path / str(number) / "cloud")
        machine = Machine(tmp_path / str(number) / "store", "one", cloud)
        here, there, seen = {}, {}, {}
        machine.write("keep", b"k")
        in_cloud(cloud, "keep", b"k")
        for name in (chance.choice(names),):
            mine, theirs, old = (chance.choice(contents) for _ in range(3))
            if mine is not None:
                here[name] = mine
                machine.write(name, mine)
            if theirs is not None:
                there[name] = theirs
                in_cloud(cloud, name, theirs)
            if old is not None:
                seen[name] = state(old)
        machine.local.write_base(UNIT, Base(REMOTE, 1, seen))

        data: Any
        try:
            data = machine.pull().data
            conflict = False
        except CommandError as error:
            assert error.code == "SYNC_CONFLICT"
            data, conflict = error.data, True

        assert data is not None
        now = machine.files()
        for name, content in here.items():
            if now[name] != content:
                kept = machine.store / data["kept"][name]
                assert kept.read_bytes() == content
                assert now[name] == there[name]
                assert not name.startswith("library/raw/")
                replaced += 1
        if conflict:
            assert now == here | {"keep": b"k"}
        assert {n: (cloud.root / "projects" / UNIT / n).read_bytes() for n in there} == there
    assert replaced > 20


def test_what_the_cloud_did_not_say_is_never_placed(one: Machine, cloud: FolderCloud) -> None:
    one.write("a.md", b"old")
    in_cloud(cloud, "a.md", b"old")
    one.pull()
    in_cloud(cloud, "a.md", b"new")
    cloud.tamper = lambda content: content[:-1] + b"?"

    with pytest.raises(CommandError) as failure:
        one.pull()

    assert failure.value.code == "SYNC_VERIFY_FAILED"
    assert one.path("a.md").read_bytes() == b"old"
    base, _ = one.local.base(UNIT)
    assert base is not None and base.files["a.md"] == state(b"old")
    assert list((one.store / ".mcc" / "incoming").iterdir()) == []


def test_a_log_that_is_not_a_continuation_never_replaces(one: Machine, cloud: FolderCloud) -> None:
    one.write("spend/202612-x.jsonl", b"a\n")
    in_cloud(cloud, "spend/202612-x.jsonl", b"b\nc\n")
    # The comparison is told that one continues the other; the copy says otherwise.
    cloud.read = lambda folder, path, count=None: iter([b"a\n"])  # type: ignore[method-assign]

    with pytest.raises(CommandError):
        one.pull()

    assert one.path("spend/202612-x.jsonl").read_bytes() == b"a\n"


def test_a_change_while_the_old_bytes_are_being_kept(
    one: Machine, cloud: FolderCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    one.write("a.md", b"old")
    in_cloud(cloud, "a.md", b"old")
    one.pull()
    in_cloud(cloud, "a.md", b"new")
    keep = LocalTree._keep

    def edited_meanwhile(tree: LocalTree, handle: int, kept: tuple[str, ...]) -> FileState:
        found = keep(tree, handle, kept)
        one.write("a.md", b"mine")
        return found

    monkeypatch.setattr(LocalTree, "_keep", edited_meanwhile)

    with pytest.raises(CommandError) as failure:
        one.pull()

    assert failure.value.code == "REVISION_CONFLICT"
    assert one.path("a.md").read_bytes() == b"mine"


def test_a_file_that_cannot_be_secured_is_not_remembered(
    one: Machine, cloud: FolderCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_cloud(cloud, "a.md", b"new")
    folder = one.path("")
    folder.mkdir(parents=True)
    real = os.fsync

    def fsync(handle: int) -> None:
        if os.fstat(handle).st_ino == folder.stat().st_ino:
            raise OSError("no")
        real(handle)

    monkeypatch.setattr(os, "fsync", fsync)

    result = one.pull()

    assert [w.code for w in result.warnings] == ["WRITE_NOT_SYNCED"]
    assert one.path("a.md").read_bytes() == b"new"
    base, _ = one.local.base(UNIT)
    assert base is None or "a.md" not in base.files


def test_a_linked_versions_folder_stops_the_replacement(
    one: Machine, cloud: FolderCloud, tmp_path: Path
) -> None:
    one.write("a.md", b"old")
    in_cloud(cloud, "a.md", b"old")
    one.pull()
    in_cloud(cloud, "a.md", b"new")
    (tmp_path / "elsewhere").mkdir()
    (one.store / "_versions").symlink_to(tmp_path / "elsewhere")

    with pytest.raises(CommandError) as failure:
        one.pull()

    assert failure.value.code == "SYNC_CONFLICT"
    assert one.path("a.md").read_bytes() == b"old"
    assert list((tmp_path / "elsewhere").iterdir()) == []


def test_a_listing_cannot_reach_another_project(one: Machine, cloud: FolderCloud) -> None:
    in_cloud(cloud, "a.md", b"new")
    listed = cloud.list_files(f"projects/{UNIT}")
    assert listed is not None
    escape = RemoteFile("../cocina/x.md", 3, state(b"new").sha256)
    cloud.list_files = lambda folder: (*listed, escape)  # type: ignore[method-assign]

    result = one.pull()

    assert result.data is not None
    assert result.data["downloaded"] == ["a.md"]
    assert not (one.store / "projects" / "cocina").exists()
