"""`library/raw/` of one project (AD-20): copies are only added, whole, verified and never
over another. Nothing here goes through a link, so nothing leaves the project (INV-13).
"""

import contextlib
import errno
import fcntl
import os
import shutil
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from mcc.editing.adapters.outbound.digests import digest, open_beneath
from mcc.editing.application.library import ClipFailed, Staged, State
from mcc.shared.api import PATH_OUTSIDE_PROJECT, CommandError, add_whole

# How the temporaries of this writer are named, and no file of a source: it starts with a dot.
TEMPORARY: Final = ".mcc-ingest."
RAW: Final = "raw"


def write_all(descriptor: int, content: bytes) -> None:
    view = memoryview(content)
    while view:
        view = view[os.write(descriptor, view) :]


def _durable(descriptor: int) -> None:
    # On a Mac `fsync` leaves it in the cache of the drive.
    full = getattr(fcntl, "F_FULLFSYNC", None)
    if full is not None:
        with contextlib.suppress(OSError):
            fcntl.fcntl(descriptor, full)
            return
    os.fsync(descriptor)


def _uncached(descriptor: int) -> None:
    """So that what is read back comes from the disk, where the system allows it."""
    with contextlib.suppress(OSError):
        if hasattr(os, "posix_fadvise"):
            os.posix_fadvise(descriptor, 0, 0, os.POSIX_FADV_DONTNEED)
        elif (no_cache := getattr(fcntl, "F_NOCACHE", None)) is not None:
            fcntl.fcntl(descriptor, no_cache, 1)


def state_beneath(root: Path, path: str, size_bytes: int, sha256: str) -> State:
    """What the file of `path` below `root` is now; only reads."""
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return "missing"
    try:
        handle = open_beneath(folder, path)
    except FileNotFoundError:
        return "missing"
    except PermissionError:
        return "unreadable"
    except OSError:
        # A link or something that is not a file has taken its place.
        return "changed"
    finally:
        os.close(folder)
    try:
        if os.fstat(handle).st_size != size_bytes:
            return "changed"
        return "ok" if digest(handle) == (sha256, size_bytes) else "changed"
    except OSError:
        return "unreadable"
    finally:
        os.close(handle)


class VolumeFiles:
    """A disk of originals; nothing is ever written to it."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def state(self, path: str, size_bytes: int, sha256: str) -> State:
        return state_beneath(self._root, path, size_bytes, sha256)


class LibraryFiles:
    """`folder` is `library/`, built on the resolved path of the store."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._raw = folder / RAW

    def free_bytes(self) -> int:
        folder = self._raw
        while not folder.exists():
            folder = folder.parent
        return shutil.disk_usage(folder).free

    def sweep(self, batch_id: str) -> None:
        for folder, _, names in os.walk(self._direct(self._raw / batch_id)):
            for name in names:
                found = Path(folder) / name
                if name.startswith(TEMPORARY) and stat.S_ISREG(found.lstat().st_mode):
                    found.unlink()

    def size(self, path: str) -> int | None:
        try:
            found = self._target(path).lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as error:
            raise _failed(error) from error
        return found.st_size if stat.S_ISREG(found.st_mode) else -1

    def state(self, path: str, size_bytes: int, sha256: str) -> State:
        self._target(path)
        return state_beneath(self._raw, path, size_bytes, sha256)

    def shared(self, path: str, sources: set[tuple[int, int]]) -> bool:
        try:
            found = self._target(path).lstat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError as error:
            raise _failed(error) from error
        if not stat.S_ISREG(found.st_mode):
            return False
        return found.st_nlink > 1 or (found.st_dev, found.st_ino) in sources

    def stage(self, path: str, source: int) -> Staged:
        try:
            folder = self._made(self._target(path).parent)
            handle, name = tempfile.mkstemp(dir=folder, prefix=TEMPORARY)
        except OSError as error:
            raise _failed(error) from error
        temporary = Path(name)
        try:

            def keep(chunk: bytes) -> None:
                try:
                    write_all(handle, chunk)
                except OSError as error:
                    raise _failed(error) from error

            try:
                try:
                    said, size = digest(source, keep)
                except OSError:
                    raise ClipFailed("unreadable") from None
                try:
                    _durable(handle)
                except OSError as error:
                    raise _failed(error) from error
            finally:
                os.close(handle)
            self._read_back(temporary, said, size)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        return Staged(name, said, size)

    def _read_back(self, temporary: Path, sha256: str, size: int) -> None:
        try:
            handle = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                _uncached(handle)
                found = digest(handle)
            finally:
                os.close(handle)
        except OSError as error:
            raise _failed(error) from error
        if found != (sha256, size):
            raise ClipFailed("copy_mismatch")

    def place(self, staged: Staged, path: str) -> bool:
        target = self._target(path)
        try:
            self._made(target.parent)
            placed = add_whole(Path(staged.temporary), target)
            if placed:
                Path(staged.temporary).unlink(missing_ok=True)
                # Also the folders that may have just been made.
                for folder in target.parents:
                    sync_folder(folder)
                    if folder == self._folder.parent:
                        break
        except OSError as error:
            raise _failed(error) from error
        return placed

    def discard(self, staged: Staged) -> None:
        with contextlib.suppress(OSError):
            Path(staged.temporary).unlink(missing_ok=True)

    def protect(self, path: str) -> bool:
        target = self._target(path)
        try:
            handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                if not os.fstat(handle).st_mode & 0o222:
                    return True
                os.fchmod(handle, 0o444)
                _durable(handle)
                return not os.fstat(handle).st_mode & 0o222
            finally:
                os.close(handle)
        except OSError:
            return False

    def files(self) -> Iterator[str]:
        for folder, names, files in os.walk(self._direct(self._raw)):
            names.sort()
            links = [name for name in names if (Path(folder) / name).is_symlink()]
            for name in sorted([*files, *links]):
                yield (Path(folder) / name).relative_to(self._raw).as_posix()

    def _target(self, path: str) -> Path:
        target = self._raw / path
        self._direct(target.parent)
        return target

    def _direct(self, folder: Path) -> Path:
        """`folder`, unless a link stands anywhere on the way to it."""
        try:
            direct = folder.resolve() == folder
        except (OSError, RuntimeError, ValueError):
            direct = False
        if not direct:
            raise CommandError(
                PATH_OUTSIDE_PROJECT,
                "La biblioteca del proyecto pasa por un enlace; no se escribe nada en ella.",
                "Quita el enlace del almacén y repite la orden.",
                details={"path": str(folder)},
            )
        return folder

    def _made(self, folder: Path) -> Path:
        # Checked before as well: a folder is never made through a link.
        self._direct(folder)
        folder.mkdir(parents=True, exist_ok=True)
        return self._direct(folder)


def _failed(error: OSError) -> ClipFailed:
    full = error.errno in (errno.ENOSPC, errno.EDQUOT)
    return ClipFailed("no_space" if full else "write_failed")


def sync_folder(folder: Path) -> None:
    """So that the new name survives a cut; some mounts cannot sync a folder."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(handle)
