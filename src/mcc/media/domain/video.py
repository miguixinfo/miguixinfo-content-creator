"""What is measured of a video file, and how its sound is brought to the target."""

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from mcc.media.domain.audio import TARGET_LUFS, TOLERANCE_LU, Loudness

# The true peak of a final file (arch, «Sonoridad»): where the limiter aims, and the most
# that may be left after encoding to AAC.
TRUE_PEAK_AIM_DB: Final = -1.5
TRUE_PEAK_MAX_DB: Final = -1.0
# Where the ceiling of the limiter goes when the encoding leaves a peak over the maximum.
_CEILING_AFTER_DB: Final = -1.2
MASTER_PASSES: Final = 5


def nearest_frame(seconds: float, rate: Fraction) -> int:
    """The frame that starts closest to that instant; halfway, the later one."""
    return math.floor(Fraction(seconds) * rate + Fraction(1, 2))


@dataclass(frozen=True)
class VideoStream:
    codec: str
    profile: str
    pix_fmt: str
    width: int
    height: int
    # Exact, as ffprobe says it: `30/1`. `nominal` is that of the stream, `average` the one
    # that its frames really have.
    nominal_rate: str
    average_rate: str
    frames: int
    # Width to height as a player shows it, with rotation and pixel shape applied; None if
    # that cannot be told. `width` and `height` are those of the stored picture.
    shown_aspect: tuple[int, int] | None


@dataclass(frozen=True)
class AudioStream:
    codec: str
    channels: int
    sample_rate: int


@dataclass(frozen=True)
class Probe:
    """The first stream of each kind, and how many there are."""

    video: VideoStream | None
    audio: AudioStream | None
    video_streams: int
    audio_streams: int
    size_bytes: int
    # What the container and each of those streams say they last; None if they say nothing.
    container_duration_s: float | None
    video_duration_s: float | None
    audio_duration_s: float | None


@dataclass(frozen=True)
class Mastered:
    gain_db: float
    ceiling_db: float
    loudness: Loudness


def next_correction(found: Loudness, gain_db: float, ceiling_db: float) -> tuple[float, float]:
    """The gain and ceiling of the next pass; the same ones when nothing is left to correct."""
    if found.integrated_lufs is None:
        return gain_db, ceiling_db
    missing = TARGET_LUFS - found.integrated_lufs
    if abs(missing) >= TOLERANCE_LU:
        gain_db = round(gain_db + missing, 2)
    if found.true_peak_db is not None and found.true_peak_db > TRUE_PEAK_MAX_DB:
        ceiling_db = round(ceiling_db - (found.true_peak_db - _CEILING_AFTER_DB), 2)
    return gain_db, ceiling_db
