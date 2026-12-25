"""`look` answers for every file of both sides, or not at all."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application.status import Looked, RemoteFile, look, project_parts


class Listing:
    def __init__(self, files: tuple[RemoteFile, ...], content: bytes = b"") -> None:
        self.files, self.content = files, content

    def check_type(self) -> None: ...

    def list_files(self, folder: str) -> tuple[RemoteFile, ...]:
        return self.files

    def list_folder(self, folder: str) -> tuple[RemoteFile, ...]:
        return self.files

    def upload(self, source: str, folder: str, path: str, versions: str, *, replace: bool) -> None:
        raise AssertionError("looking never uploads")

    def read(self, folder: str, path: str, count: int | None = None) -> Iterator[bytes]:
        yield self.content

    def download(self, folder: str, path: str) -> Iterator[bytes]:
        raise AssertionError("looking never downloads")


def looked(tmp_path: Path, cloud: Listing) -> Looked:
    return look(
        project_parts("p"),
        "p",
        cloud=cloud,
        local=LocalTree(str(tmp_path)),
        remote="r:c",
        include_raw=False,
    )


def local_file(tmp_path: Path) -> Path:
    file = tmp_path / "projects" / "p" / "a.bin"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"x" * 10)
    return file


IN_BOTH = Listing((RemoteFile("a.bin", 10, "0" * 64),))


def test_an_unreadable_file_is_never_only_in_the_cloud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_file(tmp_path)
    real = os.open

    def refuse(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if path == "a.bin":
            raise PermissionError(13, "denied")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)

    with pytest.raises(CommandError) as error:
        looked(tmp_path, IN_BOTH)

    assert error.value.code == "SYNC_FILE_UNREADABLE"


def test_a_file_that_changes_while_hashed_is_never_only_in_the_cloud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = local_file(tmp_path)
    real = os.read

    def grow(handle: int, count: int) -> bytes:
        with file.open("ab") as stream:
            stream.write(b"more")
        return real(handle, count)

    monkeypatch.setattr(os, "read", grow)

    with pytest.raises(CommandError) as error:
        looked(tmp_path, IN_BOTH)

    assert error.value.code == "REVISION_CONFLICT"


@pytest.mark.parametrize("content", [b"abc", b"x" * 11])
def test_a_file_of_the_cloud_that_is_not_the_listed_size(tmp_path: Path, content: bytes) -> None:
    cloud = Listing((RemoteFile("a.bin", 10, None),), content)

    with pytest.raises(CommandError) as error:
        looked(tmp_path, cloud)

    assert error.value.code == "PROVIDER_UNAVAILABLE"
