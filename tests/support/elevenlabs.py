"""A fake ElevenLabs: what it answers copies the shape measured in SP-14. No network."""

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

AUDIO = b"not really audio"
Answer = Callable[[httpx.Request], httpx.Response]


def body(text: str, audio: bytes = AUDIO) -> dict[str, Any]:
    def times(characters: list[str]) -> dict[str, Any]:
        return {
            "characters": characters,
            "character_start_times_seconds": [i / 20 for i in range(len(characters))],
            "character_end_times_seconds": [(i + 1) / 20 for i in range(len(characters))],
        }

    return {
        "audio_base64": base64.b64encode(audio).decode("ascii"),
        "alignment": times(list(text)),
        "normalized_alignment": times([" ", *text, " "]),
        "quality_check": None,
    }


def ok(text: str, cost: str | None = "52") -> httpx.Response:
    headers = {"request-id": "fake", "history-item-id": "fake"}
    if cost is not None:
        headers["character-cost"] = cost
    return httpx.Response(200, json=body(text), headers=headers)


@dataclass
class Fake:
    """Records every request that reaches it."""

    answer: Answer
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        return self.answer(request)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


def refuse_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the code does, nothing but this machine is ever reached."""
    real = httpx.HTTPTransport.handle_request

    def guarded(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1", f"real network call to {request.url.host}"
        return real(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", guarded)
