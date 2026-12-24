"""The quality control of a final render against its output profile (E04-REQ-10 and 11).

The profiles live here. Every reason is found and said, not only the first one.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from mcc.shared.domain.errors import MANIFEST_INVALID, CommandError
from mcc.studio.domain.composition import TAIL_S


@dataclass(frozen=True)
class Profile:
    name: str
    width: int
    height: int
    fps: int = 30
    video_codec: str = "h264"
    h264_profiles: tuple[str, ...] = ("High", "Main", "Constrained Baseline", "Baseline")
    pix_fmt: str = "yuv420p"
    audio_codec: str = "aac"
    channels: tuple[int, ...] = (1, 2)
    sample_rates: tuple[int, ...] = (44_100, 48_000)
    target_lufs: float = -14.0
    loudness_tolerance_lu: float = 1.0
    max_true_peak_db: float = -1.0
    # 100 MB as the networks count it.
    max_bytes: int = 100_000_000


PROFILES: Final = {
    "vertical-1080p": Profile("vertical-1080p", 1080, 1920),
    "horizontal-1080p": Profile("horizontal-1080p", 1920, 1080),
}
_BY_ASPECT: Final = {"9:16": "vertical-1080p", "16:9": "horizontal-1080p"}


@dataclass(frozen=True)
class Measures:
    """What was measured of a file. `None` where there is no such stream or nothing to say."""

    bytes: int
    video_streams: int
    audio_streams: int
    video_codec: str | None
    video_profile: str | None
    pix_fmt: str | None
    width: int | None
    height: int | None
    # Exact rationals, as `30/1`.
    nominal_rate: str | None
    average_rate: str | None
    frames: int | None
    duration_s: float | None
    container_duration_s: float | None
    video_duration_s: float | None
    audio_duration_s: float | None
    audio_codec: str | None
    channels: int | None
    sample_rate: int | None
    integrated_lufs: float | None
    true_peak_dbtp: float | None


@dataclass(frozen=True)
class QualityFailure:
    code: str
    message: str


def profile_for(path: str, output_profile: str | None, aspect: str) -> Profile:
    """`defaults.output_profile` of the project; empty, that of the format of the video."""
    name = output_profile or _BY_ASPECT[aspect]
    if name not in PROFILES:
        raise CommandError(
            MANIFEST_INVALID,
            f"El proyecto pide en `defaults.output_profile` un perfil que no existe. Hay: "
            f"{', '.join(PROFILES)}.",
            "Déjalo en `null` o pon uno de esos.",
            details={"path": path, "field": "/defaults/output_profile"},
        )
    return PROFILES[name]


def expected_frames(duration_s: float, fps: int) -> int:
    """The duration of the timings taken to the next frame, as HyperFrames does."""
    # The margin keeps 2.1 s at 30 fps in 63 frames and not 64.
    return math.ceil(duration_s * fps - 1e-6)


def judge(
    found: Measures, profile: Profile, duration_s: float, fps: int
) -> tuple[QualityFailure, ...]:
    """Every way in which the file is not what the profile and the timings ask."""
    failures: list[QualityFailure] = []

    def fail(code: str, message: str) -> None:
        failures.append(QualityFailure(code, message))

    if found.video_streams != 1 or found.frames is None:
        fail("VIDEO_STREAM", f"tiene {found.video_streams} pistas de imagen y debe tener una")
    else:
        wanted = expected_frames(duration_s, fps)
        if abs(found.frames - wanted) > 1:
            fail("DURATION", f"tiene {found.frames} fotogramas y se esperaban {wanted}")
        if (found.width, found.height) != (profile.width, profile.height):
            fail(
                "RESOLUTION",
                f"mide {found.width}x{found.height} y no {profile.width}x{profile.height}",
            )
        rates = (found.nominal_rate, found.average_rate)
        if any(_rate(rate) != profile.fps for rate in rates):
            fail("FRAME_RATE", f"va a {' y '.join(map(str, rates))} y no a {profile.fps} fps")
        if found.video_codec != profile.video_codec:
            fail("VIDEO_CODEC", f"la imagen es {found.video_codec} y no {profile.video_codec}")
        elif found.video_profile not in profile.h264_profiles:
            fail("VIDEO_PROFILE", f"el perfil de H.264 es {found.video_profile}")
        if found.pix_fmt != profile.pix_fmt:
            fail("PIXEL_FORMAT", f"los píxeles son {found.pix_fmt} y no {profile.pix_fmt}")
    _judge_lengths(found, expected_frames(duration_s, fps) / fps, duration_s - TAIL_S, fps, fail)
    if found.audio_streams != 1:
        reason = "no tiene audio" if found.audio_streams == 0 else "tiene varias pistas de audio"
        fail("AUDIO_STREAM", reason)
    if found.audio_streams:
        if found.audio_codec != profile.audio_codec:
            fail("AUDIO_CODEC", f"el audio es {found.audio_codec} y no {profile.audio_codec}")
        if found.channels not in profile.channels:
            fail("AUDIO_CHANNELS", f"el audio tiene {found.channels} canales")
        if found.sample_rate not in profile.sample_rates:
            fail("SAMPLE_RATE", f"el audio va a {found.sample_rate} Hz")
        _judge_volume(found, profile, fail)
    if found.bytes > profile.max_bytes:
        fail("FILE_SIZE", f"pesa {found.bytes} bytes y el máximo es {profile.max_bytes}")
    return tuple(failures)


def _judge_lengths(
    found: Measures,
    expected_s: float,
    voice_s: float,
    fps: int,
    fail: Callable[[str, str], None],
) -> None:
    """What the frames do not show: the file and its sound, to within one frame."""
    # What ffprobe rounds is not one frame more.
    frame = 1 / fps + 1e-6
    lasts = found.container_duration_s
    if lasts is None or lasts - expected_s > frame:
        fail("CONTAINER_DURATION", f"el archivo dura {lasts} s y se esperaban {expected_s:.3f}")
    if not found.audio_streams:
        return
    sound, picture = found.audio_duration_s, found.video_duration_s
    if sound is None or voice_s - sound > frame:
        fail("AUDIO_DURATION", f"el audio dura {sound} s y la voz {voice_s:.3f}")
    elif picture is not None and sound - picture > frame:
        fail("AUDIO_DURATION", f"el audio dura {sound} s y la imagen {picture}")


def _judge_volume(found: Measures, profile: Profile, fail: Callable[[str, str], None]) -> None:
    loud, peak = found.integrated_lufs, found.true_peak_dbtp
    if loud is None:
        fail("LOUDNESS", "no se puede medir el volumen: es silencio o es muy corto")
    elif abs(loud - profile.target_lufs) > profile.loudness_tolerance_lu + 1e-9:
        fail("LOUDNESS", f"suena a {loud} LUFS y el perfil pide {profile.target_lufs}")
    if peak is not None and peak > profile.max_true_peak_db:
        fail("TRUE_PEAK", f"el pico real es {peak} dBTP y el máximo {profile.max_true_peak_db}")


def _rate(rate: str | None) -> Fraction | None:
    try:
        return None if rate is None else Fraction(rate)
    except (ValueError, ZeroDivisionError):
        return None
