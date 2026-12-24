"""One paragraph asked of a voice and what comes back."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final

from mcc.shared.domain.secrets import looks_secret

PROVIDER: Final = "elevenlabs"
UNIT: Final = "credits"
CREDENTIAL_REF: Final = "ELEVENLABS"
# The limit of the model in use; more is a mistake.
MAX_TEXT: Final = 10_000
# It goes into the path of the request, so no dot, slash or `%`.
_VOICE_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
_MODEL_ID: Final = re.compile(r"[a-z0-9_]{1,64}")
_SETTING: Final = re.compile(r"[a-z_]{1,40}")
_MAX_SEED: Final = 2**32 - 1


@dataclass(frozen=True)
class SpeechRequest:
    """What is sent. The numbers of `voice_settings` go as they were written (`0` is not
    `0.0`); the neighbouring texts only tell the voice how to read, and are not charged."""

    text: str
    voice_id: str
    model_id: str
    voice_settings: Mapping[str, bool | int | float] | None = None
    seed: int | None = None
    previous_text: str | None = None
    next_text: str | None = None


def wrong_field(request: SpeechRequest) -> str | None:
    """The first field that means nothing or looks like a credential."""
    if not _is_text(request.text):
        return "text"
    for name, neighbour in (
        ("previous_text", request.previous_text),
        ("next_text", request.next_text),
    ):
        if neighbour is not None and not _is_text(neighbour):
            return name
    for name, value, shape in (
        ("voice_id", request.voice_id, _VOICE_ID),
        ("model_id", request.model_id, _MODEL_ID),
    ):
        if shape.fullmatch(value) is None or looks_secret(value):
            return name
    seed = request.seed
    if seed is not None and (
        isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= _MAX_SEED
    ):
        return "seed"
    for key, setting in (request.voice_settings or {}).items():
        if (
            _SETTING.fullmatch(key) is None
            or not isinstance(setting, bool | int | float)
            # An `int` is finite, and one too large for a `float` would break the check.
            or (isinstance(setting, float) and not math.isfinite(setting))
        ):
            return "voice_settings"
    return None


def _is_text(value: str) -> bool:
    return (
        bool(value.strip())
        and len(value) <= MAX_TEXT
        and not any("\ud800" <= char <= "\udfff" for char in value)
        and not looks_secret(value)
    )


def body_of(request: SpeechRequest) -> dict[str, Any]:
    """The body sent to the provider: what is optional goes only if it is there."""
    optional = {
        "voice_settings": None if request.voice_settings is None else dict(request.voice_settings),
        "seed": request.seed,
        "previous_text": request.previous_text,
        "next_text": request.next_text,
    }
    return {"text": request.text, "model_id": request.model_id} | {
        key: value for key, value in optional.items() if value is not None
    }


@dataclass(frozen=True)
class Alignment:
    """When each character of the text sounds, in seconds."""

    characters: tuple[str, ...]
    starts_s: tuple[float, ...]
    ends_s: tuple[float, ...]


@dataclass(frozen=True)
class Speech:
    """The paid answer. `body` is the whole response, for whoever stores it."""

    audio: bytes = field(repr=False)
    alignment: Alignment = field(repr=False)
    body: bytes = field(repr=False)
    # What the provider said it charged; None if it did not say it.
    cost: Decimal | None
