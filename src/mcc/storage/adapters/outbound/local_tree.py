"""The files of the store, read without following any link (E06-REQ-05.2).

Under `.mcc/` it writes the base, what is being replaced, the copy to upload and what has
been downloaded. `place` is the only write outside: a whole file, never over another that was
not expected there, with what it replaces copied to `_versions/` first.

Every folder and file is opened relative to the one above with `O_NOFOLLOW`, so that a link
put there in the meantime is not followed either. Only regular files are read.
"""

import errno
import hashlib
import json
import os
import shutil
import stat
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

from mcc.shared.api import add_whole
from mcc.storage.adapters.outbound.base_models import SyncBaseModel
from mcc.storage.application.pull import Placed
from mcc.storage.application.push import Staged
from mcc.storage.application.status import LocalScan
from mcc.storage.domain.compare import Base, FileState, starts_with
from mcc.storage.domain.exclusions import (
    Reason,
    SecretScan,
    path_exclusion,
    path_key,
    scans_content,
)

_CHUNK: Final = 1024 * 1024
_FOLDER: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# `O_NONBLOCK`: a pipe put where a file was must not hang.
_FILE: Final = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_NEW: Final = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_NONBLOCK
# A copy to upload is always a new file: an upload left running may still be reading another.
_ONLY_NEW: Final = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
_MOVED: Final = (errno.ENOENT, errno.ELOOP, errno.ENOTDIR)
_BASE_LIMIT: Final = 64 * 1024 * 1024
# Each level holds an open folder, and nothing that `mcc` writes goes this deep.
_MAX_DEPTH: Final = 100


class _Changed(Exception):
    pass


class LocalTree:
    def __init__(self, store: str) -> None:
        self._store = store

    def location(self, parts: tuple[str, ...]) -> str:
        return str(Path(self._store, *parts))

    def scan(self, folder: tuple[str, ...], prefix: str, *, include_raw: bool) -> LocalScan:
        found = LocalScan()
        name = "/".join(folder)
        try:
            with self._folder(folder) as handle:
                self._walk(handle, prefix, include_raw, found)
        except FileNotFoundError:
            pass
        except OSError:
            # A linked `accounts` or `shared` is left out on both sides. The folder of a
            # project cannot be: leaving it out would leave the whole cloud copy in.
            above = [Path(self._store, *folder[: end + 1]) for end in range(len(folder))]
            if prefix and any(path.is_symlink() for path in above):
                found.excluded[prefix.rstrip("/")] = Reason.LINK
            else:
                found.unreadable.append(prefix.rstrip("/") or name)
        return found

    def read(self, parts: tuple[str, ...]) -> Iterator[bytes]:
        with self._folder(parts[:-1]) as folder:
            handle = os.open(parts[-1], _FILE, dir_fd=folder)
            try:
                if stat.S_ISREG(os.fstat(handle).st_mode):
                    while chunk := os.read(handle, _CHUNK):
                        yield chunk
            finally:
                os.close(handle)

    def base(self, unit: str) -> tuple[Base | None, bool]:
        content = bytearray()
        try:
            for chunk in self.read((".mcc", "sync", f"{unit}.json")):
                content += chunk
                if len(content) > _BASE_LIMIT:
                    return None, True
            model = SyncBaseModel.model_validate_json(bytes(content))
            files = {p: FileState(f.sha256, f.size_bytes) for p, f in model.files.items()}
        except FileNotFoundError:
            return None, False
        except (OSError, ValueError, RecursionError):
            return None, True
        return Base(model.remote, model.revision, files), False

    def replacing(self, unit: str) -> Mapping[str, str]:
        content = bytearray()
        try:
            for chunk in self.read((".mcc", "sync", f"{unit}.replacing.json")):
                content += chunk
                if len(content) > _BASE_LIMIT:
                    return {}
            document = json.loads(bytes(content))
        except (OSError, ValueError, RecursionError):
            # Without it, a file that is missing in the cloud is a conflict: the safe side.
            return {}
        if not isinstance(document, dict):
            return {}
        return {p: s for p, s in document.items() if isinstance(s, str)}

    def resolving(self, unit: str) -> Mapping[str, Any] | None:
        content = bytearray()
        try:
            for chunk in self.read((".mcc", "sync", f"{unit}.resolving.json")):
                content += chunk
                if len(content) > _BASE_LIMIT:
                    return None
            document = json.loads(bytes(content))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError):
            return None
        whole = isinstance(document, dict) and all(
            isinstance(e, dict)
            and e.get("keep") in ("local", "remote")
            and isinstance(e.get("files"), dict)
            for e in document.values()
        )
        return document if whole else None

    def stage(self, parts: tuple[str, ...], path: str, unit: str) -> Staged:
        digest, size = hashlib.sha256(), 0
        scan = SecretScan(path) if scans_content(path) else None
        name = f"{unit}.{uuid4().hex}"
        source = str(Path(self._store, ".mcc", "outgoing", name))
        with self._made((".mcc", "outgoing")) as folder:
            handle = os.open(name, _ONLY_NEW, 0o600, dir_fd=folder)
            try:
                with os.fdopen(handle, "wb") as copy:
                    for chunk in self.read(parts):
                        copy.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                        if scan is not None:
                            scan.feed(chunk)
            except OSError:
                self.discard(source)
                raise
        secret = scan is not None and scan.found()
        return Staged(source, FileState(digest.hexdigest(), size), secret)

    def receive(self, unit: str, path: str, chunks: Iterable[bytes], limit: int) -> Staged:
        digest, size = hashlib.sha256(), 0
        scan = SecretScan(path) if scans_content(path) else None
        name = f"{unit}.{uuid4().hex}"
        source = str(Path(self._store, ".mcc", "incoming", name))
        with self._made((".mcc", "incoming")) as folder:
            handle = os.open(name, _ONLY_NEW, 0o644, dir_fd=folder)
            try:
                with os.fdopen(handle, "wb") as copy:
                    for chunk in chunks:
                        copy.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                        if scan is not None:
                            scan.feed(chunk)
                        if size > limit:
                            break
                    copy.flush()
                    os.fsync(copy.fileno())
            except BaseException:
                self.discard(source)
                raise
        secret = scan is not None and scan.found()
        return Staged(source, FileState(digest.hexdigest(), size), secret)

    def content(self, source: str, limit: int) -> bytes:
        content = bytearray()
        for chunk in self.read(self._staged(source)):
            content += chunk
            if len(content) > limit:
                break
        return bytes(content)

    def complete_lines(self, source: str) -> bool:
        return self.ends_line(self._staged(source))

    def continues(self, source: str, previous: FileState) -> bool:
        return starts_with(self.read(self._staged(source)), previous)

    def place(
        self,
        source: str,
        parts: tuple[str, ...],
        expected: FileState | None,
        kept: tuple[str, ...],
    ) -> Placed:
        name = parts[-1]
        try:
            with self._exact(parts[:-1]) as folder:
                if _twin(folder, name):
                    return Placed("name_clash")
                if expected is None:
                    # Never over a file, however it got there.
                    if not add_whole(Path(source), Path(self._store, *parts)):
                        return Placed("changed_local")
                else:
                    handle = os.open(name, _FILE, dir_fd=folder)
                    try:
                        before = os.fstat(handle)
                        if not stat.S_ISREG(before.st_mode):
                            return Placed("changed_local")
                        if self._keep(handle, kept) != expected:
                            return Placed("changed_local")
                        # The last look, with nothing between it and the rename.
                        after = os.stat(name, dir_fd=folder, follow_symlinks=False)
                        if _all_marks(before) != _all_marks(after):
                            return Placed("changed_local")
                        with self._folder((".mcc", "incoming")) as incoming:
                            staged = Path(source).name
                            os.chmod(staged, stat.S_IMODE(before.st_mode), dir_fd=incoming)
                            os.replace(staged, name, src_dir_fd=incoming, dst_dir_fd=folder)
                    finally:
                        os.close(handle)
                try:
                    os.fsync(folder)
                except OSError:
                    return Placed(synced=False)
        except FileNotFoundError:
            return Placed("changed_local")
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                return Placed("linked_path")
            raise
        except _Changed:
            return Placed("name_clash")
        return Placed()

    def _keep(self, handle: int, kept: tuple[str, ...]) -> FileState:
        """Copies the open file to a new one in `_versions/`, secured before it is replaced."""
        digest, size = hashlib.sha256(), 0
        with self._exact(kept[:-1]) as folder:
            copy = os.open(kept[-1], _ONLY_NEW, 0o644, dir_fd=folder)
            with os.fdopen(copy, "wb") as file:
                while chunk := os.read(handle, _CHUNK):
                    file.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                file.flush()
                os.fsync(file.fileno())
            # Not replaced unless the copy is secured.
            _secure(folder)
        return FileState(digest.hexdigest(), size)

    @contextmanager
    def _exact(self, parts: tuple[str, ...]) -> Iterator[int]:
        """As `_made`, refusing a folder that a Mac would take for one spelled otherwise."""
        handle = os.open(Path(self._store), _FOLDER)
        try:
            for part in parts:
                if _twin(handle, part):
                    raise _Changed
                with suppress(FileExistsError):
                    os.mkdir(part, dir_fd=handle)
                    _secure(handle)
                below = os.open(part, _FOLDER, dir_fd=handle)
                os.close(handle)
                handle = below
            yield handle
        finally:
            os.close(handle)

    def _staged(self, source: str) -> tuple[str, ...]:
        return (".mcc", "incoming", Path(source).name)

    def discard(self, source: str) -> None:
        folder_name = Path(source).parent.name
        with suppress(FileNotFoundError), self._folder((".mcc", folder_name)) as folder:
            os.unlink(Path(source).name, dir_fd=folder)

    def sweep(self, unit: str, folder_name: str = "outgoing") -> None:
        """Removes the copies that cut runs of that unit left. Only with its sync lock, which
        a transfer still running would be holding."""
        with suppress(FileNotFoundError), self._folder((".mcc", folder_name)) as folder:
            with os.scandir(folder) as entries:
                names = [entry.name for entry in entries]
            for name in names:
                if name == unit or name.startswith(f"{unit}."):
                    os.unlink(name, dir_fd=folder)

    def state(self, parts: tuple[str, ...]) -> FileState | None:
        digest, size = hashlib.sha256(), 0
        try:
            for chunk in self.read(parts):
                digest.update(chunk)
                size += len(chunk)
        except OSError:
            return None
        return FileState(digest.hexdigest(), size)

    def ends_line(self, parts: tuple[str, ...]) -> bool:
        last = b""
        try:
            for chunk in self.read(parts):
                last = chunk[-1:]
        except OSError:
            return False
        return last == b"\n"

    def write_base(self, unit: str, base: Base) -> bool:
        files = {
            path: {"sha256": state.sha256, "size_bytes": state.size_bytes}
            for path, state in sorted(base.files.items())
        }
        model = SyncBaseModel.model_validate(
            {"schema_version": 1, "revision": base.revision, "remote": base.remote, "files": files}
        )
        return self._replace(f"{unit}.json", model.model_dump())

    def write_resolving(self, unit: str, resolving: Mapping[str, Any]) -> None:
        self._replace(f"{unit}.resolving.json", resolving)

    def write_replacing(self, unit: str, replacing: dict[str, str]) -> None:
        self._replace(f"{unit}.replacing.json", replacing)

    def _replace(self, name: str, document: object) -> bool:
        """Put it whole in `.mcc/sync/`; False if the folder could not be secured."""
        content = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with self._made((".mcc", "sync")) as folder:
            temporary = f"{name}.tmp"
            handle = os.open(temporary, _NEW, 0o644, dir_fd=folder)
            with os.fdopen(handle, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
            try:
                os.fsync(folder)
            except OSError:
                return False
        return True

    @contextmanager
    def _made(self, parts: tuple[str, ...]) -> Iterator[int]:
        """As `_folder`, making what is missing."""
        for end in range(1, len(parts) + 1):
            with self._folder(parts[: end - 1]) as above, suppress(FileExistsError):
                os.mkdir(parts[end - 1], dir_fd=above)
        with self._folder(parts) as folder:
            yield folder

    @contextmanager
    def _folder(self, parts: tuple[str, ...]) -> Iterator[int]:
        handle = os.open(Path(self._store), _FOLDER)
        try:
            for part in parts:
                below = os.open(part, _FOLDER, dir_fd=handle)
                os.close(handle)
                handle = below
            yield handle
        finally:
            os.close(handle)

    def _walk(self, folder: int, prefix: str, include_raw: bool, found: LocalScan) -> None:
        if prefix.count("/") > _MAX_DEPTH:
            found.unreadable.append(prefix.rstrip("/"))
            return
        with os.scandir(folder) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            path = prefix + name
            try:
                mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
                # A folder is judged by what would be inside it: a video's one is a title.
                judged = f"{path}/_" if stat.S_ISDIR(mode) else path
                if reason := path_exclusion(judged, include_raw=include_raw):
                    found.excluded[path] = reason
                elif stat.S_ISLNK(mode):
                    found.excluded[path] = Reason.LINK
                elif stat.S_ISDIR(mode):
                    below = os.open(name, _FOLDER, dir_fd=folder)
                    try:
                        self._walk(below, f"{path}/", include_raw, found)
                    finally:
                        os.close(below)
                elif stat.S_ISREG(mode):
                    self._file(folder, name, path, found)
                else:
                    found.excluded[path] = Reason.SPECIAL
            except _Changed:
                found.changed.append(path)
            except OSError as error:
                (found.changed if error.errno in _MOVED else found.unreadable).append(path)

    def _file(self, folder: int, name: str, path: str, found: LocalScan) -> None:
        handle = os.open(name, _FILE, dir_fd=folder)
        try:
            before = os.fstat(handle)
            if not stat.S_ISREG(before.st_mode):
                raise _Changed
            digest, size = hashlib.sha256(), 0
            scan = SecretScan(path) if scans_content(path) else None
            # No further than one byte past its size: a file that grows does not hold us.
            while size <= before.st_size and (chunk := os.read(handle, _CHUNK)):
                digest.update(chunk)
                size += len(chunk)
                if scan is not None:
                    scan.feed(chunk)
            # Also by its name: it may have been swapped for another one.
            after = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if size != before.st_size or _marks(before) != _marks(after):
                raise _Changed
        finally:
            os.close(handle)
        if scan is not None and scan.found():
            found.excluded[path] = Reason.SECRET_CONTENT
        else:
            found.files[path] = FileState(digest.hexdigest(), size)


class ScratchTree:
    """`<MCC_SCRATCH_DIR>/sync/<unit>/`, where the versions of the cloud can be opened."""

    def __init__(self, scratch: str) -> None:
        self._scratch = Path(scratch)
        self._tree = LocalTree(scratch)

    def clear(self, unit: str) -> None:
        with suppress(FileNotFoundError), self._tree._folder(("sync",)) as folder:
            shutil.rmtree(unit, dir_fd=folder)

    def keep(self, unit: str, path: str, chunks: Iterable[bytes], limit: int) -> Staged:
        self._scratch.mkdir(parents=True, exist_ok=True)
        parts = ("sync", unit, *path.split("/"))
        source = str(Path(self._scratch, *parts))
        digest, size = hashlib.sha256(), 0
        scan = SecretScan(path) if scans_content(path) else None
        with self._tree._made(parts[:-1]) as folder:
            handle = os.open(parts[-1], _ONLY_NEW, 0o600, dir_fd=folder)
            try:
                with os.fdopen(handle, "wb") as copy:
                    for chunk in chunks:
                        copy.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                        if scan is not None:
                            scan.feed(chunk)
                        if size > limit:
                            break
            except BaseException:
                self.discard(source)
                raise
        secret = scan is not None and scan.found()
        return Staged(source, FileState(digest.hexdigest(), size), secret)

    def discard(self, source: str) -> None:
        with suppress(FileNotFoundError):
            Path(source).unlink()


def _marks(status: os.stat_result) -> tuple[int, int, int]:
    return status.st_ino, status.st_size, status.st_mtime_ns


def _secure(folder: int) -> None:
    """Make its new names survive a cut; some mounts cannot, and the files are in place."""
    try:
        os.fsync(folder)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise


def _all_marks(status: os.stat_result) -> tuple[int, int, int, int]:
    return (*_marks(status), status.st_ctime_ns)


def _twin(folder: int, name: str) -> bool:
    """Whether the folder has a name that a Mac takes for this one, spelled otherwise."""
    with os.scandir(folder) as entries:
        names = [entry.name for entry in entries]
    return name not in names and path_key(name) in map(path_key, names)
