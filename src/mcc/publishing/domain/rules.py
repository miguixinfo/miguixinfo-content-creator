"""The limits of each network (E05-REQ-05), as data, judged on what was measured of the file.

Every broken limit is collected, never only the first. A figure that could not be measured
breaks its limit. The figures are those of the architecture («Publicación y medición»).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from math import gcd
from typing import Final


@dataclass(frozen=True)
class Limits:
    min_duration_s: float
    max_duration_s: float
    # Width and height.
    aspect: tuple[int, int]
    max_bytes: int
    video_codecs: tuple[str, ...]
    max_caption_chars: int
    max_hashtags: int


# 100 MB as the networks count it.
INSTAGRAM: Final = Limits(3.0, 90.0, (9, 16), 100_000_000, ("h264", "hevc"), 2200, 30)

# The ASCII and the full-width number sign, followed by letters, digits or `_`.
_HASHTAG: Final = re.compile(r"[#\uff03]\w+")


@dataclass(frozen=True)
class MediaFacts:
    """What was measured of the file. `None` where it has nothing to say."""

    size_bytes: int
    video_codec: str | None
    width: int | None
    height: int | None
    # Width to height as shown; None if it cannot be told.
    shown_aspect: tuple[int, int] | None
    audio_streams: int
    container_duration_s: float | None
    video_duration_s: float | None


@dataclass(frozen=True)
class Violation:
    rule: str
    limit: str
    measured: str

    def document(self) -> dict[str, str]:
        return {"rule": self.rule, "limit": self.limit, "measured": self.measured}


def text_violations(caption: str | None, limits: Limits) -> list[Violation]:
    text = caption or ""
    found = []
    if not text.strip():
        found.append(Violation("caption_empty", "con texto", "vacío"))
    if len(text) > limits.max_caption_chars:
        limit = f"{limits.max_caption_chars} caracteres"
        found.append(Violation("caption_length", limit, str(len(text))))
    if (count := len(_HASHTAG.findall(text))) > limits.max_hashtags:
        limit = f"{limits.max_hashtags} etiquetas"
        found.append(Violation("hashtags", limit, str(count)))
    return found


def media_violations(media: MediaFacts, limits: Limits) -> list[Violation]:
    found: list[Violation] = []

    def check(rule: str, ok: Callable[[], bool], limit: str, measured: str) -> None:
        if not ok():
            found.append(Violation(rule, limit, measured))

    # Both what the container and the picture say: neither may be out of bounds.
    durations = [d for d in (media.container_duration_s, media.video_duration_s) if d is not None]
    low, high = limits.min_duration_s, limits.max_duration_s
    span = f"de {low:g} a {high:g} s"
    said = " y ".join(f"{d:.3f} s" for d in durations) or "sin duración"
    check("duration", lambda: bool(durations) and low <= min(durations), span, said)
    if durations and max(durations) > high:
        found.append(Violation("duration", span, said))
    wide, tall = limits.aspect
    shown = media.shown_aspect
    check(
        "aspect",
        lambda: shown is not None and min(shown) > 0 and shown[0] * tall == shown[1] * wide,
        f"{wide}:{tall}",
        _measured_shape(media),
    )
    check(
        "video_codec",
        lambda: media.video_codec in limits.video_codecs,
        " o ".join(limits.video_codecs),
        media.video_codec or "sin imagen",
    )
    check("audio", lambda: media.audio_streams > 0, "con sonido", "sin pista de audio")
    check(
        "size",
        lambda: media.size_bytes <= limits.max_bytes,
        f"{limits.max_bytes} bytes",
        f"{media.size_bytes} bytes",
    )
    return found


def _measured_shape(media: MediaFacts) -> str:
    stored = f"{media.width}x{media.height}"
    if media.shown_aspect is None:
        return f"{stored}, sin saber cómo se ve"
    if media.shown_aspect == (media.width, media.height):
        return stored
    common = gcd(*media.shown_aspect) or 1
    return f"{stored}, se ve {':'.join(str(n // common) for n in media.shown_aspect)}"


# The file is not an MP4 that can be measured.
UNREADABLE_MEDIA: Final = Violation("container", "MP4 legible", "no se puede medir")
AI_LABEL: Final = Violation("ai_label", "true en vídeo generado (INV-10)", "false")
