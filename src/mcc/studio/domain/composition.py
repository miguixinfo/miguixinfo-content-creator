"""How a composition is put together and told apart (E04-REQ-06, E04-REQ-07).

The page is the one the current system writes (`montar.sh`): the template, then the phrases,
the engine, the declared pieces and the scenes of the video, byte for byte (AD-28).
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from mcc.shared.domain.errors import COMPOSITION_INVALID, CommandError

# The files of the composition folder.
INDEX: Final = "index.html"
AUDIO: Final = "assets/voz.wav"
FONT: Final = "assets/f.woff2"
GSAP: Final = "assets/gsap.min.js"
# Written by the agent in the folder of the video.
SCENES_FILE: Final = "scenes.js"
# The own typeface of a project, under its folder; without it, the one of the studio.
PROJECT_FONT: Final = "library/assets/f.woff2"
# Width, height and resolution of HyperFrames for each format (E04-REQ-07).
SIZES: Final = {"9:16": (1080, 1920, "portrait"), "16:9": (1920, 1080, "landscape")}
# Changes when what goes into the fingerprint, or how, changes.
FINGERPRINT_VERSION: Final = 1
# The last still picture, after the voice ends: the `TAIL_S` of the voice timings.
TAIL_S: Final = 0.3
# What would end or swallow the `<script>` the code goes into.
_ENDS_SCRIPT: Final = re.compile(rb"</script|<!--", re.IGNORECASE)
_PLACE: Final = re.compile(rb"@@([A-Z_]+)@@")


@dataclass(frozen=True)
class Cue:
    """A phrase with its times, as the engine takes it."""

    start_s: float
    end_s: float
    text: str
    paragraph: int
    word_offsets_s: tuple[float, ...]


def invalid(path: str, reason: str, hint: str, **details: object) -> CommandError:
    return CommandError(
        COMPOSITION_INVALID,
        f"No se puede montar la composición: «{path}» {reason}.",
        hint,
        details={"path": path, **details},
    )


def phrases_literal(cues: Sequence[Cue]) -> str:
    """The `T` of the engine. The text is data: no `<` of it reaches the page (E04-REQ-06.2)."""
    rows = [
        [cue.start_s, cue.end_s, cue.text, cue.paragraph, list(cue.word_offsets_s)] for cue in cues
    ]
    return json.dumps(rows, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")


def check_code(path: str, code: bytes) -> None:
    """A piece or the scenes: UTF-8 code that stays inside the `<script>`. It is never run
    here; a browser runs it when the video is drawn."""
    try:
        text = code.decode("utf-8")
    except UnicodeDecodeError:
        raise invalid(path, "no es texto en UTF-8", "Guárdalo en UTF-8.") from None
    if not text.strip():
        raise invalid(path, "está vacío", "Escribe las escenas.")
    if _ENDS_SCRIPT.search(code):
        raise invalid(
            path,
            "contiene `</script` o `<!--`, que cortan la página",
            "Parte la cadena, por ejemplo `'<' + '/script'`.",
        )


def page(
    template: bytes,
    *,
    aspect: str,
    duration_s: float,
    cues: Sequence[Cue],
    engine: bytes,
    pieces: Iterable[bytes],
    scenes: bytes,
) -> bytes:
    width, height, resolution = SIZES[aspect]
    values = {
        b"RESOLUTION": resolution.encode(),
        b"WIDTH": str(width).encode(),
        b"HEIGHT": str(height).encode(),
        b"DURATION": repr(float(duration_s)).encode(),
        # The audio ends before the last still picture.
        b"AUDIO_DURATION": f"{duration_s - TAIL_S:.2f}".encode(),
        b"PHRASES": phrases_literal(cues).encode("utf-8"),
        b"ENGINE": engine,
        # One after another with nothing in between, as `cat` does today.
        b"SCENES": b"".join((*pieces, scenes)),
    }
    # One pass: what is put in is never looked into again.
    return _PLACE.sub(lambda found: values[found[1]], template)


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fingerprint(
    engine: str,
    pieces: Sequence[str],
    aspect: str,
    fps: int,
    inputs: Mapping[str, str],
) -> str:
    """SHA-256 of one canonical JSON document: the declared values and the SHA-256 of each
    input under its logical name. No path, date or order of reading takes part."""
    document = {
        "version": FINGERPRINT_VERSION,
        "engine": engine,
        "pieces": list(pieces),
        "aspect": aspect,
        "fps": fps,
        "inputs": dict(inputs),
    }
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(canonical.encode("ascii"))
