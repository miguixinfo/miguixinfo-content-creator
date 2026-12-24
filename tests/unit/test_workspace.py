"""The workspace rules that a real process cannot reach on every machine."""

import os
from pathlib import Path, PurePosixPath

import pytest

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.machine import HostIdFile, LocalFolders
from mcc.workspace.application.guard import Folder, check_store, check_work_dirs
from mcc.workspace.domain.config import Setting, default_folders


def test_macos_uses_the_folders_of_the_system() -> None:
    home = PurePosixPath("/Users/m")

    folders = default_folders("Darwin", home, {}, PurePosixPath("/var/tmp/x"))

    assert folders == {
        "state_dir": "/Users/m/Library/Application Support/mcc",
        "cache_dir": "/Users/m/Library/Caches/mcc",
        "scratch_dir": "/var/tmp/x/mcc",
    }


def test_linux_honours_the_absolute_xdg_folders_only() -> None:
    env = {"XDG_STATE_HOME": "/data/state", "XDG_CACHE_HOME": "relative"}

    folders = default_folders("Linux", PurePosixPath("/home/m"), env, PurePosixPath("/tmp"))

    assert folders["state_dir"] == "/data/state/mcc"
    assert folders["cache_dir"] == "/home/m/.cache/mcc"


def test_a_folder_without_write_permission_is_not_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A read-only mount keeps its write bits, so the system has to be asked too.
    monkeypatch.setattr(os, "access", lambda *args: False)

    assert LocalFolders(()).inspect(str(tmp_path)).writable is False


def test_a_path_that_cannot_be_checked_is_not_trusted(tmp_path: Path) -> None:
    folder = LocalFolders(()).inspect(f"{tmp_path}/a\0b")

    assert folder.unverifiable is True


def test_the_host_id_is_written_once(tmp_path: Path) -> None:
    ids = HostIdFile()

    first = ids.get_or_create(str(tmp_path / "state"))
    second = ids.get_or_create(str(tmp_path / "state"))

    assert first == (first[0], True)
    assert second == (first[0], False)
    assert sorted(p.name for p in (tmp_path / "state").iterdir()) == ["host-id"]


def test_the_host_id_of_a_faster_process_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = os.link

    def lose_the_race(source: str, target: Path) -> None:
        target.write_text("host-other\n", encoding="utf-8")
        link(source, target)

    monkeypatch.setattr(os, "link", lose_the_race)

    assert HostIdFile().get_or_create(str(tmp_path)) == ("host-other", False)
    assert [p.name for p in tmp_path.iterdir()] == ["host-id"]


class Unverifiable:
    def __init__(self, path: str) -> None:
        self.path = path

    def inspect(self, path: str) -> Folder:
        return Folder(path, unverifiable=path == self.path, is_dir=True, writable=True)


@pytest.mark.parametrize(
    ("path", "code"),
    [("/store", "CONTENT_ROOT_NOT_WRITABLE"), ("/cache", "WORK_DIR_NOT_USABLE")],
)
def test_a_folder_that_cannot_be_verified_is_rejected(path: str, code: str) -> None:
    values = {
        "content_root": "/store",
        "state_dir": "/state",
        "cache_dir": "/cache",
        "scratch_dir": "/scratch",
    }
    settings = {key: Setting(key, value, "env") for key, value in values.items()}

    with pytest.raises(CommandError) as raised:
        check_store(settings, Unverifiable(path))
        check_work_dirs(settings, Unverifiable(path))

    assert raised.value.code == code


@pytest.mark.parametrize("content", ["", "../../x\n"])
def test_a_damaged_host_id_is_reported_and_kept(tmp_path: Path, content: str) -> None:
    (tmp_path / "host-id").write_text(content, encoding="utf-8")

    with pytest.raises(CommandError) as raised:
        HostIdFile().get_or_create(str(tmp_path))

    assert raised.value.code == "CONFIG_INVALID"
    assert (tmp_path / "host-id").read_text(encoding="utf-8") == content
