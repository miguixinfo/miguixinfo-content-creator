"""ffmpeg over pipes only: it is given bytes and gives bytes, and opens no file or URL.

The same input gives the same output with the same build of ffmpeg on the same kind of
processor; another one may differ in the last bits.
"""

import math
import os
import re
import shutil
import subprocess
from array import array
from pathlib import Path
from typing import Final

from mcc.media.domain.audio import (
    BYTES_PER_SAMPLE,
    LISTEN_RATE,
    PEAK_DB,
    SAMPLE_RATE,
    Loudness,
)
from mcc.shared.api import AUDIO_TOOL_FAILED, TOOL_MISSING, CommandError

# Far above the longest text a voice is asked for; it bounds what is kept in memory.
MAX_SECONDS: int = 1800
TIMEOUT_S: Final = 300.0
# Only the pipe: no file, no URL, whatever the input says.
_INPUT: Final = ("-protocol_whitelist", "pipe")
_RAW: Final = ("-f", "f32le", "-ac", "1", "-ar", str(SAMPLE_RATE))
# Below this the meter says nothing: it is its own floor.
_FLOOR_LUFS: Final = -70.0
_INTEGRATED: Final = re.compile(r"\bI:\s+(-?[0-9]+(?:\.[0-9]+)?) LUFS")
_PEAK: Final = re.compile(r"\bPeak:\s+(-?[0-9]+(?:\.[0-9]+)?) dBFS")


def parse_loudness(said: str) -> Loudness | None:
    """The summary that `ebur128` leaves in the log; None if it is not there."""
    integrated = _INTEGRATED.findall(said)
    if not integrated:
        return None
    loud = float(integrated[-1])
    peak = _PEAK.findall(said)
    return Loudness(None if loud <= _FLOOR_LUFS else loud, float(peak[-1]) if peak else None)


class AudioError(Exception):
    """An audio that cannot be decoded. It never carries what ffmpeg said."""


class Ffmpeg:
    def __init__(self) -> None:
        self._found: str | None = None

    def require(self) -> str:
        """The executable, looked for once."""
        if self._found is None:
            found = shutil.which("ffmpeg")
            if found is None:
                raise CommandError(
                    TOOL_MISSING,
                    "Falta `ffmpeg`, que hace falta para el audio.",
                    "Instálalo y compruébalo con `mcc doctor --profile studio`.",
                    details={"missing": ["ffmpeg"]},
                )
            self._found = str(Path(found).absolute())
        return self._found

    def decode(self, content: bytes) -> bytes:
        """The samples of an MP3, as the current system decodes it."""
        done = self._run(
            ["-v", "error", *_INPUT, "-f", "mp3", "-i", "pipe:0"],
            ["-t", str(MAX_SECONDS), *_RAW, "pipe:1"],
            content,
        )
        if done.returncode != 0 or not done.stdout or len(done.stdout) % BYTES_PER_SAMPLE:
            raise AudioError("no se puede decodificar como MP3")
        if len(done.stdout) >= MAX_SECONDS * SAMPLE_RATE * BYTES_PER_SAMPLE:
            raise AudioError(f"dura más de {MAX_SECONDS} segundos")
        return done.stdout

    def listen(self, wav: bytes) -> bytes:
        """The samples of a WAV at the rate of speech recognisers, mono."""
        done = self._checked(
            ["-v", "error", *_INPUT, "-f", "wav", "-i", "pipe:0"],
            ["-t", str(MAX_SECONDS), "-f", "f32le", "-ac", "1", "-ar", str(LISTEN_RATE), "pipe:1"],
            wav,
        )
        return done.stdout

    def measure(self, samples: bytes) -> Loudness:
        done = self._checked(
            ["-nostats", *_INPUT, *_RAW, "-i", "pipe:0"],
            # `framelog=verbose` leaves only the summary in the log.
            ["-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
            samples,
        )
        found = parse_loudness(done.stderr.decode("utf-8", "replace"))
        if found is None:
            raise _failed()
        return found

    def limit(self, samples: bytes, gain_db: float) -> bytes:
        limit = 10 ** (PEAK_DB / 20)
        chain = f"volume={gain_db:.2f}dB,alimiter=limit={limit:.4f}:level=0:latency=1"
        done = self._checked(
            ["-v", "error", *_INPUT, *_RAW, "-i", "pipe:0"],
            ["-af", chain, *_RAW, "pipe:1"],
            samples,
        )
        return done.stdout

    def self_test(self) -> None:
        """Measures and limits half a second of tone, with the chain that levels the voices:
        a filter can be listed and still refuse an option."""
        period = array("f", (0.1 * math.sin(2 * math.pi * i / 100) for i in range(100)))
        tone = period.tobytes() * (SAMPLE_RATE // 200)
        self.require()
        try:
            self.measure(tone)
            limited = self.limit(tone, 0.0)
        except CommandError as error:
            raise _unfit() from error
        if len(limited) != len(tone):
            raise _unfit()

    def _checked(
        self, source: list[str], target: list[str], content: bytes
    ) -> subprocess.CompletedProcess[bytes]:
        done = self._run(source, target, content)
        if done.returncode != 0:
            raise _failed()
        return done

    def _run(
        self, source: list[str], target: list[str], content: bytes
    ) -> subprocess.CompletedProcess[bytes]:
        command = [self.require(), "-nostdin", "-hide_banner", *source, *target]
        try:
            return subprocess.run(
                command,
                input=content,
                capture_output=True,
                timeout=TIMEOUT_S,
                check=False,
                # Nothing of the environment changes what it does, such as `FFREPORT`.
                env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"},
            )
        except (OSError, subprocess.TimeoutExpired):
            raise _failed() from None


def _unfit() -> CommandError:
    return CommandError(
        AUDIO_TOOL_FAILED,
        "Este `ffmpeg` no puede igualar el volumen de una voz.",
        "No se ha pagado nada. Instala un ffmpeg reciente y compruébalo con "
        "`mcc doctor --profile studio`.",
    )


def _failed() -> CommandError:
    """What ffmpeg wrote is not repeated: it can hold names of files and their content."""
    return CommandError(
        AUDIO_TOOL_FAILED,
        "`ffmpeg` no ha podido tratar el audio.",
        "Compruébalo con `mcc doctor --profile studio` y repite: lo pagado ya está guardado.",
    )
