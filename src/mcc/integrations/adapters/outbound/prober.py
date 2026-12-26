"""One `GET` to the root of a site, with nothing of ours: no credential, body or cookie.

`httpx.Client` keeps its defaults for the proxy and the certificates (`trust_env`, `verify`),
so the probe goes the way a real call would. No redirect is followed and no body is read.
"""

import math
import socket
import ssl
import threading
from collections.abc import Iterator
from typing import Final

import httpx

from mcc.integrations.domain.reachability import HostResult, HostStatus

SECONDS: Final = 10.0
# The header with which the network of the cloud says that the refusal is its own.
_DENIED: Final = "x-deny-reason"


class HttpProber:
    def __init__(
        self, transport: httpx.BaseTransport | None = None, seconds: float = SECONDS
    ) -> None:
        self._transport = transport
        self._seconds = seconds

    def probe(self, host: str, within: float = math.inf) -> HostResult:
        # In a thread, so that the limit also covers the name lookup and a reply that drips in.
        results: list[HostResult] = []
        thread = threading.Thread(target=lambda: results.append(self._get(host)), daemon=True)
        thread.start()
        thread.join(min(self._seconds, within))
        if results:
            return results[0]
        # Cut before its own limit, the site has not had its chance: nothing is said of it.
        if within < self._seconds:
            return HostResult(HostStatus.NOT_CHECKED, "deadline")
        return _unreachable("timeout")

    def _get(self, host: str) -> HostResult:
        try:
            with (
                httpx.Client(transport=self._transport, timeout=self._seconds) as client,
                client.stream("GET", f"https://{host}/") as response,
            ):
                if response.status_code == 403 and _DENIED in response.headers:
                    return HostResult(HostStatus.BLOCKED, "proxy")
                return HostResult(HostStatus.REACHABLE)
        except httpx.TimeoutException:
            return _unreachable("timeout")
        except httpx.ProxyError as error:
            # The text is the status line of the reply to `CONNECT`.
            if str(error).startswith("403"):
                return HostResult(HostStatus.BLOCKED, "proxy")
            if str(error).startswith("407"):
                return _unreachable("proxy_auth")
            return _unreachable("proxy")
        # Such as a proxy variable that means nothing; what it says is not repeated, for it
        # may hold the password of the proxy.
        except Exception as error:
            causes = list(_causes(error))
            if any(isinstance(cause, socket.gaierror) for cause in causes):
                return _unreachable("dns")
            if any(isinstance(cause, ssl.SSLError) for cause in causes):
                return _unreachable("tls")
            return _unreachable("connection")


def _unreachable(reason: str) -> HostResult:
    return HostResult(HostStatus.UNREACHABLE, reason)


def _causes(error: BaseException | None) -> Iterator[BaseException]:
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__
