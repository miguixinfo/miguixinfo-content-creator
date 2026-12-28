"""The one way out of a paid request of an integration (INV-5.14 and 5.15). Sent once.

Only the declared sites, over `https`; no redirect is followed, so the credential reaches no
other site; and the answer has a size and a time limit. No message repeats an address, a
header or what the provider says.
"""

import logging
import time
from collections.abc import Callable, Sequence
from typing import Final

import httpx

from mcc.integrations.domain.generation import Answer, OutboundRequest
from mcc.shared.api import (
    INTEGRATION_NOT_RUNNABLE,
    PROVIDER_UNAVAILABLE,
    CommandError,
    SocketDeadline,
)

TIMEOUT: Final = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
# The whole exchange, so that an answer that trickles in does not last for ever.
DEADLINE_S: Final = 60.0
MAX_RESPONSE_BYTES: Final = 5 * 1024 * 1024
# `httpx` logs each address at INFO, and that of a query carries the number of the job.
logging.getLogger("httpx").setLevel(logging.WARNING)
# The request never left this machine.
_NOT_SENT: Final = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
)


class SendFailed(Exception):
    """`sent` is whether the provider may have got the request, and so charged it."""

    def __init__(self, error: CommandError, *, sent: bool) -> None:
        super().__init__(error.message)
        self.error = error
        self.sent = sent


def send(
    request: OutboundRequest,
    domains: Sequence[str],
    use: Callable[[], None],
    transport: httpx.BaseTransport | None = None,
) -> Answer:
    """`use` spends the grant, or raises; it runs once everything else is known to be fine."""
    client, message = _prepared(request, domains, transport)
    with client:
        use()
        outcome = _exchange(client, message)
    # Raised out here, so that no exception of `httpx`, which holds the headers, goes along.
    if isinstance(outcome, SendFailed):
        raise outcome
    return outcome


def query(
    request: OutboundRequest,
    domains: Sequence[str],
    transport: httpx.BaseTransport | None = None,
) -> Answer:
    """A free question, with no grant: only a `GET` with no body may be one (INV-5.14)."""
    if request.method != "GET" or request.body:
        error = CommandError(
            INTEGRATION_NOT_RUNNABLE,
            "El adaptador pide consultar el estado con algo que no es un `GET` sin cuerpo.",
            "No se ha enviado nada; corrige la carpeta de la integración.",
        )
        raise SendFailed(error, sent=False)
    return send(request, domains, lambda: None, transport)


def _prepared(
    request: OutboundRequest, domains: Sequence[str], transport: httpx.BaseTransport | None
) -> tuple[httpx.Client, httpx.Request]:
    try:
        url = httpx.URL(request.url)
        allowed = (
            url.scheme == "https"
            and url.host in domains
            and url.port in (None, 443)
            and not url.userinfo
            and "host" not in {name.lower() for name in request.headers}
        )
        if not allowed:
            raise ValueError("not a declared site")
        client = httpx.Client(transport=transport, timeout=TIMEOUT)
        headers = dict(request.headers) | {"accept-encoding": "identity"}
        message = client.build_request(request.method, url, headers=headers, content=request.body)
    except Exception:
        error = CommandError(
            INTEGRATION_NOT_RUNNABLE,
            "El adaptador pide una dirección que no está en sus `domains` con `https`, o una "
            "petición que no se puede preparar.",
            "No se ha enviado nada; corrige la carpeta de la integración.",
        )
        raise SendFailed(error, sent=False) from None
    return client, message


def _exchange(client: httpx.Client, message: httpx.Request) -> Answer | SendFailed:
    with SocketDeadline(DEADLINE_S) as deadline:
        message.extensions["trace"] = deadline.trace
        try:
            response = client.send(message, stream=True)
        except _NOT_SENT:
            return _failed("No se ha podido conectar con el servicio.", sent=False)
        except Exception:
            return _failed("No ha llegado respuesta del servicio.", sent=True)
        try:
            if response.is_redirect:
                return _failed("El servicio redirige a otro sitio y no se sigue.", sent=True)
            # Asked for none: unpacking could grow past the limit in one go.
            if response.headers.get("content-encoding", "identity") != "identity":
                return _failed("El servicio responde comprimido y no se abre.", sent=True)
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_RESPONSE_BYTES or time.monotonic() > deadline.ends:
                    return _failed("La respuesta del servicio no acaba o es enorme.", sent=True)
            # A body without a length ends the same way when the socket is shut down.
            if time.monotonic() > deadline.ends:
                return _failed("La respuesta del servicio ha tardado demasiado.", sent=True)
        except Exception:
            return _failed("La respuesta del servicio se ha cortado.", sent=True)
        finally:
            response.close()
    return Answer(response.status_code, dict(response.headers), bytes(body))


def _failed(message: str, *, sent: bool) -> SendFailed:
    hint = "No se ha enviado nada."
    if sent:
        hint = "Puede que se haya cobrado: no la repitas sin revisar la cuenta del proveedor."
    error = CommandError(PROVIDER_UNAVAILABLE, message, hint, retryable=not sent)
    return SendFailed(error, sent=sent)
