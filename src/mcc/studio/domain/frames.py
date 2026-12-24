"""Which seconds are looked at and what the code can see wrong in them (E04-REQ-08).

Whether a picture is good is for who looks at it; here only what needs no judgement.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final

from mcc.shared.domain.secrets import shown

# The family the template declares for the subtitles and the scenes.
FONT_FAMILY: Final = "Bri"
# The frames of one sheet, and the sheets of one composition.
MAX_FRAMES: Final = 200
MAX_PAGES: Final = 50
QA: Final = "qa"
NOTE_FILE: Final = "frames-review.json"
SHEET_NAME: Final = re.compile(r"sheet-v(\d{3,9})\.jpg", re.ASCII)
_MESSAGE: Final = 200
_NOT_REPEATABLE: Final = (
    "el mismo segundo da dos imágenes: depende del azar, del reloj o de lo dibujado antes "
    "(`lineCap`, `setLineDash` y demás estado del lienzo que una escena no fija)"
)


class Reviewer(StrEnum):
    """Who looked. A note, not a permission: approving is another step."""

    AGENT = "agent"
    OWNER = "owner"


@dataclass(frozen=True)
class PageError:
    # `page`: thrown by the page; `console`: written as an error.
    kind: str
    message: str
    # None while the page was loading.
    second: float | None


@dataclass(frozen=True)
class Remote:
    """Something asked of outside the composition, and blocked."""

    url: str
    second: float | None


@dataclass(frozen=True)
class Observed:
    """One frame as the browser drew it."""

    second: float
    canvas: tuple[int, int]
    # Every pixel of the same colour.
    uniform: bool
    # Drawn again in a new page, after other seconds, it came out the same.
    repeatable: bool


@dataclass(frozen=True)
class Observation:
    timeline: bool
    font_loaded: bool
    errors: tuple[PageError, ...]
    remote: tuple[Remote, ...]
    frames: tuple[Observed, ...]


@dataclass(frozen=True)
class Failure:
    code: str
    second: float | None
    message: str


@dataclass(frozen=True)
class SheetRecord:
    """`qa/sheet-vNNN.json`: what the sheet beside it shows."""

    project_id: str
    video_id: str
    fingerprint: str
    sheet_sha256: str
    seconds: tuple[float, ...]


@dataclass(frozen=True)
class Reviewed:
    """One of the sheets that were looked at."""

    # `qa/sheet-vNNN.jpg`
    sheet: str
    sheet_sha256: str


@dataclass(frozen=True)
class ReviewNote:
    """`qa/frames-review.json`: who looked at which sheets of which composition."""

    project_id: str
    video_id: str
    reviewed_by: Reviewer
    reviewed_at: str
    fingerprint: str
    sheets: tuple[Reviewed, ...]


def pages(seconds: Sequence[float], size: int) -> tuple[tuple[float, ...], ...]:
    """The seconds of each sheet, in contiguous ranges."""
    return tuple(tuple(seconds[start : start + size]) for start in range(0, len(seconds), size))


def happened(at: str, now: str) -> bool:
    """A time in UTC that is not in the future."""
    try:
        said, clock = datetime.fromisoformat(at), datetime.fromisoformat(now)
        return said.utcoffset() == clock.utcoffset() and said <= clock
    except (TypeError, ValueError):
        return False


def frame_seconds(phrases: Iterable[tuple[float, float]]) -> tuple[float, ...]:
    """Two thirds into each phrase, when its text is already written."""
    return tuple(round((start + 2 * end) / 3, 3) for start, end in phrases)


def covers(seconds: Sequence[float], phrases: Sequence[float]) -> bool:
    return set(phrases) <= set(seconds)


def judge(seen: Observation, width: int, height: int) -> tuple[Failure, ...]:
    found: list[Failure] = []
    if not seen.timeline:
        found.append(Failure("NO_TIMELINE", None, "la página no llega a `montar()`"))
    if not seen.font_loaded:
        found.append(
            Failure("FONT_NOT_LOADED", None, f"la tipografía «{FONT_FAMILY}» no se ha cargado")
        )
    for error in seen.errors:
        code = "PAGE_ERROR" if error.kind == "page" else "CONSOLE_ERROR"
        found.append(Failure(code, error.second, _safe(error.message)))
    for asked in seen.remote:
        found.append(Failure("NETWORK_REQUEST", asked.second, _safe(asked.url)))
    for frame in seen.frames:
        if frame.canvas != (width, height):
            drawn = "x".join(map(str, frame.canvas))
            found.append(
                Failure("FRAME_SIZE", frame.second, f"el lienzo mide {drawn}, no {width}x{height}")
            )
        if frame.uniform:
            found.append(Failure("EMPTY_FRAME", frame.second, "el fotograma es de un solo color"))
        if not frame.repeatable:
            found.append(Failure("NOT_REPEATABLE", frame.second, _NOT_REPEATABLE))
    return tuple(found)


def _safe(text: str) -> str:
    """Written by the page: shortened, without control characters or anything secret."""
    return "".join(c if c.isprintable() else "?" for c in shown(text))[:_MESSAGE]
