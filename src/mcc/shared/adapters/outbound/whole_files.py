"""Putting a file written aside in place: whole or not at all, and never over another."""

import contextlib
import fcntl
import os
from collections.abc import Iterator
from pathlib import Path


@contextlib.contextmanager
def folder_turn(folder: Path) -> Iterator[None]:
    """The lock of this machine on a folder; it is not reentrant."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        # Closing it releases the lock.
        os.close(handle)


def add_whole(temporary: Path, target: Path) -> bool:
    """Only if nothing is there; False if something was. `temporary` is in the same folder
    and complete."""
    try:
        os.link(temporary, target)
    except FileExistsError:
        return False
    except OSError:
        # A file system without hard links.
        with folder_turn(target.parent):
            return rename_if_absent(temporary, target)
    return True


def rename_if_absent(temporary: Path, target: Path) -> bool:
    """Only with the turn of the folder, so that one writer wins. The rename is atomic: a
    reader sees the whole file or none."""
    if os.path.lexists(target):
        return False
    temporary.replace(target)
    return True
