"""The voice cache: `shared/voice-cache/`, paid content that is added to and never changed."""

import contextlib
import fcntl
import os
import stat
import tempfile
from pathlib import Path

from mcc.shared.api import CONTENT_ROOT_NOT_WRITABLE, VOICE_CACHE_INVALID, CommandError
from mcc.voice.domain.cache import MAX_ENTRY_BYTES, BrokenEntry, CachedVoice, read_entry


class FileVoiceCache:
    """`folder` is below the resolved store; no part of it, nor an entry, may be a link."""

    def __init__(self, folder: str) -> None:
        self._folder = Path(folder)

    def read(self, name: str, text: str) -> CachedVoice | None:
        """None only if there is no entry: anything else in its place stops the order, so
        that a voice already paid is never asked for again (E04-REQ-02.4)."""
        path = self._folder / name
        content = self._content(path)
        if content is None:
            return None
        try:
            return read_entry(content, text)
        except BrokenEntry as error:
            raise _invalid(path, str(error)) from error

    def require_writable(self) -> None:
        """Creates the folder and a file in it, and takes the file away."""
        try:
            self._require_folder(self._folder)
            self._folder.mkdir(parents=True, exist_ok=True)
            self._require_folder(self._folder)
            handle, temporary = tempfile.mkstemp(dir=self._folder, prefix=".probe.")
            os.close(handle)
            Path(temporary).unlink()
        except OSError as error:
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                f"La caché de voz «{self._folder}» no admite escritura: no se paga nada.",
                "Revisa los permisos y el espacio del almacén.",
                details={"path": str(self._folder)},
            ) from error

    def write(self, name: str, text: str, body: bytes) -> bool:
        """Keeps the whole answer as it arrived; False if there was one already.

        What was paid is stored even if it could not be read back. An existing entry is
        never replaced: it has to be a good one, or the order stops.
        """
        path = self._folder / name
        try:
            # Before and after: nothing is created through a link.
            self._require_folder(path)
            self._folder.mkdir(parents=True, exist_ok=True)
            self._require_folder(path)
            handle, temporary = tempfile.mkstemp(dir=self._folder, prefix=f".{name}.")
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(body)
                    file.flush()
                    os.fsync(file.fileno())
                Path(temporary).chmod(0o644)
                if not _add(Path(temporary), path):
                    self.read(name, text)
                    return False
                _sync(self._folder)
            finally:
                Path(temporary).unlink(missing_ok=True)
        except OSError as error:
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                f"No se puede guardar la voz en «{path}».",
                "Revisa los permisos y el espacio del almacén.",
                details={"path": str(path)},
            ) from error
        return True

    def _require_folder(self, path: Path) -> None:
        try:
            direct = self._folder.resolve() == self._folder
        except (OSError, RuntimeError) as error:
            raise _invalid(path, "no se puede llegar a su carpeta") from error
        if not direct:
            raise _invalid(path, "su carpeta pasa por un enlace")

    def _content(self, path: Path) -> bytes | None:
        self._require_folder(path)
        try:
            handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise _invalid(path, "no se puede leer o es un enlace") from error
        # Before `fdopen`, which raises on a folder.
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            os.close(handle)
            raise _invalid(path, "no es un archivo corriente")
        with os.fdopen(handle, "rb") as file:
            try:
                content = file.read(MAX_ENTRY_BYTES + 1)
            except OSError as error:
                raise _invalid(path, "no se puede leer") from error
        if len(content) > MAX_ENTRY_BYTES:
            raise _invalid(path, "es demasiado grande")
        return content


def _add(temporary: Path, target: Path) -> bool:
    """Put the whole file in place only if nothing is there."""
    try:
        os.link(temporary, target)
    except FileExistsError:
        return False
    except OSError:
        # A file system without hard links: the voice is paid and still has to be kept.
        return _add_locked(temporary, target)
    return True


def _add_locked(temporary: Path, target: Path) -> bool:
    """Looking and renaming under a lock on the folder, so that only one writer wins. The
    rename is atomic: a reader sees the whole file or none."""
    handle = os.open(target.parent, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if os.path.lexists(target):
            return False
        temporary.replace(target)
        return True
    finally:
        # Closing it releases the lock.
        os.close(handle)


def _sync(folder: Path) -> None:
    # Not every file system syncs folders; the entry is there all the same.
    with contextlib.suppress(OSError):
        handle = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


def _invalid(path: Path, reason: str) -> CommandError:
    return CommandError(
        VOICE_CACHE_INVALID,
        f"La voz guardada «{path}» no sirve: {reason}.",
        # Whether something was paid is for whoever asked to say: the cache cannot know.
        "Recupera una copia buena o apártala a mano antes de volver a pagarla.",
        details={"path": str(path)},
    )
