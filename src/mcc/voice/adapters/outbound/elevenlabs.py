"""ElevenLabs over plain HTTP (AD-10, SP-14). One request, never repeated.

`httpx.Client` keeps its defaults for the proxy and the certificates (`trust_env`, `verify`),
which is what works in the cloud. No redirect is followed.
"""

import base64
import contextlib
import json
import math
import re
import socket
import threading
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
# The whole exchange (connect, headers and body), so that one that trickles in does not last
# for ever.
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
_COUNTED: Final = (
    "Puede que se haya cobrado: cuenta como gastado. Revisa la cuenta y el libro de gasto "
    "antes de pedirla otra vez."
)
# The words the provider names a refusal with that are repeated; any other is left out.
_KNOWN_WORDS: Final = frozenset(
    {
        "detected_unusual_activity",
        "invalid_api_key",
        "missing_api_key",
        "missing_permissions",
        "quota_exceeded",
        "system_busy",
        "too_many_concurrent_requests",
        "voice_not_found",
    }
)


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


class _Deadline:
    """Shuts the socket down when the time is up, so that no wait of `httpx` outlasts it.

    Its own timeouts are per read: headers that drip in never reach them.
    """

    def __init__(self, seconds: float) -> None:
        self.ends = time.monotonic() + seconds
        self._socket: socket.socket | None = None
        self._lock = threading.Lock()
        self._timer = threading.Timer(max(seconds, 0.0), self._cut)
        self._timer.daemon = True

    def __enter__(self) -> "_Deadline":
        self._timer.start()
        return self

    def __exit__(self, *error: object) -> None:
        self._timer.cancel()

    def trace(self, event: str, info: dict[str, Any]) -> None:
        """What `httpx` tells of the connection: its socket is kept."""
        if event.endswith(("connect_tcp.complete", "start_tls.complete")):
            with self._lock:
                self._socket = info["return_value"].get_extra_info("socket")
            if time.monotonic() >= self.ends:
                self._cut()

    def _cut(self) -> None:
        with self._lock:
            if self._socket is None:
                return
            # The plain call: that of a TLS socket also drops its state under a reader.
            with contextlib.suppress(OSError):
                socket.socket.shutdown(self._socket, socket.SHUT_RDWR)


def _send(
    client: httpx.Client, message: httpx.Request, credential: Credential
) -> Speech | SynthesisFailed:
    with _Deadline(DEADLINE_S) as deadline:
        message.extensions["trace"] = deadline.trace
        return _exchange(client, message, credential, deadline.ends)


def _exchange(
    client: httpx.Client, message: httpx.Request, credential: Credential, ends: float
) -> Speech | SynthesisFailed:
    try:
        response = client.send(message, stream=True)
    except _NOT_SENT:
        return SynthesisFailed(
            _unavailable("No se ha podido conectar con ElevenLabs.", retryable=True),
            charged=False,
        )
    except Exception:
        return _lost()
    # Read before the body: it counts even if the rest never arrives.
    cost = _cost(response.headers.get("character-cost"))
    try:
        if response.status_code != 200:
            return _refusal(response, cost, credential, ends)
        content = _read(response, ends)
    except Exception:
        return _lost(cost)
    finally:
        response.close()
    try:
        return _speech(content, cost)
    except Exception:
        return _lost(cost)


def _read(response: httpx.Response, ends: float) -> bytes:
    content = bytearray()
    for chunk in response.iter_bytes():
        content += chunk
        if len(content) > MAX_RESPONSE_BYTES or time.monotonic() > ends:
            raise ValueError("the answer is too long")
    # A body without a length ends the same way when the socket is shut down.
    if time.monotonic() > ends:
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
    response: httpx.Response, cost: Decimal | None, credential: Credential, ends: float
) -> SynthesisFailed:
    status = response.status_code
    refused = status in _REFUSED
    # Whether something stays counted: then asking again could pay it twice.
    counts = not refused or bool(cost)
    details: dict[str, Any] = {"status": status, "credential_ref": CREDENTIAL_REF}
    if word := _status_word(response, ends):
        details["provider_status"] = word
    said = f"ElevenLabs ha respondido {status}{f' ({word})' if word else ''}."
    if status in _AUTH:
        error = _rejected(said, word, credential, details, counts)
    else:
        error = _unavailable(
            said, retryable=status == 429 and not counts, details=details, charged=counts
        )
    # A cost told with a refusal is paid all the same.
    return SynthesisFailed(error, charged=not refused, cost=cost)


def _rejected(
    said: str,
    word: str | None,
    credential: Credential,
    details: dict[str, Any],
    counts: bool,
) -> CommandError:
    variable = variable_of(CREDENTIAL_REF)
    where = (
        f"la de `{variable}` o su entrada del llavero"
        if isinstance(credential, Secret)
        else "la que pone el proxy"
    )
    if word == "quota_exceeded":
        why = f"No queda cuota para la credencial «{CREDENTIAL_REF}»: {where}."
        hint = "Revisa la cuota de la cuenta; la credencial puede ser válida."
    elif word == "missing_permissions":
        why = f"Falta permiso a la credencial «{CREDENTIAL_REF}»: {where}."
        hint = "Revisa los permisos de la clave en la cuenta."
    else:
        why = f"Rechaza la credencial «{CREDENTIAL_REF}»: {where}."
        hint = f"Revisa `{variable}`; no repitas con la misma."
    if counts:
        hint = f"{hint} {_COUNTED}"
    return CommandError(AUTH_REJECTED, f"{said} {why}", hint, details=details)


def _status_word(response: httpx.Response, ends: float) -> str | None:
    """A known `detail.status` and nothing else of what the provider says: it could echo."""
    try:
        word = json.loads(_read(response, ends))["detail"]["status"]
        return word if word in _KNOWN_WORDS else None
    except Exception:
        return None


def _lost(cost: Decimal | None = None) -> SynthesisFailed:
    message = "La petición a ElevenLabs no ha dado una voz entera."
    error = _unavailable(message, retryable=False, charged=True)
    return SynthesisFailed(error, charged=True, cost=cost)


def _unavailable(
    message: str,
    *,
    retryable: bool,
    charged: bool = False,
    details: dict[str, Any] | None = None,
) -> CommandError:
    hint = _COUNTED if charged else "No se ha cobrado nada."
    return CommandError(PROVIDER_UNAVAILABLE, message, hint, retryable=retryable, details=details)
