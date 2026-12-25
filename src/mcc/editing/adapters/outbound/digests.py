"""Reading a clip whole: what it is told by, and whether it changed meanwhile."""

import hashlib
import os
import stat
from collections.abc import Callable
from typing import Final

from mcc.editing.application.plan import Stamp

_CHUNK: Final = 1024 * 1024
_FOLDER: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE: Final = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def stamp(descriptor: int) -> Stamp:
    """What changes when a file is written, replaced or renamed over; reading leaves it."""
    found = os.fstat(descriptor)
    return (found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns)


def read_chunk(descriptor: int) -> bytes:
    return os.read(descriptor, _CHUNK)


def digest(descriptor: int, sink: Callable[[bytes], None] | None = None) -> tuple[str, int]:
    """SHA-256 and length of the whole file, giving each piece to `sink` as it is read."""
    # Whoever had the descriptor before may have moved it, such as ffprobe by `/dev/fd`.
    os.lseek(descriptor, 0, os.SEEK_SET)
    found, size = hashlib.sha256(), 0
    while chunk := read_chunk(descriptor):
        found.update(chunk)
        size += len(chunk)
        if sink is not None:
            sink(chunk)
    return found.hexdigest(), size


def open_beneath(folder: int, path: str) -> int:
    """A file of an open folder, to read, following no link on the way to it."""
    *folders, name = path.split("/")
    if not name or ".." in folders or name == "..":
        raise FileNotFoundError(path)
    held = os.dup(folder)
    try:
        for part in folders:
            below = os.open(part, _FOLDER, dir_fd=held)
            os.close(held)
            held = below
        handle = os.open(name, _FILE, dir_fd=held)
    finally:
        os.close(held)
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise OSError("not a regular file")
    return handle
