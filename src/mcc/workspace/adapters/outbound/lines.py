"""Files of lines that are only added to: the history and the spend of a project."""

import os
import stat
from pathlib import Path

from mcc.workspace.adapters.outbound.manifests import (
    Disk,
    is_writable_inside,
    outside,
    sync_folder,
    unreadable_file,
)
from mcc.workspace.application.turns import LineFile

# Far more than a month of one machine; bounds what a hostile file can cost.
MAX_LINES_BYTES = 8 * 1024 * 1024
# What the system leaves in a folder by itself; anything else is part of the ledger.
_IGNORED = (".DS_Store",)


def append_line(target: Path, line: bytes, disk: Disk) -> None:
    """Raises `OSError` if the line cannot be added whole. Nothing is ever rewritten.

    The caller has checked with `is_writable_inside` that `target` stays where it belongs.
    """
    target.parent.mkdir(exist_ok=True)
    # Never through a link, and a pipe never blocks.
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    handle = os.open(target, flags, 0o644)
    try:
        status = os.fstat(handle)
        if not stat.S_ISREG(status.st_mode):
            raise OSError(f"not a regular file: {target}")
        # A line that was cut short must not swallow this one.
        if status.st_size and os.pread(handle, 1, status.st_size - 1) != b"\n":
            line = b"\n" + line
        if os.write(handle, line) != len(line):
            raise OSError(f"the line was not written whole: {target}")
        disk.sync(handle)
    finally:
        os.close(handle)


class FileLines:
    """`folder` is the folder of the project."""

    def __init__(self, folder: str, disk: Disk | None = None) -> None:
        self._folder = Path(folder)
        self._disk = disk or Disk()

    def files(self, group: str) -> list[LineFile]:
        folder = self._folder / group
        if folder.resolve() != folder:
            raise outside(str(folder))
        try:
            entries = sorted(folder.iterdir(), key=lambda entry: entry.name)
        except FileNotFoundError:
            return []
        except OSError as error:
            raise unreadable_file(folder) from error
        return [
            LineFile(entry.name, str(entry), _bytes(entry))
            for entry in entries
            if entry.name not in _IGNORED
        ]

    def append(self, group: str, name: str, line: bytes) -> None:
        folder = self._folder / group
        try:
            if not is_writable_inside(self._folder, folder / name):
                raise PermissionError(f"the file cannot be written: {folder / name}")
            append_line(folder / name, line, self._disk)
            # The new names too: a reservation must survive a cut.
            sync_folder(self._disk, folder)
            sync_folder(self._disk, self._folder)
        except OSError as error:
            raise unreadable_file(folder / name) from error


def _bytes(path: Path) -> bytes | None:
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        with os.fdopen(handle, "rb", closefd=False) as file:
            content = file.read(MAX_LINES_BYTES + 1)
    except OSError:
        return None
    finally:
        os.close(handle)
    return content if len(content) <= MAX_LINES_BYTES else None
