"""Raw audio: mono samples of 32-bit floats at 44,100 Hz, and what a take is written as."""

import io
import wave
from array import array
from dataclasses import dataclass, field
from typing import Final

SAMPLE_RATE: Final = 44_100
# The rate speech recognisers listen at.
LISTEN_RATE: Final = 16_000
BYTES_PER_SAMPLE: Final = 4
# The volume of every voice (arch, «Sonoridad»), as `voz.py` has it.
TARGET_LUFS: Final = -14.0
# The limiter holds the samples here; the true peak between them may go a little higher.
PEAK_DB: Final = -1.5
TOLERANCE_LU: Final = 0.3
# The limiter takes a little volume away, so it is corrected a few times.
PASSES: Final = 4
# Further off than this is worth telling: the current system often ends 0.3 away.
WARNING_LU: Final = 0.5


@dataclass(frozen=True)
class Loudness:
    """None: too short or too quiet to be measured."""

    integrated_lufs: float | None
    true_peak_db: float | None


@dataclass(frozen=True)
class Levelled:
    samples: bytes = field(repr=False)
    loudness: Loudness
    # The gain applied to what came in.
    gain_db: float

    @property
    def on_target(self) -> bool:
        """Whether the volume is near enough to the target not to say anything."""
        found = self.loudness.integrated_lufs
        return found is not None and abs(TARGET_LUFS - found) <= WARNING_LU


def wav_bytes(samples: bytes) -> bytes:
    """A mono 16-bit WAV, with the numbers of the current system.

    Cut at full scale, multiplied in 32 bits (the array rounds as it does there) and
    truncated towards zero.
    """
    scaled = array("f", (min(max(value, -1.0), 1.0) * 32767 for value in array("f", samples)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(array("h", map(int, scaled)).tobytes())
    return buffer.getvalue()
