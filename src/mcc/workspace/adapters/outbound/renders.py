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
from mcc.workspace.domain.approval import render_path


class FileRenders:
    """`folder` is the folder of a video and `path` what its manifest says.

    No part of the way from the folder to the file may be a link (INV-13.3).
    """

    def locate(self, folder: str, path: str) -> str:
        with self._open(folder, path) as (target, _):
            return str(target)

    def digest(self, folder: str, path: str) -> str:
        """The SHA-256 of the file, read in pieces; refused if it changes meanwhile."""
        with self._open(folder, path) as (target, handle):
            before = _identity(os.fstat(handle))
            with os.fdopen(handle, "rb", closefd=False) as file:
                try:
                    result = hashlib.file_digest(file, "sha256").hexdigest()
                except OSError as error:
                    raise _unreadable(target) from error
            if _identity(os.fstat(handle)) != before:
                raise CommandError(
                    RENDER_CHANGED,
                    f"«{target}» ha cambiado mientras se leía.",
                    "Espera a que termine de escribirse y repite la orden.",
                    details={"path": str(target)},
                )
            return result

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


def _identity(status: os.stat_result) -> tuple[int, int]:
    return status.st_size, status.st_mtime_ns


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
