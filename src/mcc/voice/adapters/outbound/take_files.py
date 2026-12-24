"""`voice/` of a video: what is made from the cache, and can be made again from it."""

import os
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from mcc.shared.api import CONTENT_ROOT_NOT_WRITABLE, MANIFEST_INVALID, CommandError

VOICE_FOLDER: Final = "voice"
# Far above the longest voice (30 minutes of 16-bit audio).
MAX_BYTES: Final = 200 * 1024 * 1024


class VoiceFolder:
    """Writes only inside `voice/` of the folder given, through no link."""

    def require_writable(self, folder: str) -> None:
        path = self._made(folder)
        try:
            handle, temporary = tempfile.mkstemp(dir=path, prefix=".probe.")
            os.close(handle)
            Path(temporary).unlink()
        except OSError as error:
            raise _unwritable(path) from error

    def write(self, folder: str, files: Mapping[str, bytes]) -> bool:
        """All of them are written aside first and then put in place one after another."""
        path = self._made(folder)
        aside: list[tuple[Path, Path]] = []
        try:
            for name, content in files.items():
                target = path / name
                if _same(target, content):
                    continue
                handle, temporary = tempfile.mkstemp(dir=path, prefix=f".{name}.")
                aside.append((Path(temporary), target))
                with os.fdopen(handle, "wb") as file:
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())
                Path(temporary).chmod(0o644)
            for temporary_path, target in aside:
                temporary_path.replace(target)
        except OSError as error:
            raise _unwritable(path) from error
        finally:
            for temporary_path, _ in aside:
                temporary_path.unlink(missing_ok=True)
        return bool(aside)

    def read(self, folder: str, name: str) -> bytes | None:
        """None if it is not there; a link or anything but a plain file is refused."""
        video = Path(folder)
        path = video / VOICE_FOLDER / name
        try:
            if path.parent.resolve() != path.parent:
                raise _unreadable(path)
            handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        except (OSError, RuntimeError) as error:
            raise _unreadable(path) from error
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            os.close(handle)
            raise _unreadable(path)
        with os.fdopen(handle, "rb") as file:
            content = file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise _unreadable(path)
        return content

    def _made(self, folder: str) -> Path:
        video = Path(folder)
        path = video / VOICE_FOLDER
        try:
            if video.resolve() != video:
                raise _unwritable(path)
            path.mkdir(exist_ok=True)
            if path.resolve() != path or not path.is_dir():
                raise _unwritable(path)
        except (OSError, RuntimeError) as error:
            raise _unwritable(path) from error
        return path


def _same(target: Path, content: bytes) -> bool:
    """Whether the file is there with that content; anything but a plain file is refused."""
    try:
        found = target.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(found.st_mode):
        raise _unwritable(target)
    return found.st_size == len(content) and target.read_bytes() == content


def _unreadable(path: Path) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"No se puede leer «{path}»: hay un enlace, no es un archivo o faltan permisos.",
        "Revisa la carpeta del vídeo.",
        details={"path": str(path)},
    )


def _unwritable(path: Path) -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        f"No se puede escribir la voz del vídeo en «{path}»: hay un enlace o faltan permisos.",
        "Revisa la carpeta del vídeo; lo ya pagado está guardado en la caché.",
        details={"path": str(path)},
    )
