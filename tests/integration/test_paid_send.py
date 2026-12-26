"""Story 9.4: the one way out of a paid request (INV-5.14, 5.15) and the yes that a cost
nobody can estimate needs (E09-REQ-06.1). No network: the provider is a fake in memory.
"""

import gzip
import json
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcc.integrations import wiring
from mcc.integrations.adapters.outbound import paid_http
from mcc.integrations.api import BudgetGrant, OutboundRequest, reserve_budget
from mcc.shared.api import CommandError
from tests.integration import test_budget as budgets
from tests.support.elevenlabs import Fake, refuse_the_network

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock

KEY = "sk_" + "4b7d9f1a3c5e8024" * 2
DOMAINS = ("api.inventado.test",)
URL = "https://api.inventado.test/v1/videos"


@pytest.fixture(autouse=True)
def uno(machine: Machine, clock: budgets.Clock, monkeypatch: pytest.MonkeyPatch) -> Path:
    refuse_the_network(monkeypatch)
    folder = machine.create()
    machine.ok(
        *("project", "set-budget", "uno", "--provider", "inventado", "--unit", "usd"),
        *("--daily", "5", "--monthly", "30", "--source", "msg-1"),
    )
    return folder


Serve = Callable[..., Fake]


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Serve:
    def start(answer: Callable[[httpx.Request], httpx.Response] | None = None) -> Fake:
        fake = Fake(answer or (lambda request: httpx.Response(200, json={"id": "v1"})))
        monkeypatch.setattr(wiring, "_transport", fake.transport)
        return fake

    return start


def grant(request_id: str = "r1", provider: str = "inventado") -> BudgetGrant:
    return reserve_budget("uno", provider, "usd", 1, "s", request_id)


def send(given: Any, url: str = URL, headers: dict[str, str] | None = None) -> Any:
    message = OutboundRequest("POST", url, {"x-api-key": KEY} | (headers or {}), b"{}")
    return wiring.send_paid(given, "uno", "inventado", "usd", 1, message, DOMAINS)


def refused(code: str, call: Callable[[], Any]) -> CommandError:
    with pytest.raises(CommandError) as failure:
        call()
    assert failure.value.code == code, failure.value
    assert KEY not in f"{failure.value.message} {failure.value.hint} {failure.value.details}"
    return failure.value


def test_a_granted_request_is_sent_once_and_answered(serve: Serve) -> None:
    fake = serve()

    answer = send(grant())

    assert (answer.status, json.loads(answer.body)) == (200, {"id": "v1"})
    assert len(fake.requests) == 1


def test_without_its_own_unused_grant_nothing_is_sent(serve: Serve, machine: Machine) -> None:
    fake = serve()
    machine.ok(
        *("project", "set-budget", "uno", "--provider", "otro", "--unit", "usd"),
        *("--daily", "5", "--monthly", "30", "--source", "msg-2"),
    )
    other = grant("r2", "otro")
    used = grant("r3")
    send(used)
    fake.requests.clear()

    for given in (None, other, used):
        refused("GRANT_REJECTED", partial(send, given))

    assert fake.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "https://otro.test/v1",
        "http://api.inventado.test/v1",
        "https://user:pass@api.inventado.test/v1",
        "https://api.inventado.test:8443/v1",
        "no es una dirección",
    ],
)
def test_only_the_declared_sites_over_https_are_reached(serve: Serve, url: str) -> None:
    fake = serve()
    given = grant()

    with pytest.raises(paid_http.SendFailed) as failure:
        send(given, url)

    assert failure.value.error.code == "INTEGRATION_NOT_RUNNABLE"
    assert failure.value.sent is False and fake.requests == []
    # The grant was not spent.
    assert send(given).status == 200


def test_an_adapter_cannot_name_another_host_in_a_header(serve: Serve) -> None:
    fake = serve()

    with pytest.raises(paid_http.SendFailed):
        send(grant(), headers={"Host": "otro.test"})

    assert fake.requests == []


def never_ending() -> Iterator[bytes]:
    while True:
        yield b" "


@pytest.mark.parametrize("case", ["redirect", "packed", "huge", "endless", "lost"])
def test_an_answer_that_cannot_be_trusted_is_cut(
    serve: Serve, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if case == "redirect":
            return httpx.Response(302, headers={"location": "https://otro.test/"})
        if case == "packed":
            headers = {"content-encoding": "gzip"}
            return httpx.Response(200, content=gzip.compress(b"x" * 100), headers=headers)
        if case == "huge":
            return httpx.Response(200, content=b"x" * (6 * 1024 * 1024))
        if case == "endless":
            return httpx.Response(200, content=never_ending())
        raise httpx.ReadError("cut")

    fake = serve(answer)
    monkeypatch.setattr(paid_http, "DEADLINE_S", 0.2 if case == "endless" else 60.0)

    with pytest.raises(paid_http.SendFailed) as failure:
        send(grant())

    error = failure.value.error
    assert (error.code, error.retryable) == ("PROVIDER_UNAVAILABLE", False)
    # It may have been charged, and only the declared site got the key.
    assert failure.value.sent is True
    assert [r.url.host for r in fake.requests] == ["api.inventado.test"]


def test_a_connection_that_never_opens_sent_nothing(serve: Serve) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    serve(answer)

    with pytest.raises(paid_http.SendFailed) as failure:
        send(grant())

    assert failure.value.sent is False and failure.value.error.retryable is True


def test_an_unknown_cost_needs_a_yes_even_under_the_cap(machine: Machine) -> None:
    def ask(request_id: str) -> BudgetGrant:
        return reserve_budget(
            "uno", "inventado", "usd", 1, "req:abc", request_id, approval_required=True
        )

    error = refused("BUDGET_REQUIRED", lambda: ask("r1"))
    assert error.details["reason"] == "cost_unknown"
    quote_id = error.details["quote_id"]
    machine.ok("budget", "approve", quote_id, "--project", "uno", "--source", "msg-9")

    assert ask("r2").amount == 1

    # The yes is good for one operation.
    assert refused("BUDGET_REQUIRED", lambda: ask("r3")).details["quote_id"] != quote_id


def test_a_request_printed_shows_no_header_value_nor_body() -> None:
    request = OutboundRequest(
        "POST",
        "https://api.inventado.test/v1",
        {"authorization": "Bearer valor-inventado", "x-api-key": "otra-cosa"},
        b"texto-del-cuerpo",
    )

    shown = f"{request!r} {request}"

    assert not any(value in shown for value in ("valor-inventado", "otra-cosa", "texto-del"))
