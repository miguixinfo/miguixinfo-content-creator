"""The folder of clips, which may be the only copy there is: everything here only reads it
(INV-4).

Each folder and file is opened with `O_RDONLY` and `O_NOFOLLOW`, by its name inside the
folder already open, so that no link swapped in leads outside. Links, devices and pipes are
never opened. Reading may move the access time, and nothing else.
"""

import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from mcc.editing.adapters.outbound.digests import digest, open_beneath, stamp
from mcc.editing.application.plan import Candidate, LeftOut, Stamp
from mcc.shared.api import SOURCE_FOLDER_INVALID, CommandError

# No card goes deeper; it bounds the descriptors held at once.
MAX_DEPTH: Final = 16
_FOLDER: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE: Final = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK

# Why a name is not looked into, or None; told whether it is a folder.
Excluded = Callable[[str, bool], str | None]


def _names(folder: int) -> list[str]:
    with os.scandir(folder) as entries:
        return [entry.name for entry in entries]


class OpenFolder:
    def __init__(self, path: Path, descriptor: int, excluded: Excluded) -> None:
        self._path = path
        self._descriptor = descriptor
        self._excluded = excluded

    @property
    def name(self) -> str:
        return self._path.name

    @property
    def path(self) -> str:
        return str(self._path)

    @contextmanager
    def open(self, path: str) -> Iterator[int]:
        """A file that `walk` gave, again: by the folder held open, never by a joined path."""
        handle = open_beneath(self._descriptor, path)
        try:
            yield handle
        finally:
            os.close(handle)

    def stamp(self, descriptor: int) -> Stamp:
        return stamp(descriptor)

    def digest(self, descriptor: int) -> tuple[str, int]:
        return digest(descriptor)

    def walk(self) -> Iterator[Candidate | LeftOut]:
        try:
            names = _names(self._descriptor)
        except OSError:
            raise invalid_source("unreadable") from None
        yield from self._walk(self._descriptor, names, "", 1)

    def _walk(
        self, folder: int, names: list[str], prefix: str, depth: int
    ) -> Iterator[Candidate | LeftOut]:
        for name in sorted(names):
            path = prefix + name
            try:
                mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
            except OSError:
                yield LeftOut(path, "unreadable")
                continue
            if any("\ud800" <= char <= "\udfff" for char in name):
                # Bytes that are not UTF-8 cannot be written as they are in a manifest.
                yield LeftOut(path, "unsupported_name")
            elif stat.S_ISLNK(mode):
                yield LeftOut(path, "link")
            elif reason := self._excluded(name, stat.S_ISDIR(mode)):
                yield LeftOut(path, reason)
            elif stat.S_ISDIR(mode):
                yield from self._folder(folder, name, path, depth)
            elif stat.S_ISREG(mode):
                yield from self._file(folder, name, path)
            else:
                yield LeftOut(path, "not_a_file")

    def _folder(
        self, parent: int, name: str, path: str, depth: int
    ) -> Iterator[Candidate | LeftOut]:
        if depth >= MAX_DEPTH:
            yield LeftOut(path, "too_deep")
            return
        try:
            handle = os.open(name, _FOLDER, dir_fd=parent)
        except OSError:
            yield LeftOut(path, "unreadable")
            return
        try:
            try:
                names = _names(handle)
            except OSError:
                yield LeftOut(path, "unreadable")
                return
            yield from self._walk(handle, names, f"{path}/", depth + 1)
        finally:
            os.close(handle)

    def _file(self, folder: int, name: str, path: str) -> Iterator[Candidate | LeftOut]:
        try:
            handle = os.open(name, _FILE, dir_fd=folder)
        except OSError:
            yield LeftOut(path, "unreadable")
            return
        try:
            status = os.fstat(handle)
            # It may have been replaced since it was looked at.
            if stat.S_ISREG(status.st_mode):
                yield Candidate(path, status.st_size, handle, stamp(handle))
            else:
                yield LeftOut(path, "not_a_file")
        finally:
            os.close(handle)


@contextmanager
def open_source(folder: str, excluded: Excluded) -> Iterator[OpenFolder]:
    """The folder given may be reached through a link; nothing inside it is."""
    # An empty path would be the current folder.
    if not folder.strip():
        raise invalid_source("empty")
    try:
        path = Path(folder).expanduser().resolve(strict=True)
        handle = os.open(path, _FOLDER)
    except (OSError, RuntimeError, ValueError):
        raise invalid_source("not_a_folder") from None
    try:
        yield OpenFolder(path, handle, excluded)
    finally:
        os.close(handle)


def invalid_source(reason: str) -> CommandError:
    """The path is not repeated: it may hold names of people and places."""
    return CommandError(
        SOURCE_FOLDER_INVALID,
        "La carpeta de los clips no existe o no se puede leer.",
        "Indica una carpeta con los clips.",
        details={"reason": reason},
    )
