"""A fake Instagram, with the shapes that the current system meets (see SP-1). No network."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl

import httpx

USER = "17840000000000001"
OTHER_USER = "17840000000000002"
# Answers the n-th call of a kind; None leaves the usual answer.
Fault = Callable[[int], httpx.Response | None]


def error(status: int, code: int, subcode: int | None = None, **more: Any) -> httpx.Response:
    body = {"message": "secreto del proveedor", "code": code, "error_subcode": subcode, **more}
    return httpx.Response(status, json={"error": body})


def first(times: int, answer: Callable[[], httpx.Response]) -> Fault:
    return lambda number: answer() if number <= times else None


def lost() -> httpx.Response:
    raise httpx.ReadTimeout("secreto de la red")


@dataclass
class FakeInstagram:
    """Records every request by kind: accounts, container, upload, status and publish."""

    faults: dict[str, Fault] = field(default_factory=dict)
    # What the container answers at each question; the last one repeats.
    statuses: tuple[str, ...] = ("IN_PROGRESS", "FINISHED")
    requests: list[tuple[str, httpx.Request]] = field(default_factory=list)
    calls: Counter[str] = field(default_factory=Counter)

    def handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        kind = _kind(request)
        self.requests.append((kind, request))
        self.calls[kind] += 1
        fault = self.faults.get(kind)
        if fault is not None and (answer := fault(self.calls[kind])) is not None:
            return answer
        return httpx.Response(200, json=self._usual(kind))

    def _usual(self, kind: str) -> dict[str, Any]:
        if kind == "accounts":
            names = [(OTHER_USER, "otra.cuenta"), (USER, "uno")]
            return {"data": [{"id": i, "username": name} for i, name in names]}
        if kind == "status":
            number = min(self.calls["status"], len(self.statuses))
            return {"status_code": self.statuses[number - 1], "id": "1"}
        if kind == "upload":
            return {"success": True}
        return {"id": str(1000 + self.calls[kind])}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def sent(self, kind: str) -> list[httpx.Request]:
        return [request for name, request in self.requests if name == kind]


def form(request: httpx.Request) -> dict[str, str]:
    return dict(parse_qsl(request.content.decode("utf-8")))


def _kind(request: httpx.Request) -> str:
    host, path = request.url.host, request.url.path
    if host == "rupload.facebook.com":
        assert (request.method, path.split("/")[1:3]) == ("POST", ["ig-api-upload", "v25.0"])
        return "upload"
    assert (host, path.split("/")[1]) == ("graph.facebook.com", "v25.0"), request.url
    last = path.rsplit("/", 1)[-1]
    known = {"assigned_instagram_accounts": "accounts", "media_publish": "publish"}
    if request.method == "POST" and path == f"/v25.0/{USER}/media":
        return "container"
    return known.get(last, "status")
