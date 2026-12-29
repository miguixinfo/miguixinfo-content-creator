"""The render files of a video. An existing one is only ever read (INV-4)."""

import contextlib
import errno
import hashlib
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcc.shared.api import (
    CONTENT_ROOT_NOT_WRITABLE,
    PATH_OUTSIDE_PROJECT,
    RENDER_CHANGED,
    RENDER_NOT_FOUND,
    RENDER_UNREADABLE,
    CommandError,
)
from mcc.workspace.domain.approval import RENDERS, HashedRender, render_path

# How much of a file is read at a time.
_CHUNK = 1 << 20
# What `_copy` and `write` name a file until it is whole.
_TEMPORARY = re.compile(r"\.v[0-9]{3,}\.(mp4|json)\.[a-z0-9_]{8}")


class FileRenders:
    """`folder` is the folder of a video and `path` what its manifest says.

    No part of the way from the folder to the file may be a link (INV-13.3).
    """

    def add(self, folder: str, path: str, source: str, sha256: str) -> None:
        """Copy `source` to a new render, streamed; an existing file is never replaced.

        The source is opened to read only and through no link.
        """
        relative = render_path(path)
        if relative is None:
            raise _outside(path)
        target = Path(folder) / relative
        try:
            if target.resolve() != target:
                raise _outside(str(target))
            if os.path.lexists(target):
                # Left by an import that stopped before writing the manifest.
                if self.digest(folder, path).sha256 != sha256:
                    raise _changed(target)
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy(Path(source), target, sha256)
        except (OSError, RuntimeError) as error:
            raise _unwritable(target) from error

    def sweep(self, folder: str) -> None:
        """Removes the half written files that a killed order left in `renders/`: only
        plain files with our own temporary names, and only if no link leads there."""
        renders = Path(folder) / RENDERS
        with contextlib.suppress(OSError, RuntimeError):
            if renders.resolve() != renders:
                return
            for entry in renders.iterdir():
                if _TEMPORARY.fullmatch(entry.name) and stat.S_ISREG(entry.lstat().st_mode):
                    entry.unlink(missing_ok=True)

    def fingerprint(self, source: str) -> str:
        try:
            with Path(source).open("rb") as file:
                return hashlib.file_digest(file, "sha256").hexdigest()
        except OSError as error:
            raise _unreadable(Path(source)) from error

    def place(self, folder: str, path: str, source: str, sha256: str) -> None:
        target = self._leftover(folder, path)
        try:
            target.unlink(missing_ok=True)
        except OSError as error:
            raise _unwritable(target) from error
        self.add(folder, path, source, sha256)

    def write(self, folder: str, path: str, content: bytes) -> None:
        target = self._leftover(folder, path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
            temporary = Path(name)
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())
                temporary.chmod(0o644)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        except OSError as error:
            raise _unwritable(target) from error

    def _leftover(self, folder: str, path: str) -> Path:
        """Where a new render goes: inside `renders/`, and whatever is there is a plain file."""
        relative = render_path(path)
        if relative is None:
            raise _outside(path)
        target = Path(folder) / relative
        try:
            inside = target.resolve() == target and not target.is_symlink()
            plain = not target.exists() or target.is_file()
        except (OSError, RuntimeError) as error:
            raise _unwritable(target) from error
        if not (inside and plain):
            raise _outside(str(target))
        return target

    def read(self, folder: str, path: str, limit: int) -> bytes | None:
        """A small file beside the renders, opened as they are; None if it is not there, is
        longer than `limit` or cannot be used."""
        try:
            with (
                self._open(folder, path) as (_, handle),
                os.fdopen(handle, "rb", closefd=False) as file,
            ):
                content = file.read(limit + 1)
        except (CommandError, OSError):
            return None
        return content if len(content) <= limit else None

    def locate(self, folder: str, path: str) -> str:
        with self._open(folder, path) as (target, _):
            return str(target)

    def digest(self, folder: str, path: str) -> HashedRender:
        """The SHA-256 of the file and the path that names it, from one opening.

        Refused unless, once hashed, the file has not been touched and its path still
        names it: what was hashed is then what is there.
        """
        with self._open(folder, path) as (target, handle):
            before = _identity(os.fstat(handle))
            hasher = hashlib.sha256()
            try:
                for piece in _chunks(handle):
                    hasher.update(piece)
            except OSError as error:
                raise _unreadable(target) from error
            if _identity(os.fstat(handle)) != before or not _names(target, before):
                raise CommandError(
                    RENDER_CHANGED,
                    f"«{target}» ha cambiado mientras se leía.",
                    "Espera a que termine de escribirse y repite la orden.",
                    details={"path": str(target)},
                )
            return HashedRender(hasher.hexdigest(), str(target))

    @contextmanager
    def _open(self, folder: str, path: str) -> Iterator[tuple[Path, int]]:
        relative = render_path(path)
        if relative is None:
            raise _outside(path)
        target = Path(folder) / relative
        try:
            inside = target.resolve() == target
        except (OSError, RuntimeError, ValueError) as error:
            raise _unreadable(target) from error
        if not inside:
            raise _outside(str(target))
        try:
            # A pipe never blocks, and a link put there just now is not followed.
            handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except (FileNotFoundError, NotADirectoryError) as error:
            raise CommandError(
                RENDER_NOT_FOUND,
                f"No existe el render «{target}».",
                "Comprueba el almacén o vuelve a renderizar.",
                details={"path": str(target)},
            ) from error
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise _outside(str(target)) from error
            raise _unreadable(target) from error
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise _unreadable(target)
            yield target, handle
        finally:
            os.close(handle)


def _copy(source: Path, target: Path, sha256: str) -> None:
    """Write aside and swap in only what has the expected fingerprint."""
    try:
        handle = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        raise _unreadable(source) from error
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise _unreadable(source)
        output, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
        temporary = Path(name)
        try:
            hasher = hashlib.sha256()
            with os.fdopen(output, "wb") as file:
                for piece in _chunks(handle):
                    hasher.update(piece)
                    file.write(piece)
                file.flush()
                os.fsync(file.fileno())
            if hasher.hexdigest() != sha256:
                raise _changed(source)
            temporary.chmod(0o644)
            if os.path.lexists(target):
                raise _changed(target)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    finally:
        os.close(handle)


def _unwritable(target: Path) -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        f"No se puede copiar el render a «{target}».",
        "Revisa los permisos y el espacio del almacén.",
        details={"path": str(target)},
    )


def _changed(path: Path) -> CommandError:
    return CommandError(
        RENDER_CHANGED,
        f"«{path}» no tiene el contenido esperado; no se ha sustituido nada.",
        "Comprueba el archivo y repite la orden.",
        details={"path": str(path)},
    )


def _chunks(handle: int) -> Iterator[bytes]:
    while piece := os.read(handle, _CHUNK):
        yield piece


def _identity(status: os.stat_result) -> tuple[int, int, int, int, int]:
    """Which file it is and when it last changed; the change time cannot be set back."""
    return (
        status.st_dev,
        status.st_ino,
        status.st_size,
        status.st_mtime_ns,
        status.st_ctime_ns,
    )


def _names(target: Path, identity: tuple[int, int, int, int, int]) -> bool:
    """Whether the path still leads, through no link, to the file that was read."""
    try:
        if target.resolve() != target:
            return False
        return _identity(target.stat(follow_symlinks=False)) == identity
    except (OSError, RuntimeError):
        return False


def _outside(path: str) -> CommandError:
    return CommandError(
        PATH_OUTSIDE_PROJECT,
        "La ruta de un render sale de la carpeta `renders` de su vídeo.",
        "Quita los enlaces o las rutas que salgan de ella.",
        details={"path": path.encode("utf-8", "backslashreplace").decode("utf-8")},
    )


def _unreadable(target: Path) -> CommandError:
    return CommandError(
        RENDER_UNREADABLE,
        f"No se puede leer el render «{target}».",
        "Comprueba que es un archivo corriente y que hay permiso de lectura.",
        details={"path": str(target)},
    )
