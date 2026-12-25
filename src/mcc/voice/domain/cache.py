"""The key and the shape of a paid voice. Both are frozen contracts (AD-16)."""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Final

from mcc.voice.domain.speech import Alignment, SpeechRequest, body_of

KEY_LENGTH: Final = 16
# The same as the largest answer the provider is read for.
MAX_ENTRY_BYTES: Final = 32 * 1024 * 1024
# No voice is ten hours long; it also keeps every time a `float` can hold.
_MAX_SECONDS: Final = 36_000


def cache_key(request: SpeechRequest) -> str:
    """The formula of the current system, byte by byte.

    The neighbouring texts are left out. The defaults of `json.dumps` are part of it: non
    ASCII text is escaped and `0` is not `0.0`.
    """
    body = body_of(request)
    body.pop("previous_text", None)
    body.pop("next_text", None)
    written = json.dumps([request.voice_id, body], sort_keys=True)
    return hashlib.sha256(written.encode()).hexdigest()[:KEY_LENGTH]


def entry_name(voice: str, request: SpeechRequest) -> str:
    return f"{voice}-{cache_key(request)}.json"


@dataclass(frozen=True)
class CachedVoice:
    audio: bytes = field(repr=False)
    alignment: Alignment = field(repr=False)


class BrokenEntry(ValueError):
    """Why a stored voice cannot be trusted; the message is for people."""


def read_entry(content: bytes, text: str) -> CachedVoice:
    """The voice of `text` in a stored answer of the provider, only if it is whole."""
    try:
        document: Any = json.loads(content.decode("utf-8"))
        audio = base64.b64decode(document["audio_base64"], validate=True)
        times = document["alignment"]
        characters = times["characters"]
        starts = times["character_start_times_seconds"]
        ends = times["character_end_times_seconds"]
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise BrokenEntry("está cortado o no es una respuesta de voz") from error
    if not audio:
        raise BrokenEntry("no tiene audio")
    if not all(isinstance(part, list) for part in (characters, starts, ends)) or not (
        len(characters) == len(starts) == len(ends) > 0
    ):
        raise BrokenEntry("los tiempos no cuadran con las letras")
    if not all(isinstance(char, str) and len(char) == 1 for char in characters):
        raise BrokenEntry("los tiempos no van letra a letra")
    if "".join(characters) != text:
        raise BrokenEntry("su texto no es el pedido")
    alignment = Alignment(tuple(characters), tuple(starts), tuple(ends))
    if not in_order(alignment):
        raise BrokenEntry("los tiempos no avanzan")
    return CachedVoice(audio, alignment)


def stored_voice_problem(content: bytes) -> tuple[str | None, str]:
    """Why a stored answer is no whole voice, or None, and the text it says it is of."""
    try:
        document: Any = json.loads(content.decode("utf-8"))
        text = "".join(document["alignment"]["characters"])
        read_entry(content, text)
    except BrokenEntry as error:
        return str(error), ""
    except (ValueError, KeyError, TypeError, RecursionError):
        return "no es una respuesta de voz", ""
    return None, text


def in_order(alignment: Alignment) -> bool:
    """Each character starts after the one before ends, and ends after it starts."""
    last: float = 0
    for start, end in zip(alignment.starts_s, alignment.ends_s, strict=True):
        for at in (start, end):
            # A comparison with `nan` is false, so it is refused too.
            if isinstance(at, bool) or not isinstance(at, int | float):
                return False
            if not last <= at <= _MAX_SECONDS:
                return False
            last = at
    return True
