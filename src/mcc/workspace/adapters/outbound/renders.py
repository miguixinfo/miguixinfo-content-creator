"""The render files of a video. They are only ever read (INV-4)."""

import errno
import hashlib
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcc.shared.api import (
    PATH_OUTSIDE_PROJECT,
    RENDER_CHANGED,
    RENDER_NOT_FOUND,
    RENDER_UNREADABLE,
    CommandError,
)
from mcc.workspace.domain.approval import HashedRender, render_path

# How much of a file is read at a time.
_CHUNK = 1 << 20


class FileRenders:
    """`folder` is the folder of a video and `path` what its manifest says.

    No part of the way from the folder to the file may be a link (INV-13.3).
    """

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
