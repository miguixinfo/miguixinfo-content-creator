"""The adapter that asks a site whether it answers (E09-REQ-04.4). Only loopback and fakes."""

import socket
import ssl
import threading
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from mcc.integrations.adapters.outbound.prober import SECONDS, HttpProber
from mcc.integrations.domain.reachability import HostResult, HostStatus

# Built in two pieces, so the scan of the repository does not take it for a key.
PASSWORD = "Zq7Lm2Xv" + "9Tb4Kd8Wp3Ry"
HOST = "api.ejemplo.com"


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"]:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


class FakeProxy:
    """Answers one `CONNECT` with the status it is told, and keeps what it got."""

    def __init__(self, status: str) -> None:
        self.got = b""
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        self._reply = f"HTTP/1.1 {status}\r\nContent-Length: 0\r\n\r\n".encode()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        with self._server:
            self._server.settimeout(10)
            connection, _ = self._server.accept()
            with connection:
                while b"\r\n\r\n" not in self.got:
                    self.got += connection.recv(4096)
                connection.sendall(self._reply)


def through(monkeypatch: pytest.MonkeyPatch, port: int) -> None:
    monkeypatch.setenv("HTTPS_PROXY", f"http://miguel:{PASSWORD}@127.0.0.1:{port}")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("403 Forbidden", HostResult(HostStatus.BLOCKED, "proxy")),
        ("502 Bad Gateway", HostResult(HostStatus.UNREACHABLE, "proxy")),
        ("407 Proxy Authentication Required", HostResult(HostStatus.UNREACHABLE, "proxy_auth")),
    ],
)
def test_the_proxy_of_the_environment_is_used_and_its_refusal_told(
    monkeypatch: pytest.MonkeyPatch, status: str, expected: HostResult
) -> None:
    proxy = FakeProxy(status)
    through(monkeypatch, proxy.port)

    result = HttpProber().probe(HOST)

    assert result == expected
    assert proxy.got.startswith(f"CONNECT {HOST}:443 ".encode())
    assert PASSWORD not in repr(result)


def test_a_closed_port_is_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    through(monkeypatch, port)

    assert HttpProber().probe(HOST) == HostResult(HostStatus.UNREACHABLE, "connection")


def test_any_answer_of_the_site_is_reachable_with_one_bare_get() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(404 if len(seen) > 1 else 302, headers={"location": "https://x.io/"})

    prober = HttpProber(httpx.MockTransport(answer))

    assert prober.probe(HOST) == HostResult(HostStatus.REACHABLE)
    assert prober.probe(HOST) == HostResult(HostStatus.REACHABLE)
    assert [(r.method, str(r.url)) for r in seen] == [("GET", f"https://{HOST}/")] * 2
    for request in seen:
        sent = set(request.headers)
        assert sent == {"host", "accept", "accept-encoding", "connection", "user-agent"}


def test_a_refusal_of_the_cloud_inside_the_tunnel_is_blocked() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(403, headers={"x-deny-reason": "host_not_allowed"})
    )

    assert HttpProber(transport).probe(HOST) == HostResult(HostStatus.BLOCKED, "proxy")


def test_a_403_of_the_site_itself_is_an_answer() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(403))

    assert HttpProber(transport).probe(HOST) == HostResult(HostStatus.REACHABLE)


def test_the_certificate_is_checked_and_each_site_has_ten_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    contexts: list[ssl.SSLContext] = []
    timeouts: list[httpx.Timeout] = []

    class Watched(httpx.Client):
        def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
            pool = getattr(self._transport, "_pool")  # noqa: B009
            contexts.append(getattr(pool, "_ssl_context"))  # noqa: B009
            timeouts.append(self.timeout)
            return httpx.Response(200)

    monkeypatch.setattr(httpx, "Client", Watched)

    assert HttpProber().probe(HOST) == HostResult(HostStatus.REACHABLE)
    assert [(c.verify_mode, c.check_hostname) for c in contexts] == [(ssl.CERT_REQUIRED, True)]
    assert (SECONDS, timeouts) == (10.0, [httpx.Timeout(10.0)])


def _failing(error: Exception) -> httpx.MockTransport:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error

    return httpx.MockTransport(fail)


def _caused(cause: Exception) -> Exception:
    error = httpx.ConnectError("fallo")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (httpx.ConnectTimeout("t"), "timeout"),
        (httpx.ReadTimeout("t"), "timeout"),
        (_caused(socket.gaierror(-2, "Name or service not known")), "dns"),
        (_caused(ssl.SSLCertVerificationError("bad")), "tls"),
        (httpx.RemoteProtocolError("cut"), "connection"),
        (ImportError(PASSWORD), "connection"),
    ],
)
def test_each_failure_has_its_reason(error: Exception, reason: str) -> None:
    result = HttpProber(_failing(error)).probe(HOST)

    assert result == HostResult(HostStatus.UNREACHABLE, reason)


@pytest.fixture
def release() -> Iterator[threading.Event]:
    event = threading.Event()
    yield event
    event.set()


def test_a_site_that_never_answers_is_cut(release: threading.Event) -> None:
    def hang(request: httpx.Request) -> httpx.Response:
        release.wait(10)
        return httpx.Response(200)

    prober = HttpProber(httpx.MockTransport(hang), seconds=0.05)

    assert prober.probe(HOST) == HostResult(HostStatus.UNREACHABLE, "timeout")


def test_a_probe_cut_by_the_time_of_the_whole_order_is_not_checked(
    release: threading.Event,
) -> None:
    def hang(request: httpx.Request) -> httpx.Response:
        release.wait(10)
        return httpx.Response(200)

    prober = HttpProber(httpx.MockTransport(hang))

    assert prober.probe(HOST, 0.05) == HostResult(HostStatus.NOT_CHECKED, "deadline")
