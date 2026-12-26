"""An invented paid service (story 9.4): its folder, and the contract of the port."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from mcc.integrations.api import (
    Answer,
    Estimate,
    GenerationRequest,
    MediaGenerator,
    OutboundRequest,
    Progress,
    ProxyInjected,
    Secret,
)

SERVICE = "inventado"
# 0.10 a second, price read on 2026-12-01. `estimate: unknown` in the declaration wins.
ADAPTER = """
from datetime import date
from decimal import Decimal

import json
from urllib.parse import quote

from mcc.integrations.api import Estimate, OutboundRequest, Progress, Secret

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

    def status(self, remote_id, credential):
        headers = {}
        if isinstance(credential, Secret):
            headers["x-api-key"] = credential.reveal()
        return OutboundRequest("GET", f"{URL}/{quote(remote_id, safe='')}", headers, b"")

    def progress(self, answer):
        body = json.loads(answer.body)
        states = {"running": "running", "done": "succeeded", "error": "failed"}
        cost = body.get("cost")
        if cost is not None:
            try:
                cost = Decimal(str(cost))
            except ArithmeticError:
                cost = Decimal("NaN")
        return Progress(states[body["state"]], cost)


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
    the sites its folder declares, and what its provider answers to the query of a job:
    `running`, `succeeded` and `failed`, the last two with no cost, `charged`, a `succeeded`
    that says it cost `charged_amount`, and `unreadable`, one whose cost means nothing."""

    domains: tuple[str, ...]
    request: GenerationRequest
    answers: ClassVar[dict[str, Answer]]
    charged_amount: Decimal

    def generator(self) -> MediaGenerator:
        raise NotImplementedError

    def assert_keeps_the_contract(self) -> None:
        self.assert_estimates()
        self.assert_builds_a_declared_request()
        self.assert_queries_for_free()
        self.assert_understands_the_progress()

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

    def assert_queries_for_free(self) -> None:
        """A `GET` with no body to a declared site; the number of the job is only data."""
        secret = "clave-de-prueba"
        hostile = "../x?pay=1#y"
        for credential in (Secret(secret), ProxyInjected("REF")):
            built = self.generator().status(hostile, credential)
            assert isinstance(built, OutboundRequest)
            assert (built.method, built.body) == ("GET", b"")
            assert built.url.startswith("https://") and built.url.split("/")[2] in self.domains
            assert secret not in built.url
            assert "#" not in built.url and "?pay=1" not in built.url and "/../" not in built.url
        assert not any(secret in value for value in built.headers.values())

    def assert_understands_the_progress(self) -> None:
        """No cost is made up, and an answer it does not know never ends a job."""
        for name, state in (
            ("running", "running"),
            ("succeeded", "succeeded"),
            ("failed", "failed"),
        ):
            said = self.generator().progress(self.answers[name])
            assert said == Progress(state, None), name
        said = self.generator().progress(self.answers["charged"])
        assert said == Progress("succeeded", self.charged_amount)
        # A cost it cannot read is never turned into one that counts for less.
        said = self.generator().progress(self.answers["unreadable"])
        assert said.state == "succeeded" and (said.cost is None or not said.cost.is_finite())
        for body in (b"", b"{}", b"<html>"):
            try:
                said = self.generator().progress(Answer(200, {}, body))
            except Exception:
                continue
            assert said.state == "running"
