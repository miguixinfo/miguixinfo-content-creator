"""The files a composition is made of, read through no link. Nothing here writes."""

import io
import os
import stat
import wave
from pathlib import Path

from mcc.studio.domain.composition import invalid

_LINK = "es o pasa por un enlace, no es un archivo o no se puede leer"
_HINT = "Deja un archivo corriente dentro de la carpeta, sin enlaces."


def read_plain(folder: str, name: str, limit: int) -> bytes | None:
    """`name` under `folder`; None if it is not there."""
    path = Path(folder) / name
    try:
        if path.parent.resolve() != path.parent:
            raise invalid(str(path), _LINK, _HINT)
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except (OSError, RuntimeError) as error:
        raise invalid(str(path), _LINK, _HINT) from error
    # Before `fdopen`, which raises on a folder.
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise invalid(str(path), _LINK, _HINT)
    with os.fdopen(handle, "rb") as file:
        try:
            content = file.read(limit + 1)
        except OSError as error:
            raise invalid(str(path), _LINK, _HINT) from error
    if len(content) > limit:
        raise invalid(str(path), f"pasa de {limit // 1024} KiB", "Redúcelo.")
    return content


class VideoFiles:
    def read(self, folder: str, name: str, limit: int) -> bytes | None:
        return read_plain(folder, name, limit)

    def wav_seconds(self, path: str, content: bytes) -> float:
        try:
            with wave.open(io.BytesIO(content)) as audio:
                frames, rate = audio.getnframes(), audio.getframerate()
                whole = len(audio.readframes(frames)) == (
                    frames * audio.getnchannels() * audio.getsampwidth()
                )
        except (wave.Error, EOFError):
            whole, frames, rate = False, 0, 0
        if not whole or rate <= 0:
            raise invalid(path, "no es un WAV completo", "Rehaz la voz con `mcc voice take`.")
        return float(frames) / float(rate)
