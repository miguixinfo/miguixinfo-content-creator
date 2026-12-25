"""The legacy folder, which is a live system: everything here only reads it (AD-28, INV-4).

Files are opened with `O_RDONLY`, and nothing that resolves outside the folder, or into the
new store, is opened.
"""

import hashlib
import json
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcc.migration.application.source import FoundFile, Unreadable
from mcc.shared.api import LEGACY_SOURCE_INVALID, CommandError

# The records are a page or two.
MAX_BYTES = 1024 * 1024
_CHUNK = 1 << 20


class LegacyFolder:
    def __init__(self, folder: str, store: str) -> None:
        try:
            self._root = Path(folder).expanduser().resolve(strict=True)
            is_dir = self._root.is_dir()
        except (OSError, RuntimeError, ValueError):
            is_dir = False
        if not is_dir:
            raise CommandError(
                LEGACY_SOURCE_INVALID,
                "La carpeta de `--from` no existe o no se puede leer.",
                "Indica la carpeta del sistema antiguo.",
                details={"reason": "not_a_folder"},
            )
        self._store = Path(store)
        self._given = str(Path(folder).expanduser().absolute())

    @property
    def root(self) -> str:
        return str(self._root)

    @property
    def given(self) -> str:
        return self._given

    def is_dir(self, path: str) -> bool:
        try:
            return self._inside(path).is_dir()
        except (OSError, Unreadable):
            return False

    def content(self, path: str, limit: int) -> bytes | None:
        with self._open(path) as handle:
            if handle is None:
                return None
            try:
                with os.fdopen(handle, "rb", closefd=False) as file:
                    content = file.read(limit + 1)
            except OSError as error:
                raise Unreadable("unreadable") from error
        if len(content) > limit:
            raise Unreadable("too_large")
        return content

    def text(self, path: str) -> str | None:
        content = self.content(path, MAX_BYTES)
        if content is None:
            return None
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise Unreadable("not_utf8") from error

    def data(self, path: str) -> object:
        text = self.text(path)
        if text is None:
            return None
        try:
            loaded: object = json.loads(text)
        except (ValueError, RecursionError) as error:
            raise Unreadable("invalid_json") from error
        return loaded

    def names(self, folder: str, suffix: str) -> list[str]:
        try:
            entries = self._inside(folder).iterdir()
            return sorted(entry.name for entry in entries if entry.name.endswith(suffix))
        except OSError as error:
            raise CommandError(
                LEGACY_SOURCE_INVALID,
                f"No se puede listar «{folder}» en la carpeta antigua.",
                "Revisa los permisos.",
                details={"path": folder, "reason": "unreadable"},
            ) from error

    def entries(self, folder: str) -> list[tuple[str, str]]:
        try:
            with os.scandir(self._inside(folder)) as found:
                return sorted((entry.name, self._kind(folder, entry)) for entry in found)
        except OSError as error:
            raise Unreadable("unreadable") from error

    def _kind(self, folder: str, entry: os.DirEntry[str]) -> str:
        if entry.is_symlink():
            try:
                return "folder" if self._inside(f"{folder}/{entry.name}").is_dir() else "file"
            except Unreadable:
                return "outside"
        return "folder" if entry.is_dir(follow_symlinks=False) else "file"

    def file(self, path: str) -> FoundFile | None:
        with self._open(path) as handle:
            if handle is None:
                return None
            hasher = hashlib.sha256()
            size = 0
            try:
                modified = os.fstat(handle).st_mtime
                while piece := os.read(handle, _CHUNK):
                    hasher.update(piece)
                    size += len(piece)
            except OSError as error:
                raise Unreadable("unreadable") from error
        # The path as resolved, so that the copy does not follow the link again.
        relative = self._inside(path).relative_to(self._root).as_posix()
        return FoundFile(relative, size, hasher.hexdigest(), modified)

    def _inside(self, path: str) -> Path:
        try:
            target = (self._root / path).resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise Unreadable("unreadable") from error
        if not target.is_relative_to(self._root) or target.is_relative_to(self._store):
            raise Unreadable("outside_source")
        return target

    @contextmanager
    def _open(self, path: str) -> Iterator[int | None]:
        """A regular file opened to read, or None if there is none."""
        target = self._inside(path)
        try:
            handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except (FileNotFoundError, NotADirectoryError):
            yield None
            return
        except OSError as error:
            raise Unreadable("unreadable") from error
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise Unreadable("not_a_file")
            yield handle
        finally:
            os.close(handle)
