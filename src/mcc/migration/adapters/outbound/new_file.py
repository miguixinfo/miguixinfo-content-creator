"""A new file out of some folders. It never replaces one that is there."""

import contextlib
import os
from collections.abc import Sequence
from pathlib import Path

from mcc.shared.api import OUTPUT_PATH_INVALID, CommandError


class NewFile:
    """The `Destination` of the application."""

    def place(self, target: str, outside: Sequence[str]) -> str:
        try:
            given = Path(target).expanduser().absolute()
            # A link at the end of the path is followed too.
            path = given.resolve()
            parent = path.parent.resolve(strict=True)
            if not parent.is_dir() or path.is_dir():
                raise _refused("not_a_file", "El destino no es un archivo dentro de una carpeta.")
            for folder in (parent, *parent.parents):
                # By identity, as one folder may be reached by two paths.
                if any(Path(other).exists() and folder.samefile(other) for other in outside):
                    raise _refused(
                        "inside_source",
                        "El destino está dentro de la carpeta antigua o del almacén.",
                    )
        except (OSError, RuntimeError, ValueError) as error:
            raise _refused("no_folder", "La carpeta del destino no existe.") from error
        return str(path)

    def write(self, path: str, content: bytes) -> bool:
        target = Path(path)
        try:
            handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        except FileExistsError:
            if _same(target, content):
                return False
            raise _refused("exists", "El destino ya existe y es otro archivo.") from None
        except OSError as error:
            raise _refused("unwritable", "No se puede escribir en el destino.") from error
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(content)
        except OSError as error:
            with contextlib.suppress(OSError):
                target.unlink()
            raise _refused("unwritable", "No se ha podido escribir el archivo.") from error
        return True


def _same(path: Path, content: bytes) -> bool:
    try:
        return path.is_file() and path.read_bytes() == content
    except OSError:
        return False


def _refused(reason: str, message: str) -> CommandError:
    return CommandError(
        OUTPUT_PATH_INVALID,
        message,
        "Indica en `--to` un archivo nuevo, fuera de la carpeta antigua y del almacén.",
        details={"reason": reason},
    )
