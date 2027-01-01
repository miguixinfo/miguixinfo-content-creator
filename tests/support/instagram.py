"""A fake Instagram, with the shapes that the current system meets (see SP-1). No network."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl

import httpx

USER = "17840000000000001"
OTHER_USER = "17840000000000002"
FIGURES: dict[str, Any] = {
    "like_count": 7,
    "comments_count": 0,
    "views": 300,
    "reach": 250,
    "shares": 2,
    "saved": 3,
    "ig_reels_avg_watch_time": 2360,
}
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
    """Records every request by kind: accounts, container, upload, status, recent, publish,
    link and figures."""

    faults: dict[str, Fault] = field(default_factory=dict)
    # What the container answers at each question; the last one repeats.
    statuses: tuple[str, ...] = ("IN_PROGRESS", "FINISHED")
    # The texts of what the account already has, the newest first.
    captions: list[str] = field(default_factory=list)
    # When they were posted, all of them; None if it does not say.
    posted: str | None = None
    # Whether the account has more than those.
    more: bool = False
    # What it says of every post, and of the account.
    figures: dict[str, Any] = field(default_factory=lambda: dict(FIGURES))
    followers: Any = 120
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
        if kind == "figures":
            fields = request.url.params["fields"]
            return httpx.Response(200, json=self._figures(fields))
        return httpx.Response(200, json=self._usual(kind))

    def _figures(self, fields: str) -> dict[str, Any]:
        public = {n: v for n, v in self.figures.items() if n in ("like_count", "comments_count")}
        found = {"id": "9001", **public}
        if "insights" in fields:
            assert fields == (
                "like_count,comments_count,"
                "insights.metric(views,reach,shares,saved,ig_reels_avg_watch_time)"
            )
            private = {n: v for n, v in self.figures.items() if n not in public}
            found["insights"] = {
                "data": [
                    {"name": n, "period": "lifetime", "values": [{"value": v}]}
                    for n, v in private.items()
                ]
            }
        return found

    def _usual(self, kind: str) -> dict[str, Any]:
        if kind == "accounts":
            names = [(OTHER_USER, "otra.cuenta"), (USER, "uno")]
            more = {"followers_count": self.followers}
            return {"data": [{"id": i, "username": name} | more for i, name in names]}
        if kind == "status":
            number = min(self.calls["status"], len(self.statuses))
            return {"status_code": self.statuses[number - 1], "id": "1"}
        if kind == "recent":
            posts = [_post(str(500 + n), text) for n, text in enumerate(self.captions)]
            data = [post | {"timestamp": self.posted} for post in posts]
            return {"data": data} | ({"paging": {"next": "https://x.test/"}} if self.more else {})
        if kind == "publish":
            return {"id": "9001"}
        if kind == "link":
            return _post("9001", "")
        if kind == "upload":
            return {"success": True}
        return {"id": str(1000 + self.calls[kind])}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def sent(self, kind: str) -> list[httpx.Request]:
        return [request for name, request in self.requests if name == kind]


def _post(post_id: str, caption: str) -> dict[str, Any]:
    link = f"https://www.instagram.com/reel/P{post_id}/"
    return {"id": post_id, "caption": caption, "permalink": link}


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
    if path == f"/v25.0/{USER}/media":
        return "recent"
    if "like_count" in request.url.params.get("fields", ""):
        assert request.method == "GET"
        return "figures"
    if request.url.params.get("fields") == "permalink":
        return "link"
    return known.get(last, "status")
