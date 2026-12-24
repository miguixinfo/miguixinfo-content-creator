"""A repository with the real `studio/` and invented npm packages, and the voice of a video
written without ffmpeg or a provider."""

import io
import shutil
import wave
from pathlib import Path

from mcc.voice.adapters.outbound.timings_file import timings_bytes
from mcc.voice.domain.speech import Alignment
from mcc.voice.domain.timings import SAMPLE_RATE, Take, Timings, timings

ROOT = Path(__file__).resolve().parents[2]
GSAP = b"/* invented gsap */\n"
FONT = b"invented typeface\n"
FONT_FILE = (
    "node_modules/@fontsource-variable/bricolage-grotesque/files/"
    "bricolage-grotesque-latin-wght-normal.woff2"
)


def repository(folder: Path) -> Path:
    """`folder` with a copy of the studio and two of its packages installed."""
    shutil.copytree(
        ROOT / "studio", folder / "studio", ignore=shutil.ignore_patterns("node_modules")
    )
    for name, content in (("node_modules/gsap/dist/gsap.min.js", GSAP), (FONT_FILE, FONT)):
        path = folder / "studio" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return folder


def wav(samples: int, value: bytes = b"\x00\x00") -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(value * samples)
    return out.getvalue()


def times(paragraphs: list[str]) -> Timings:
    """The times of a voice of 20 letters a second, one take per paragraph."""
    takes = [
        Take(
            Alignment(
                tuple(text),
                tuple(i / 20 for i in range(len(text))),
                tuple((i + 1) / 20 for i in range(len(text))),
            ),
            SAMPLE_RATE * len(text) // 20,
        )
        for text in paragraphs
    ]
    return timings(tuple(paragraphs), False, takes)


def voice(folder: Path, paragraphs: list[str]) -> Timings:
    """`voice/` of a video with the take and the times of those paragraphs."""
    made = times(paragraphs)
    (folder / "voice").mkdir(exist_ok=True)
    (folder / "voice" / "timings.json").write_bytes(timings_bytes(made))
    samples = round((made.duration_s - 0.3) * SAMPLE_RATE)
    (folder / "voice" / "take-01.wav").write_bytes(wav(samples))
    return made
