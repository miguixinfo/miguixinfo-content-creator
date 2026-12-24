"""Story 4.3, steps 3 and 4: a voice is only asked for with a grant, and counted as it ends.

The provider is a fake: in memory, or on 127.0.0.1 for what only a socket can do. No test
reaches ElevenLabs.
"""

import json
import logging
import socket
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import keyring
import pytest

from mcc.cli.api import create_app, execute
from mcc.integrations import wiring as integrations
from mcc.integrations.api import BudgetGrant, reserve_budget, settle_grant
from mcc.shared.api import CommandError, CommandResult, exit_code_for
from mcc.voice import wiring
from mcc.voice.adapters.outbound import elevenlabs
from mcc.voice.api import SpeechOrder, SpeechRequest, Spoken, speak
from tests.integration import test_budget as budgets
from tests.support.contracts import assert_contract
from tests.support.elevenlabs import AUDIO, Fake, body, ok, refuse_the_network

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
uno = budgets.uno
Clock = budgets.Clock

# Built in two pieces, so that no scanner takes it for a real one.
VALUE = "sk_" + "9c2e4a6b8d0f1357" * 2
TEXT = "x" * 100
VOICE = "VoiceForTests1234567"
MODEL = "eleven_multilingual_v2"


@pytest.fixture(autouse=True)
def isolated(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    """No real network, no real keychain, and no credential of whoever runs the tests."""
    refuse_the_network(monkeypatch)
    monkeypatch.setattr(keyring, "get_password", lambda service, name: None)
    monkeypatch.delenv("MCC_SECRET_ELEVENLABS", raising=False)
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")


Serve = Callable[..., Fake]


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Serve:
    def start(answer: Callable[[httpx.Request], httpx.Response] | None = None) -> Fake:
        fake = Fake(answer or (lambda request: ok(json.loads(request.content)["text"])))
        monkeypatch.setattr(wiring, "_transport", fake.transport)
        return fake

    return start


def request(text: str = TEXT, **changes: Any) -> SpeechRequest:
    return replace(SpeechRequest(text, VOICE, MODEL), **changes)


_REQUESTS = iter(range(10**6))


def order(
    text: str = TEXT, project: str = "uno", subject: str = "vid-1", **changes: Any
) -> SpeechOrder:
    return SpeechOrder(project, subject, f"take-{next(_REQUESTS)}", request(text, **changes))


def failed(code: str, call: Callable[[], object]) -> CommandError:
    with pytest.raises(CommandError) as raised:
        call()
    assert raised.value.code == code, raised.value
    return raised.value


def kinds(folder: Path) -> list[tuple[str, float, bool]]:
    return [(e["kind"], e["amount"], e["assumed"]) for e in budgets.lines(folder)]


def spent(m: Machine) -> tuple[float, float]:
    day = budgets.figures(m)["day"]
    return day[0], day[1]


# The accepted request, and the contract of what is sent.


def test_the_reservation_is_written_and_used_before_the_server_gets_anything(
    machine: Machine, uno: Path, serve: Serve
) -> None:
    """E04-REQ-03 and 03.2."""
    seen: list[list[tuple[str, float, bool]]] = []

    def answer(sent: httpx.Request) -> httpx.Response:
        seen.append(kinds(uno))
        return ok(TEXT, "52")

    serve(answer)

    spoken = speak(order())

    assert seen == [[("reserved", 100, False), ("used", 100, False)]]
    assert kinds(uno)[-1] == ("settled", 52, False)
    assert spent(machine) == (52, 0)
    assert spoken.speech.audio == AUDIO
    assert (spoken.speech.cost, spoken.reserved) == (Decimal(52), Decimal(100))
    assert "".join(spoken.speech.alignment.characters) == TEXT
    assert spoken.speech.alignment.starts_s[:2] == (0.0, 0.05)
    assert spoken.speech.alignment.ends_s[:2] == (0.05, 0.1)
    assert json.loads(spoken.speech.body) == body(TEXT)
    assert spoken.speech.body.decode() not in repr(spoken)
    assert [w.code for w in spoken.warnings] == ["CREDENTIAL_PROXY"]
    assert "ELEVENLABS" in spoken.warnings[0].message


def test_the_contract_of_the_request(machine: Machine, uno: Path, serve: Serve) -> None:
    fake = serve()

    speak(order("Hola, año."))

    (sent,) = fake.requests
    assert sent.method == "POST"
    assert (sent.url.scheme, sent.url.host, sent.url.port) == ("https", "api.elevenlabs.io", None)
    assert sent.url.path == f"/v1/text-to-speech/{VOICE}/with-timestamps"
    assert dict(sent.url.params) == {"output_format": "mp3_44100_128"}
    assert json.loads(sent.content) == {"text": "Hola, año.", "model_id": MODEL}
    assert sent.headers["content-type"] == "application/json"
    assert sent.headers["accept"] == "application/json"


def test_the_settings_reach_the_body_as_they_were_written(
    machine: Machine, uno: Path, serve: Serve
) -> None:
    """The cache key of story 4 depends on `0` and `0.0` staying apart."""
    fake = serve()
    settings = {"stability": 0.6, "style": 0, "use_speaker_boost": True, "speed": 1.0}

    speak(order(voice_settings=settings, seed=0, previous_text="Antes.", next_text="Luego."))

    sent = fake.requests[0].content.decode("utf-8")
    assert '"style":0,' in sent and '"speed":1.0}' in sent
    assert json.loads(sent) == {
        "text": TEXT,
        "model_id": MODEL,
        "voice_settings": settings,
        "seed": 0,
        "previous_text": "Antes.",
        "next_text": "Luego.",
    }


# Credentials.


def test_in_proxy_mode_no_authentication_header_is_sent(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """INV-2.5; not even one that `netrc` holds for that host."""
    netrc = tmp_path / "netrc"
    netrc.write_text("machine api.elevenlabs.io login someone password hunter2\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    fake = serve()

    speak(order())

    sent = fake.requests[0].headers
    assert not {"xi-api-key", "authorization", "cookie", "proxy-authorization"} & set(sent.keys())
    assert set(sent.keys()) == {
        "accept",
        "accept-encoding",
        "connection",
        "content-length",
        "content-type",
        "host",
        "user-agent",
    }


def every_byte(folder: Path) -> bytes:
    return b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())


def run_speak(
    m: Machine, caplog: pytest.LogCaptureFixture, what: SpeechOrder | None = None
) -> tuple[int, dict[str, Any], str]:
    """The voice as an order of `mcc` would run it, with everything it writes."""
    app = create_app()

    @app.command("say")
    def say() -> CommandResult:
        # What a log of the libraries could show, shown.
        logging.getLogger().setLevel(logging.DEBUG)
        spoken: Spoken = speak(what or order())
        data = {"spoken": repr(spoken)}
        return CommandResult(data=data, text=str(spoken), warnings=spoken.warnings)

    m.capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        code = execute(app, ["say"])
    out, err = m.capsys.readouterr()
    document: dict[str, Any] = json.loads(out)
    assert_contract(document, code)
    return code, document, out + err + caplog.text


@pytest.mark.parametrize(
    "answer",
    [
        lambda sent: ok(TEXT),
        lambda sent: httpx.Response(401, json={"detail": {"status": VALUE, "message": VALUE}}),
        lambda sent: httpx.Response(500, text=sent.headers["xi-api-key"]),
        lambda sent: httpx.Response(200, text=sent.headers["xi-api-key"]),
    ],
    ids=["accepted", "refused", "failed", "nonsense"],
)
def test_the_key_goes_in_its_header_and_nowhere_else(
    machine: Machine,
    uno: Path,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    answer: Callable[[httpx.Request], httpx.Response],
) -> None:
    """INV-2.4: searched in stdout, stderr, the logs and every file of the store."""
    monkeypatch.setenv("MCC_SECRET_ELEVENLABS", VALUE)
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "keychain")
    fake = serve(answer)

    _, _, written = run_speak(machine, caplog)

    assert fake.requests[0].headers["xi-api-key"] == VALUE
    assert "authorization" not in fake.requests[0].headers
    assert VALUE not in written
    assert VALUE.encode() not in every_byte(machine.store)


def test_a_key_of_the_keychain_is_sent(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keyring, "get_password", lambda service, name: VALUE)
    fake = serve()

    spoken = speak(order())

    assert fake.requests[0].headers["xi-api-key"] == VALUE
    assert spoken.warnings == ()


def test_without_a_credential_nothing_is_reserved_nor_sent(
    machine: Machine,
    uno: Path,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INV-2.6: exit code 3."""
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "keychain")
    fake = serve()
    before = budgets.tree(machine.store)

    code, document, _ = run_speak(machine, caplog)

    assert (code, document["error"]["code"]) == (3, "CREDENTIAL_MISSING")
    assert "MCC_SECRET_ELEVENLABS" in document["error"]["message"] + document["error"]["hint"]
    assert fake.requests == []
    assert budgets.tree(machine.store) == before


# The gate denies: nothing arrives (INV-5).


def denial(m: Machine, caplog: pytest.LogCaptureFixture, fake: Fake, code: str) -> dict[str, Any]:
    exit_code, document, _ = run_speak(m, caplog)
    assert (exit_code, document["error"]["code"]) == (exit_code_for(code), code)
    assert fake.requests == []
    error: dict[str, Any] = document["error"]
    return error


@pytest.mark.parametrize("caps", [None, (99, 15000), (1000, 99)], ids=["none", "day", "month"])
def test_what_does_not_fit_gets_a_quote_and_no_request(
    machine: Machine,
    clock: Clock,
    serve: Serve,
    caplog: pytest.LogCaptureFixture,
    caps: tuple[int, int] | None,
) -> None:
    """INV-5 and 5.2: the ledger of a refused request."""
    folder = machine.create()
    if caps:
        budgets.budget(machine, *caps)
    fake = serve()

    error = denial(machine, caplog, fake, "BUDGET_REQUIRED")

    assert exit_code_for("BUDGET_REQUIRED") == 6
    assert error["details"]["quote_id"].startswith("quo_")
    assert error["details"]["estimated"] == 100
    assert [kind for kind, *_ in kinds(folder)] == ["quoted"]


def test_an_approved_quote_lets_that_one_through(machine: Machine, uno: Path, serve: Serve) -> None:
    budgets.budget(machine, 10, 10)
    fake = serve()
    first = order()
    quote_id = failed("BUDGET_REQUIRED", lambda: speak(first)).details["quote_id"]
    budgets.approve(machine, quote_id)

    speak(first)

    assert len(fake.requests) == 1
    failed("BUDGET_REQUIRED", lambda: speak(order()))
    assert len(fake.requests) == 1


@pytest.mark.parametrize("stop", ["paused", "archived", "PAUSE"])
def test_a_stopped_project_sends_nothing(
    machine: Machine, uno: Path, serve: Serve, caplog: pytest.LogCaptureFixture, stop: str
) -> None:
    """INV-5.8."""
    if stop == "PAUSE":
        (machine.store / "PAUSE").touch()
    else:
        machine.ok("project", "pause" if stop == "paused" else "archive", "uno")
    fake = serve()

    denial(machine, caplog, fake, "SPENDING_BLOCKED")


def test_a_ledger_in_doubt_sends_nothing(
    machine: Machine, uno: Path, serve: Serve, caplog: pytest.LogCaptureFixture
) -> None:
    """INV-5.7."""
    budgets.ledger_file(uno).write_text('{"schema_version": 1, "kind"')
    fake = serve()

    error = denial(machine, caplog, fake, "MANIFEST_INVALID")

    assert error["details"]["path"].endswith("202612-nube.jsonl")


@pytest.mark.parametrize("later", ["another day", "expired approval"])
def test_a_grant_that_lapsed_sends_nothing(
    machine: Machine,
    uno: Path,
    clock: Clock,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    later: str,
) -> None:
    fake = serve()
    if later == "expired approval":
        budgets.budget(machine, 10, 10)
        what = order()
        quote_id = failed("BUDGET_REQUIRED", lambda: speak(what)).details["quote_id"]
        budgets.approve(machine, quote_id)
    else:
        what = order()
    real = integrations.reserve_budget

    def slow(*args: Any) -> BudgetGrant:
        grant = real(*args)
        clock.forward(hours=25)
        return grant

    monkeypatch.setattr(wiring, "reserve_budget", slow)

    failed("GRANT_REJECTED", lambda: speak(what))

    assert fake.requests == []
    assert [kind for kind, *_ in kinds(uno)][-2:] == ["reserved", "released"]


@pytest.mark.parametrize("wrong", ["spent", "other project", "other amount", "other service"])
def test_the_adapter_refuses_a_grant_that_is_not_for_this_call(
    machine: Machine, uno: Path, serve: Serve, wrong: str
) -> None:
    """INV-5.3 and 5.4, at the adapter itself."""
    machine.create("dos")
    budgets.budget(machine, project="dos")
    fake = serve()
    synthesizer = elevenlabs.ElevenLabs(fake.transport())
    proxy = integrations.resolve_credential("ELEVENLABS")
    project, provider, amount = "uno", "elevenlabs", 100
    if wrong == "other project":
        project = "dos"
    if wrong == "other amount":
        amount = 99
    if wrong == "other service":
        provider = "higgsfield"
        machine.ok(
            *("project", "set-budget", "uno", "--provider", "higgsfield", "--unit", "credits"),
            *("--daily", "1000", "--monthly", "1000", "--source", "msg-2"),
        )
    grant = reserve_budget(project, provider, "credits", amount, "vid-1", "r1")
    if wrong == "spent":
        synthesizer.synthesize("uno", request(), proxy, grant)
        fake.requests.clear()

    failed("GRANT_REJECTED", lambda: synthesizer.synthesize("uno", request(), proxy, grant))

    assert fake.requests == []


def test_the_same_take_is_not_paid_twice(machine: Machine, uno: Path, serve: Serve) -> None:
    fake = serve()
    what = order()
    speak(what)

    failed("ALREADY_EXISTS", lambda: speak(what))

    assert len(fake.requests) == 1


# How a sent request ends.


def raising(error: type[Exception]) -> Callable[[httpx.Request], httpx.Response]:
    def answer(sent: httpx.Request) -> httpx.Response:
        raise error(f"failed with {sent.headers.get('xi-api-key')}")

    return answer


def status(code: int, **kwargs: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda sent: httpx.Response(code, **kwargs)


def counted(
    machine: Machine,
    uno: Path,
    fake: Fake,
    code: str,
) -> CommandError:
    """E04-REQ-03.3: what may have been charged counts, and is not asked for again."""
    what = order()
    error = failed(code, lambda: speak(what))
    assert len(fake.requests) == 1
    assert kinds(uno)[-1] == ("settled", 100, True)
    assert spent(machine) == (100, 0)
    failed("ALREADY_EXISTS", lambda: speak(what))
    assert len(fake.requests) == 1
    return error


@pytest.mark.parametrize(
    "answer",
    [
        raising(httpx.ReadTimeout),
        raising(httpx.WriteTimeout),
        raising(httpx.ReadError),
        raising(httpx.WriteError),
        raising(httpx.RemoteProtocolError),
        raising(RuntimeError),
        status(500),
        status(502),
        status(502, text="<html>"),
        status(503),
        status(503, headers={"character-cost": "1"}),
        status(504),
        status(408),
        status(302, headers={"location": "https://example.com/"}),
        status(409),
        status(200, text="{", headers={"character-cost": "52"}),
        status(200, content=b"\xff\xfe", headers={"character-cost": "52"}),
        status(200, json=[]),
        status(200, json={"audio_base64": "%%%", "alignment": body("a")["alignment"]}),
        status(200, json={"audio_base64": "", "alignment": body("a")["alignment"]}),
        status(200, json={"audio_base64": "YQ=="}),
        status(
            200,
            json=body("ab") | {"alignment": body("ab")["alignment"] | {"characters": ["a"]}},
        ),
    ],
)
def test_a_lost_or_broken_answer_counts_what_was_reserved(
    machine: Machine,
    uno: Path,
    serve: Serve,
    answer: Callable[[httpx.Request], httpx.Response],
) -> None:
    """The ledger of a lost response. What counts is never `retryable`: it would pay twice."""
    fake = serve(answer)

    error = counted(machine, uno, fake, "PROVIDER_UNAVAILABLE")

    assert (exit_code_for(error.code), error.retryable) == (8, False)
    assert "la cuenta y el libro de gasto" in error.hint
    assert error.__context__ is None


def cut_short(code: int, cost: str) -> Callable[[httpx.Request], httpx.Response]:
    """Headers that arrive, and a body that does not."""

    def chunks() -> Iterator[bytes]:
        yield b"{"
        raise httpx.ReadError("cut")

    return lambda sent: httpx.Response(code, headers={"character-cost": cost}, content=chunks())


@pytest.mark.parametrize(
    "answer",
    [
        status(200, text="{", headers={"character-cost": "130"}),
        status(500, headers={"character-cost": "130"}),
        status(422, headers={"character-cost": "130"}),
        cut_short(200, "130"),
    ],
    ids=["broken", "failed", "refused", "cut"],
)
def test_a_known_cost_above_the_reservation_counts_whole_on_a_failure(
    machine: Machine,
    uno: Path,
    serve: Serve,
    answer: Callable[[httpx.Request], httpx.Response],
) -> None:
    serve(answer)

    error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert kinds(uno)[-1] == ("settled", 130, False)
    assert spent(machine) == (130, 0)
    assert not error.retryable
    assert error.details["warnings"] == ["SPEND_OVERRUN"]
    assert "30 credits" in error.hint


@pytest.mark.parametrize("cost", [None, "", "abc", "-1", "1e3", "52, 52", "NaN", "9" * 12])
def test_an_answer_without_a_usable_cost_keeps_the_audio_and_counts_the_reservation(
    machine: Machine, uno: Path, serve: Serve, cost: str | None
) -> None:
    serve(lambda sent: ok(TEXT, cost))

    spoken = speak(order())

    assert (spoken.speech.audio, spoken.speech.cost) == (AUDIO, None)
    assert kinds(uno)[-1] == ("settled", 100, True)
    assert "SPEND_ASSUMED" in [w.code for w in spoken.warnings]


def test_a_cost_above_the_estimate_is_recorded_and_warned(
    machine: Machine, uno: Path, serve: Serve
) -> None:
    serve(lambda sent: ok(TEXT, "130"))

    spoken = speak(order())

    assert kinds(uno)[-1] == ("settled", 130, False)
    assert "SPEND_OVERRUN" in [w.code for w in spoken.warnings]


def test_paid_audio_is_not_lost_when_the_ledger_cannot_be_closed(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any) -> None:
        raise CommandError("MANIFEST_INVALID", "No se ha podido cerrar.", "No repitas.")

    monkeypatch.setattr(wiring, "settle_grant", broken)
    serve()

    spoken = speak(order())

    assert spoken.speech.audio == AUDIO
    assert "SPEND_NOT_SETTLED" in [w.code for w in spoken.warnings]
    assert spent(machine) == (0, 100)


@pytest.mark.parametrize(
    ("answer", "code", "retryable"),
    [
        (status(400), "PROVIDER_UNAVAILABLE", False),
        (status(401), "AUTH_REJECTED", False),
        (status(402), "PROVIDER_UNAVAILABLE", False),
        (status(403), "AUTH_REJECTED", False),
        (status(404), "PROVIDER_UNAVAILABLE", False),
        (status(413), "PROVIDER_UNAVAILABLE", False),
        (status(422), "PROVIDER_UNAVAILABLE", False),
        (status(429), "PROVIDER_UNAVAILABLE", True),
        (raising(httpx.ConnectError), "PROVIDER_UNAVAILABLE", True),
        (raising(httpx.ConnectTimeout), "PROVIDER_UNAVAILABLE", True),
        (raising(httpx.PoolTimeout), "PROVIDER_UNAVAILABLE", True),
        (raising(httpx.ProxyError), "PROVIDER_UNAVAILABLE", True),
    ],
)
def test_what_the_provider_refused_or_never_got_is_released(
    machine: Machine,
    uno: Path,
    serve: Serve,
    answer: Callable[[httpx.Request], httpx.Response],
    code: str,
    retryable: bool,
) -> None:
    """E04-REQ-03.4."""
    fake = serve(answer)

    error = failed(code, lambda: speak(order()))

    assert (exit_code_for(code), error.retryable) == (8, retryable)
    assert len(fake.requests) == 1
    assert kinds(uno)[-1] == ("released", 100, False)
    assert spent(machine) == (0, 0)


def test_a_refusal_that_states_a_cost_is_charged(machine: Machine, uno: Path, serve: Serve) -> None:
    serve(status(429, headers={"character-cost": "7"}))

    error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert kinds(uno)[-1] == ("settled", 7, False)
    assert not error.retryable
    assert "No se ha cobrado" not in error.hint


@pytest.mark.parametrize(
    ("word", "says"),
    [
        ("quota_exceeded", "cuota"),
        ("missing_permissions", "permiso"),
        ("invalid_api_key", "Rechaza la credencial"),
        ("something_new", "Rechaza la credencial"),
    ],
)
def test_a_401_says_what_the_provider_means(
    machine: Machine, uno: Path, serve: Serve, word: str, says: str
) -> None:
    serve(status(401, json={"detail": {"status": word, "message": "do not echo me"}}))

    error = failed("AUTH_REJECTED", lambda: speak(order()))

    said = f"{error.message} {error.hint} {error.details}"
    assert says in error.message
    assert ("Rechaza la credencial" in error.message) == (says == "Rechaza la credencial")
    assert "do not echo me" not in said and "something_new" not in said
    assert kinds(uno)[-1] == ("released", 100, False)


def test_a_refused_key_names_the_reference(machine: Machine, uno: Path, serve: Serve) -> None:
    serve(status(401, json={"detail": {"status": "invalid_api_key", "message": "no"}}))

    error = failed("AUTH_REJECTED", lambda: speak(order()))

    assert "MCC_SECRET_ELEVENLABS" in error.message + error.hint
    assert error.details == {
        "status": 401,
        "credential_ref": "ELEVENLABS",
        "provider_status": "invalid_api_key",
    }


@pytest.mark.parametrize(
    "answer",
    [
        status(422, text="<html>" * 100_000),
        status(422, json={"detail": "a sentence"}),
        status(422, json={"detail": {"status": "Has Spaces " * 40}}),
        status(422, json=[1]),
    ],
)
def test_only_a_short_status_word_of_the_provider_is_repeated(
    machine: Machine, uno: Path, serve: Serve, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    serve(answer)

    error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert error.details == {"status": 422, "credential_ref": "ELEVENLABS"}
    assert len(error.message) < 300


@pytest.mark.parametrize("limit", ["size", "time"])
def test_an_answer_without_end_is_cut_and_counted(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    if limit == "size":
        monkeypatch.setattr(elevenlabs, "MAX_RESPONSE_BYTES", 10)
    else:
        monkeypatch.setattr(elevenlabs, "DEADLINE_S", -1.0)
    fake = serve()

    counted(machine, uno, fake, "PROVIDER_UNAVAILABLE")


def test_the_timeouts_are_explicit_and_the_client_keeps_the_defaults_of_the_cloud(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SP-14: `trust_env` and `verify` as they come."""
    seen: dict[str, Any] = {}
    real = httpx.Client

    def client(**kwargs: Any) -> httpx.Client:
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    serve()

    speak(order())

    assert set(seen) == {"transport", "timeout"}
    timeout: httpx.Timeout = seen["timeout"]
    assert None not in (timeout.connect, timeout.read, timeout.write, timeout.pool)


# On a real socket of this machine.


class Local(httpx.BaseTransport):
    """Sends to 127.0.0.1 what was meant for the provider, over a real connection."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._real = httpx.HTTPTransport()

    def handle_request(self, sent: httpx.Request) -> httpx.Response:
        sent.url = sent.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        return self._real.handle_request(sent)


def listen(serve_one: Callable[[socket.socket], None]) -> tuple[socket.socket, list[bytes]]:
    server = socket.create_server(("127.0.0.1", 0))
    received: list[bytes] = []

    def accept() -> None:
        try:
            connection, _ = server.accept()
        except OSError:
            return
        with connection:
            received.append(connection.recv(65536))
            serve_one(connection)

    threading.Thread(target=accept, daemon=True).start()
    return server, received


def silent(connection: socket.socket) -> None:
    time.sleep(1)


def reset(connection: socket.socket) -> None:
    linger = b"\x01\x00\x00\x00\x00\x00\x00\x00"
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)


def cut(connection: socket.socket) -> None:
    head = b"HTTP/1.1 200 OK\r\ncharacter-cost: 5\r\nContent-Length: 999\r\n\r\n"
    connection.sendall(head + b'{"audio')


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(elevenlabs, "TIMEOUT", httpx.Timeout(0.3))
    yield


@pytest.mark.parametrize("behaviour", [silent, reset, cut])
def test_a_connection_lost_after_sending_counts(
    machine: Machine,
    uno: Path,
    quick: None,
    monkeypatch: pytest.MonkeyPatch,
    behaviour: Callable[[socket.socket], None],
) -> None:
    server, received = listen(behaviour)
    monkeypatch.setattr(wiring, "_transport", lambda: Local(server.getsockname()[1]))
    with server:
        error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert not error.retryable
    assert received[0].startswith(b"POST /v1/text-to-speech/")
    assert kinds(uno)[-1] == ("settled", 100, True)


def drip_headers(connection: socket.socket) -> None:
    """A header byte every so often: no single read ever times out."""
    try:
        connection.sendall(b"HTTP/1.1 200 OK\r\nx-slow: ")
        for _ in range(60):
            time.sleep(0.1)
            connection.sendall(b"a")
    except OSError:
        return


def test_the_deadline_covers_the_headers_too(
    machine: Machine, uno: Path, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(elevenlabs, "DEADLINE_S", 0.5)
    server, received = listen(drip_headers)
    monkeypatch.setattr(wiring, "_transport", lambda: Local(server.getsockname()[1]))
    started = time.monotonic()
    with server:
        error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert time.monotonic() - started < 3
    assert not error.retryable
    assert received[0].startswith(b"POST /v1/text-to-speech/")
    assert kinds(uno)[-1] == ("settled", 100, True)


def test_a_refused_connection_spends_nothing(
    machine: Machine, uno: Path, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.create_server(("127.0.0.1", 0)) as closed:
        port = closed.getsockname()[1]
    monkeypatch.setattr(wiring, "_transport", lambda: Local(port))

    failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert kinds(uno)[-1] == ("released", 100, False)


# What the caller gives.


@pytest.mark.parametrize(
    ("field", "changes"),
    [
        ("text", {"text": ""}),
        ("text", {"text": "  "}),
        ("text", {"text": "a" * 10_001}),
        ("text", {"text": "a\ud800"}),
        ("text", {"text": "mi clave: " + VALUE}),
        ("previous_text", {"previous_text": VALUE}),
        ("next_text", {"next_text": VALUE}),
        ("previous_text", {"previous_text": "a\ud800"}),
        ("voice_id", {"voice_id": ""}),
        ("voice_id", {"voice_id": "../user"}),
        ("voice_id", {"voice_id": "a/b"}),
        ("voice_id", {"voice_id": "a?b=1"}),
        ("voice_id", {"voice_id": "a%2e"}),
        ("voice_id", {"voice_id": "a\n"}),
        ("voice_id", {"voice_id": VALUE}),
        ("model_id", {"model_id": "A B"}),
        ("model_id", {"model_id": VALUE}),
        ("seed", {"seed": -1}),
        ("seed", {"seed": 2**32}),
        ("seed", {"seed": True}),
        ("voice_settings", {"voice_settings": {"stability": float("nan")}}),
        ("voice_settings", {"voice_settings": {"stability": "high"}}),
        ("voice_settings", {"voice_settings": {VALUE: 1}}),
    ],
)
def test_a_request_that_means_nothing_is_refused_before_anything(
    machine: Machine, uno: Path, serve: Serve, field: str, changes: dict[str, Any]
) -> None:
    fake = serve()
    text = changes.pop("text", TEXT)

    error = failed("MANIFEST_INVALID", lambda: speak(order(text, **changes)))

    assert error.details == {"field": field}
    assert VALUE not in f"{error} {error.hint}"
    assert fake.requests == []
    assert not (uno / "spend").exists()


def test_spending_in_one_project_leaves_the_other_as_it_was(
    machine: Machine, uno: Path, serve: Serve
) -> None:
    """INV-13."""
    dos = machine.create("dos")
    budgets.budget(machine, project="dos")
    settle_grant(reserve_budget("dos", "elevenlabs", "credits", 5, "vid-9", "other"), 5)
    before = budgets.tree(dos)
    serve()

    speak(order())

    assert budgets.tree(dos) == before
    assert kinds(uno)[-1] == ("settled", 52, False)


def test_the_estimate_counts_the_text_and_not_its_neighbours(
    machine: Machine, uno: Path, serve: Serve
) -> None:
    serve()

    spoken = speak(order("año 🏍", previous_text="a" * 50))

    assert spoken.reserved == Decimal(6)


def test_a_client_that_cannot_be_built_sends_and_spends_nothing(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(**kwargs: Any) -> httpx.Client:
        raise ValueError("proxy http://user:hunter2@host")

    monkeypatch.setattr(httpx, "Client", broken)
    fake = serve()

    error = failed("PROVIDER_UNAVAILABLE", lambda: speak(order()))

    assert "hunter2" not in f"{error} {error.hint} {error.details}"
    assert fake.requests == []
    assert kinds(uno)[-1] == ("released", 100, False)


def test_a_status_word_that_holds_the_key_is_not_repeated(
    machine: Machine, uno: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "only_lowercase_" + "value_of_a_key"
    monkeypatch.setenv("MCC_SECRET_ELEVENLABS", key)
    serve(status(401, json={"detail": {"status": key}}))

    error = failed("AUTH_REJECTED", lambda: speak(order()))

    assert key not in f"{error} {error.hint} {error.details}"
