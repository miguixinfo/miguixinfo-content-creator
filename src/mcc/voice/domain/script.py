"""What a script says and what it asks the voice for (E04-REQ-02)."""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from mcc.voice.domain.speech import SpeechRequest

SCRIPT_FILE: Final = "script.json"
# Miguel approves every voice (PRD): a new one is a change of the specification. Their names
# in the provider are part of the cache key; they are not secrets.
VOICE_IDS: Final = {"fernando": "dlGxemPxFMTY7iXagmOj", "tony": "851ejYcv2BoNPjrkw93G"}
# The cut of phrases is frozen (AD-16): another cut is `v2`.
PHRASE_SPLIT: Final = "v1"
PHRASE: Final = re.compile(r"[^.?!:,]+[.?!:,]+")
CUT_SIGNS: Final = ".?!:,"


@dataclass(frozen=True)
class Script:
    paragraphs: tuple[str, ...]
    voice: str
    model: str
    settings: Mapping[str, bool | int | float] | None
    speed: int | float | None
    seed: int | None
    single_take: bool


@dataclass(frozen=True)
class ScriptSheet:
    """What a script says about the video it becomes."""

    paragraphs: tuple[str, ...]
    single_take: bool
    aspect: str
    fps: int
    engine: str
    pieces: tuple[str, ...]


def is_plain_text(value: str) -> bool:
    """No control characters, line breaks or halves of a surrogate pair."""
    return not any(unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") for char in value)


def single_take_text(paragraphs: tuple[str, ...]) -> str:
    """The one text of a single take. The keys of the voices already paid depend on it."""
    return " ".join(paragraphs)


def voice_settings(script: Script) -> dict[str, bool | int | float] | None:
    """The settings as written, with the speed among them; numbers are not touched."""
    settings = None if script.settings is None else dict(script.settings)
    if script.speed is not None:
        settings = (settings or {}) | {"speed": script.speed}
    return settings


def speech_requests(script: Script, voice_id: str) -> tuple[SpeechRequest, ...]:
    """What is asked of the provider: one per paragraph, or one for a single take.

    As the current system does, each paragraph goes with its neighbours, which keep the
    intonation and are no part of the key.
    """
    texts = (single_take_text(script.paragraphs),) if script.single_take else script.paragraphs
    return tuple(
        SpeechRequest(
            text,
            voice_id,
            script.model,
            voice_settings(script),
            script.seed,
            texts[at - 1] if at else None,
            texts[at + 1] if at + 1 < len(texts) else None,
        )
        for at, text in enumerate(texts)
    )
