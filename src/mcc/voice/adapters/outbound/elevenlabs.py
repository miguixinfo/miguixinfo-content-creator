"""ElevenLabs over plain HTTP (AD-10, SP-14). One request, never repeated.

`httpx.Client` keeps its defaults for the proxy and the certificates (`trust_env`, `verify`),
which is what works in the cloud. No redirect is followed.
"""

import base64
import json
import math
import re
import time
from decimal import Decimal
from typing import Any, Final

import httpx

from mcc.integrations.api import (
    BudgetGrant,
    Credential,
    Secret,
    estimate_credits,
    use_grant,
    variable_of,
)
from mcc.shared.api import AUTH_REJECTED, PROVIDER_UNAVAILABLE, CommandError
from mcc.voice.application.ports import SynthesisFailed
from mcc.voice.domain.speech import (
    CREDENTIAL_REF,
    PROVIDER,
    UNIT,
    Alignment,
    Speech,
    SpeechRequest,
)

# Fixed: no setting or file may send the key elsewhere.
BASE_URL: Final = "https://api.elevenlabs.io"
OUTPUT_FORMAT: Final = "mp3_44100_128"
TIMEOUT: Final = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)
# The whole answer, so that one that trickles in does not last for ever.
DEADLINE_S: Final = 300.0
# Far above the longest text in audio and times.
MAX_RESPONSE_BYTES: Final = 32 * 1024 * 1024
# The provider answers these without making the voice.
_REFUSED: Final = frozenset({400, 401, 402, 403, 404, 413, 422, 429})
_AUTH: Final = frozenset({401, 403})
# The request never left this machine.
_NOT_SENT: Final = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
)
_COST: Final = re.compile(r"[0-9]{1,9}(\.[0-9]{1,6})?")
# The word the provider names a refusal with, such as `quota_exceeded`.
_STATUS_WORD: Final = re.compile(r"[a-z_]{1,64}")


class ElevenLabs:
    """The `SpeechSynthesizer` of ElevenLabs."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def synthesize(
        self,
        project_id: str,
        request: SpeechRequest,
        credential: Credential,
        grant: BudgetGrant,
    ) -> Speech:
        headers = {"accept": "application/json"}
        if isinstance(credential, Secret):
            headers["xi-api-key"] = credential.reveal()
        try:
            client = httpx.Client(transport=self._transport, timeout=TIMEOUT)
            message = client.build_request(
                "POST",
                f"{BASE_URL}/v1/text-to-speech/{request.voice_id}/with-timestamps",
                params={"output_format": OUTPUT_FORMAT},
                headers=headers,
                json=_body(request),
            )
        # Such as a proxy variable that means nothing; what it says is not repeated.
        except Exception:
            raise SynthesisFailed(
                _unavailable("No se ha podido preparar la petición.", retryable=False),
                charged=False,
            ) from None
        with client:
            use_grant(grant, project_id, PROVIDER, UNIT, estimate_credits(request.text))
            outcome = _send(client, message, credential)
        # Raised out here, so that no exception of `httpx`, which holds the request and its
        # headers, goes along with it.
        if isinstance(outcome, SynthesisFailed):
            raise outcome
        return outcome


def _body(request: SpeechRequest) -> dict[str, Any]:
    optional = {
        "voice_settings": None if request.voice_settings is None else dict(request.voice_settings),
        "seed": request.seed,
        "previous_text": request.previous_text,
        "next_text": request.next_text,
    }
    return {"text": request.text, "model_id": request.model_id} | {
        key: value for key, value in optional.items() if value is not None
    }


def _send(
    client: httpx.Client, message: httpx.Request, credential: Credential
) -> Speech | SynthesisFailed:
    started = time.monotonic()
    try:
        response = client.send(message, stream=True)
    except _NOT_SENT:
        return SynthesisFailed(
            _unavailable("No se ha podido conectar con ElevenLabs.", retryable=True),
            charged=False,
        )
    except Exception:
        return _lost()
    try:
        cost = _cost(response.headers.get("character-cost"))
        if response.status_code != 200:
            return _refusal(response, cost, credential, started)
        content = _read(response, started)
    except Exception:
        return _lost()
    finally:
        response.close()
    try:
        return _speech(content, cost)
    # The answer arrived and it is not a voice: asking again would likely pay it again.
    except Exception:
        return _lost(retryable=False)


def _read(response: httpx.Response, started: float) -> bytes:
    content = bytearray()
    for chunk in response.iter_bytes():
        content += chunk
        if len(content) > MAX_RESPONSE_BYTES or time.monotonic() - started > DEADLINE_S:
            raise ValueError("the answer is too long")
    return bytes(content)


def _cost(value: str | None) -> Decimal | None:
    if value is None or _COST.fullmatch(value) is None:
        return None
    return Decimal(value)


def _speech(content: bytes, cost: Decimal | None) -> Speech:
    """Raises for anything but the shape measured in SP-14."""
    document = json.loads(content.decode("utf-8"))
    audio = base64.b64decode(document["audio_base64"], validate=True)
    alignment = document["alignment"]
    characters = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    if not (
        audio
        and isinstance(characters, list)
        and isinstance(starts, list)
        and isinstance(ends, list)
        and len(characters) == len(starts) == len(ends)
        and all(isinstance(char, str) for char in characters)
        and all(isinstance(at, int | float) and math.isfinite(at) for at in (*starts, *ends))
    ):
        raise ValueError("not a voice")
    times = Alignment(tuple(characters), tuple(starts), tuple(ends))
    return Speech(audio, times, content, cost)


def _refusal(
    response: httpx.Response, cost: Decimal | None, credential: Credential, started: float
) -> SynthesisFailed:
    status = response.status_code
    refused = status in _REFUSED
    details: dict[str, Any] = {"status": status, "credential_ref": CREDENTIAL_REF}
    if word := _status_word(response, credential, started):
        details["provider_status"] = word
    said = f"ElevenLabs ha respondido {status}{f' ({word})' if word else ''}."
    if status in _AUTH:
        where = (
            "la que pone el proxy"
            if not isinstance(credential, Secret)
            else f"la de `{variable_of(CREDENTIAL_REF)}` o su entrada del llavero"
        )
        error = CommandError(
            AUTH_REJECTED,
            f"{said} Rechaza la credencial «{CREDENTIAL_REF}»: {where}.",
            f"Revisa `{variable_of(CREDENTIAL_REF)}`; no repitas con la misma.",
            details=details,
        )
    elif refused:
        error = _unavailable(said, retryable=status == 429, details=details)
    else:
        retryable = status >= 500 or status == 408
        error = _unavailable(said, retryable=retryable, details=details, charged=True)
    # A cost told with a refusal is paid all the same.
    return SynthesisFailed(error, charged=not refused, cost=cost if refused else None)


def _status_word(response: httpx.Response, credential: Credential, started: float) -> str | None:
    """`detail.status` and nothing else of what the provider says: the rest could echo."""
    try:
        word = json.loads(_read(response, started))["detail"]["status"]
    except Exception:
        return None
    if not isinstance(word, str) or _STATUS_WORD.fullmatch(word) is None:
        return None
    if isinstance(credential, Secret) and credential.reveal() in word:
        return None
    return word


def _lost(*, retryable: bool = True) -> SynthesisFailed:
    message = "La petición a ElevenLabs no ha dado una voz entera."
    return SynthesisFailed(_unavailable(message, retryable=retryable, charged=True), charged=True)


def _unavailable(
    message: str,
    *,
    retryable: bool,
    charged: bool = False,
    details: dict[str, Any] | None = None,
) -> CommandError:
    hint = (
        "Puede que se haya cobrado: lo reservado cuenta como gastado. Revisa la cuenta antes "
        "de pedirla otra vez."
        if charged
        else "No se ha cobrado nada."
    )
    return CommandError(PROVIDER_UNAVAILABLE, message, hint, retryable=retryable, details=details)
