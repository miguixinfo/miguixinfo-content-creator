"""The exact commands that rclone gets, and the walk over the files of the store."""

import os
import signal
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.adapters.outbound.rclone import RcloneCloud, RcloneTool
from tests.support.rclone import FakeRclone

FLAGS = ["--ask-password=false", "--retries=1", "--drive-skip-gdocs", "--drive-skip-shortcuts"]


def cloud(tmp_path: Path, **kwargs: Any) -> tuple[RcloneCloud, FakeRclone]:
    fake = FakeRclone(tmp_path / "bin", tmp_path / "drive")
    tool = RcloneTool({"PATH": str(fake.folder), "MCC_SECRET_A": "v"})
    return RcloneCloud(tool, "mccdrive:contenido", **kwargs), fake


def test_the_command_lines(tmp_path: Path) -> None:
    remote, fake = cloud(tmp_path)
    file = fake.root / "contenido" / "projects" / "p" / "-x y.txt"
    file.parent.mkdir(parents=True)
    file.write_text("abc")

    remote.check_type()
    assert remote.list_files("projects/p") is not None
    assert b"".join(remote.read("projects/p", "-x y.txt")) == b"abc"
    assert b"".join(remote.read("projects/p", "-x y.txt", 2)) == b"ab"
    assert remote.list_files("projects/none") is None

    folder = "mccdrive:contenido/projects/p"
    listing = [
        "lsjson",
        *FLAGS,
        "--recursive",
        "--files-only",
        "--hash",
        "--hash-type=sha256",
        "--no-modtime",
        "--no-mimetype",
        "--",
    ]
    dirs = ["lsjson", *FLAGS, "--dirs-only", "--no-modtime", "--no-mimetype", "--"]
    assert fake.calls() == [
        ["listremotes", "--long", "--ask-password=false"],
        [*listing, folder],
        ["cat", *FLAGS, "--", f"{folder}/-x y.txt"],
        ["cat", *FLAGS, "--count=2", "--", f"{folder}/-x y.txt"],
        [*listing, "mccdrive:contenido/projects/none"],
        [*dirs, "mccdrive:"],
        [*dirs, "mccdrive:contenido"],
        [*dirs, "mccdrive:contenido/projects"],
    ]


def test_a_local_remote_is_only_for_tests(tmp_path: Path) -> None:
    remote, fake = cloud(tmp_path, types=("drive", "local"))
    fake.configure(remotes={"mccdrive": {"type": "local", "root": str(fake.root)}})

    remote.check_type()


def test_a_command_that_does_not_answer_is_stopped(tmp_path: Path) -> None:
    script = tmp_path / "rclone"
    script.write_text("#!/bin/sh\nexec sleep 30\n")
    script.chmod(0o755)
    path = f"{tmp_path}{os.pathsep}{os.defpath}"
    remote = RcloneCloud(RcloneTool({"PATH": path}, timeout=0.2), "mccdrive:c")

    for order in (remote.check_type, lambda: list(remote.read("projects/p", "a"))):
        with pytest.raises(CommandError) as error:
            order()
        assert error.value.code == "PROVIDER_UNAVAILABLE"


def tree(tmp_path: Path) -> Path:
    folder = tmp_path / "store" / "projects" / "p"
    folder.mkdir(parents=True)
    return folder


def scan(tmp_path: Path) -> Any:
    return LocalTree(str(tmp_path / "store")).scan(("projects", "p"), "", include_raw=False)


def test_a_file_that_cannot_be_read_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tree(tmp_path)
    (folder / "a.txt").write_text("a")
    (folder / "sub").mkdir()
    real = os.open

    def refuse(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if path in ("a.txt", "sub"):
            raise PermissionError(13, "denied")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)

    found = scan(tmp_path)

    assert (found.files, found.unreadable) == ({}, ["a.txt", "sub"])


@pytest.mark.parametrize("change", ["grow", "replace", "remove"])
def test_a_file_that_changes_while_it_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    folder = tree(tmp_path)
    file = folder / "a.bin"
    file.write_bytes(b"x" * 10)
    real = os.read
    done: list[bool] = []

    def meddle(handle: int, count: int) -> bytes:
        if not done:
            done.append(True)
            if change == "grow":
                with file.open("ab") as stream:
                    stream.write(b"more")
            elif change == "replace":
                (folder / "new").write_bytes(b"y" * 10)
                (folder / "new").replace(file)
            else:
                file.unlink()
        return real(handle, count)

    monkeypatch.setattr(os, "read", meddle)

    found = scan(tmp_path)

    assert (found.files, found.changed) == ({}, ["a.bin"])


def test_files_are_read_in_bounded_pieces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tree(tmp_path) / "a.mp4").write_bytes(b"x" * (3 * 1024 * 1024 + 1))
    real, sizes = os.read, []

    def record(handle: int, count: int) -> bytes:
        sizes.append(count)
        return real(handle, count)

    monkeypatch.setattr(os, "read", record)

    assert scan(tmp_path).files["a.mp4"].size_bytes == 3 * 1024 * 1024 + 1
    assert max(sizes) == 1024 * 1024


def test_a_linked_folder_is_never_walked(tmp_path: Path) -> None:
    (tmp_path / "store" / "projects").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "a.txt").write_text("a")
    (tmp_path / "store" / "projects" / "p").symlink_to(tmp_path / "elsewhere")

    (tmp_path / "store" / "accounts").symlink_to(tmp_path / "elsewhere")
    local = LocalTree(str(tmp_path / "store"))

    project = scan(tmp_path)
    accounts = local.scan(("accounts",), "accounts/", include_raw=False)

    # The whole project fails; a linked `accounts` is left out.
    assert (project.files, project.unreadable) == ({}, ["projects/p"])
    assert (accounts.files, accounts.excluded) == ({}, {"accounts": "link"})


def test_a_prefix_of_a_log_that_has_gone(tmp_path: Path) -> None:
    tree(tmp_path)

    with pytest.raises(FileNotFoundError):
        list(LocalTree(str(tmp_path / "store")).read(("projects", "p", "a.jsonl")))


_ESCAPED = "import subprocess; subprocess.Popen(['sleep', '5'], start_new_session=True)"


@pytest.mark.parametrize(
    "script",
    [
        # A wrapper whose child keeps the pipe open, waiting for it or not.
        "#!/bin/sh\nsleep 30 &\nwait\n",
        "#!/bin/sh\nsleep 30 &\n",
        # A child that leaves the group cannot be killed with it: reading still stops.
        f"#!{sys.executable}\n{_ESCAPED}\n",
    ],
)
def test_the_time_limit_holds_while_a_child_keeps_the_pipe(tmp_path: Path, script: str) -> None:
    file = tmp_path / "rclone"
    file.write_text(script)
    file.chmod(0o755)
    path = f"{tmp_path}{os.pathsep}{os.defpath}"
    remote = RcloneCloud(RcloneTool({"PATH": path}, timeout=0.5), "mccdrive:c")

    for order in (remote.check_type, lambda: list(remote.read("projects/p", "a"))):
        started = time.monotonic()
        with pytest.raises(CommandError) as error:
            order()
        assert error.value.code == "PROVIDER_UNAVAILABLE"
        assert time.monotonic() - started < 4


@contextmanager
def no_hang() -> Iterator[None]:
    def stop(*_: object) -> None:
        raise AssertionError("blocked")

    before = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)


def test_a_pipe_where_a_file_was_does_not_hang(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tree(tmp_path)
    os.mkfifo(folder / "a.jsonl")
    (folder / "b").write_text("b")
    regular = (folder / "b").stat()
    real = os.stat

    def before_the_swap(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        return regular if path == "a.jsonl" else real(path, *args, **kwargs)

    with no_hang():
        assert list(LocalTree(str(tmp_path / "store")).read(("projects", "p", "a.jsonl"))) == []
        monkeypatch.setattr(os, "stat", before_the_swap)
        found = scan(tmp_path)

    assert found.changed == ["a.jsonl"]
