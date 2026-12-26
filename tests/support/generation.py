"""An invented paid service (story 9.4): its folder, and the contract of the port."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from mcc.integrations.api import (
    Answer,
    Estimate,
    GenerationRequest,
    MediaGenerator,
    OutboundRequest,
    ProxyInjected,
    Secret,
)

SERVICE = "inventado"
# 0.10 a second, price read on 2026-12-01. `estimate: unknown` in the declaration wins.
ADAPTER = """
from datetime import date
from decimal import Decimal

import json

from mcc.integrations.api import Estimate, OutboundRequest, Secret

URL = "https://api.inventado.test/v1/videos"


class Invented:
    def estimate(self, request):
        seconds = Decimal(request.params.get("seconds", "5"))
        return Estimate(seconds * Decimal("0.10"), date(2026, 12, 1))

    def submit(self, request, credential):
        headers = {"content-type": "application/json"}
        if isinstance(credential, Secret):
            headers["x-api-key"] = credential.reveal()
        body = {"model": request.model, "prompt": request.prompt} | dict(request.params)
        return OutboundRequest("POST", URL, headers, json.dumps(body).encode())

    def submitted(self, answer):
        return json.loads(answer.body)["id"]

    def charged(self, answer):
        cost = json.loads(answer.body or b"{}").get("charged")
        return None if cost is None else Decimal(str(cost))


def create():
    return Invented()
"""


def declaration(estimate: str = "per_second", **changes: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": SERVICE,
        "name": "Inventado",
        "kind": "generation",
        "capabilities": ["video.generate"],
        "adapter": "adapter.py:create",
        "credentials": [{"ref": "INVENTADO", "required": True}],
        "domains": ["api.inventado.test"],
        "download_domains": [],
        "cost": {"kind": "metered", "unit": "usd", "estimate": estimate},
        "hosts": ["cloud", "local"],
        "enabled_by_default": False,
        "license_note": "Inventado",
        "terms_url": "https://inventado.test/terms",
    } | changes


def install(repository: Path, code: str = ADAPTER, **changes: Any) -> Path:
    folder = repository / "integrations" / SERVICE
    folder.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(declaration(**changes))
    (folder / "integration.yaml").write_text(text, encoding="utf-8")
    (folder / "adapter.py").write_text(code, encoding="utf-8")
    return folder


class GeneratorContract:
    """The contract of `MediaGenerator`. A subclass gives `generator`, a `request` it takes
    and the sites its folder declares."""

    domains: tuple[str, ...]
    request: GenerationRequest

    def generator(self) -> MediaGenerator:
        raise NotImplementedError

    def assert_keeps_the_contract(self) -> None:
        self.assert_estimates()
        self.assert_builds_a_declared_request()

    def assert_estimates(self) -> None:
        """Pure, the same answer twice, never a cost without its date."""
        first = self.generator().estimate(self.request)
        assert self.generator().estimate(self.request) == first
        assert isinstance(first, Estimate)
        if first.amount is not None:
            assert isinstance(first.amount, Decimal) and first.amount >= 0
            assert isinstance(first.priced_on, date)

    def assert_builds_a_declared_request(self) -> None:
        """To a declared site, and with no header of its own when the proxy puts it."""
        secret = "clave-de-prueba"
        for credential in (Secret(secret), ProxyInjected("REF")):
            built = self.generator().submit(self.request, credential)
            assert isinstance(built, OutboundRequest)
            assert built.url.split("/")[2] in self.domains and built.url.startswith("https://")
            assert secret not in built.url and secret.encode() not in built.body
        assert not any(secret in value for value in built.headers.values())
        assert self.generator().charged(Answer(422, {}, b"{}")) is None
