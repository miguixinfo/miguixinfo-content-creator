"""Story 9.4, second part: asked for once and paid once (E09-REQ-08, INV-5, INV-13).

The service is invented and its provider is a fake in memory: nothing real is ever reached.
"""

import json
import multiprocessing
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from multiprocessing.context import ForkProcess
from multiprocessing.queues import Queue
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from mcc.integrations import wiring
from mcc.integrations.application.gate import Gate
from mcc.shared.api import WRITE_LOCKED, CommandError
from mcc.workspace.adapters.outbound.manifests import Disk
from tests.integration import test_budget as budgets
from tests.integration import test_generate_plan as plans
from tests.support import generation
from tests.support.contracts import load
from tests.support.elevenlabs import Fake

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
tree = budgets.tree
repo = plans.repo
cap = plans.cap
failed = plans.failed
generate = plans.generate
human = plans.human

KEY = "sk_" + "4b7d9f1a3c5e8024" * 2
PROMPT = "Un faro al amanecer."
# `--wait 0`: these are about asking; following is in `test_generate_follow`.
ORDER = ("--execute", "--wait", "0")


@pytest.fixture(autouse=True)
def key(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCC_SECRET_INVENTADO", KEY)


Answering = Callable[[httpx.Request], httpx.Response]
Serve = Callable[..., Fake]


def accepted(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"id": "job-77"})


def replying(status: int, body: dict[str, Any] | None = None) -> Answering:
    return lambda request: httpx.Response(status, json=body or {})


def raising(kind: type[httpx.RequestError]) -> Answering:
    def answer(request: httpx.Request) -> httpx.Response:
        raise kind("cut", request=request)

    return answer


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Serve:
    def start(answer: Answering = accepted) -> Fake:
        fake = Fake(answer)
        monkeypatch.setattr(wiring, "_transport", fake.transport)
        return fake

    return start


def job_files(m: Machine, project: str = "uno") -> list[Path]:
    return sorted(m.folder(project).glob("library/generated/*/job.json"))


def job_of(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.validate(document, load("generation-job.schema.json"))
    return document


def ledger(m: Machine, project: str = "uno") -> list[dict[str, Any]]:
    files = sorted(m.folder(project).glob("spend/*.jsonl"))
    lines = [line for file in files for line in file.read_text(encoding="utf-8").splitlines()]
    return [json.loads(line) for line in lines]


def kinds(m: Machine) -> list[str]:
    return [line["kind"] for line in ledger(m)]


def events(m: Machine) -> list[dict[str, Any]]:
    files = sorted(m.folder("uno").glob("events/*.jsonl"))
    lines = [line for file in files for line in file.read_text(encoding="utf-8").splitlines()]
    found = [json.loads(line) for line in lines]
    return [event for event in found if event["type"].startswith("generation.")]


def remaining(m: Machine) -> float:
    document = m.ok("budget", "status", "--project", "uno")
    return float(document["data"]["items"][0]["day"]["remaining"])


def test_it_is_sent_once_and_kept_with_its_reservation(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    cap(machine)
    fake = serve()

    document = machine.ok(*generate(*ORDER))

    assert len(fake.requests) == 1 and fake.requests[0].headers["x-api-key"] == KEY
    assert document["meta"]["executed"] is True and document["data"]["changed"] is True
    [path] = job_files(machine)
    job = job_of(path)
    assert (job["status"], job["remote_id"], job["reserved"]) == ("submitted", "job-77", 0.5)
    assert job["reservation_id"] == ledger(machine)[0]["entry_id"]
    assert ledger(machine)[0]["request_id"] == job["job_id"]
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5
    spent = document["data"]["job"]["spend"]
    assert (spent["state"], spent["counted"]) == ("open", 0.5)
    [event] = events(machine)
    assert (event["type"], event["subject_id"]) == ("generation.submitted", job["job_id"])
    assert event["reason"] == f"sha256:{job['request_sha256']}"
    assert KEY not in path.read_text(encoding="utf-8") + str(document)
    assert PROMPT not in str(document) + str(events(machine))


def test_the_same_request_is_not_paid_twice_unless_asked_again(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    cap(machine)
    fake = serve()
    first = machine.ok(*generate(*ORDER))["data"]["job"]["job_id"]

    repeated = machine.ok(*generate(*ORDER))

    assert repeated["data"]["changed"] is False and repeated["meta"]["executed"] is False
    assert repeated["data"]["job"]["job_id"] == first and len(fake.requests) == 1

    again = machine.ok(*generate(*ORDER, "--again"))

    assert again["data"]["job"]["job_id"] != first and len(fake.requests) == 2
    assert len({job_of(p)["reservation_id"] for p in job_files(machine)}) == 2
    assert remaining(machine) == 1


def test_the_cap_is_what_is_reserved_and_an_estimate_over_it_is_not_asked(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    cap(machine)
    fake = serve()

    failed(machine, 6, "COST_CAP_REQUIRED", *generate(*ORDER, "--max-cost", "0.4"))
    assert not fake.requests and not job_files(machine) and not ledger(machine)

    plan = machine.ok(*generate("--max-cost", "1.2"))["data"]["plan"]
    job = machine.ok(*generate(*ORDER, "--max-cost", "1.2"))["data"]["job"]

    assert (plan["estimated"], plan["reserve"]) == (0.5, 1.2)
    assert (job["reserved"], job["spend"]["counted"]) == (1.2, 1.2)


def test_an_unknown_cost_needs_the_yes_of_the_owner_each_time(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    generation.install(repo, estimate="unknown")
    cap(machine)
    fake = serve()
    order = generate(*ORDER, "--max-cost", "1")

    failed(machine, 6, "COST_CAP_REQUIRED", *generate(*ORDER))
    refused = failed(machine, 6, "BUDGET_REQUIRED", *order)

    assert not fake.requests and refused["error"]["details"]["reason"] == "cost_unknown"
    quote = refused["error"]["details"]["quote_id"]
    machine.ok("budget", "approve", quote, "--project", "uno", "--source", "msg-2")
    job = machine.ok(*order)["data"]["job"]

    assert len(fake.requests) == 1 and job["reserved"] == 1 and len(job_files(machine)) == 1
    failed(machine, 6, "BUDGET_REQUIRED", *order, "--again")
    assert len(fake.requests) == 1


@pytest.mark.parametrize("arrange", ["no_cap", "used_up", "paused", "store_paused"])
def test_nothing_is_sent_without_budget(
    machine: Machine, repo: Path, serve: Serve, arrange: str
) -> None:
    if arrange != "no_cap":
        cap(machine, 0.4 if arrange == "used_up" else 2)
    if arrange == "paused":
        machine.ok("project", "pause", "uno")
    if arrange == "store_paused":
        (machine.store / "PAUSE").write_text("", encoding="utf-8")
    fake = serve()

    status, document = machine.run(*generate(*ORDER))

    assert status == 6, document
    assert not fake.requests and "used" not in kinds(machine)


@pytest.mark.parametrize(
    "answer",
    [
        raising(httpx.ReadError),
        replying(408),
        replying(409),
        replying(500),
        replying(502),
        replying(503),
        replying(504),
        replying(200, {"nothing": 1}),
        replying(200, {"id": "con espacios no"}),
        replying(200, {"id": "job\n77"}),
        replying(200, {"id": "job\u000077"}),
        replying(200, {"id": "x" * 513}),
    ],
)
def test_in_doubt_it_counts_and_is_not_repeated(
    machine: Machine, repo: Path, serve: Serve, answer: Answering
) -> None:
    cap(machine)
    fake = serve(answer)

    lost = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))
    repeated = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))

    assert lost["error"]["retryable"] is False and repeated["error"]["retryable"] is False
    assert "Puede que se hayan gastado 0.5 usd" in lost["error"]["hint"]
    assert len(fake.requests) == 1 and kinds(machine) == ["reserved", "used"]
    assert remaining(machine) == 1.5
    assert job_of(job_files(machine)[0])["status"] == "unknown"
    assert [e["type"] for e in events(machine)] == ["generation.unknown"]


@pytest.mark.parametrize(
    ("answer", "code", "retryable"),
    [
        (raising(httpx.ConnectError), "PROVIDER_UNAVAILABLE", True),
        (replying(429), "PROVIDER_UNAVAILABLE", True),
        (replying(401), "AUTH_REJECTED", False),
        (replying(422), "GENERATION_FAILED", False),
    ],
)
def test_a_refusal_frees_the_reservation(
    machine: Machine, repo: Path, serve: Serve, answer: Answering, code: str, retryable: bool
) -> None:
    cap(machine)
    fake = serve(answer)

    refused = failed(machine, 8, code, *generate(*ORDER))

    assert refused["error"]["retryable"] is retryable
    assert kinds(machine) == ["reserved", "used", "released"] and remaining(machine) == 2
    assert job_of(job_files(machine)[0])["status"] == "failed"
    assert [e["type"] for e in events(machine)] == ["generation.failed"]

    # It was not charged, so the order can be repeated and pays a new one.
    failed(machine, 8, code, *generate(*ORDER))
    assert len(fake.requests) == 2 and len(job_files(machine)) == 2


def test_a_refusal_that_charged_counts(machine: Machine, repo: Path, serve: Serve) -> None:
    cap(machine)
    fake = serve(replying(429, {"charged": 0.2}))

    refused = failed(machine, 8, "PROVIDER_UNAVAILABLE", *generate(*ORDER))
    again = machine.ok(*generate(*ORDER))

    assert refused["error"]["retryable"] is False and remaining(machine) == 1.8
    assert kinds(machine) == ["reserved", "used", "settled"]
    assert again["data"]["changed"] is False and len(fake.requests) == 1


CHARGED = "return None if cost is None else Decimal(str(cost))"


@pytest.mark.parametrize("cost", ['"0.4"', 'float("nan")', "-1", "2000000000", "True"])
@pytest.mark.parametrize("status", [422, 429])
def test_a_cost_that_makes_no_sense_is_taken_as_charged(
    machine: Machine, repo: Path, serve: Serve, status: int, cost: str
) -> None:
    assert CHARGED in generation.ADAPTER
    generation.install(repo, generation.ADAPTER.replace(CHARGED, f"return {cost}"))
    cap(machine)
    serve(replying(status))

    lost = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))["error"]

    assert lost["retryable"] is False and "No se ha cobrado nada" not in lost["hint"]
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5
    assert job_of(job_files(machine)[0])["status"] == "unknown"


def locked(*args: Any, **kwargs: Any) -> Any:
    raise CommandError(WRITE_LOCKED, "Ocupado.", "Repite.", retryable=True)


def test_a_release_that_fails_is_not_retryable(
    machine: Machine, repo: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    serve(replying(429))
    monkeypatch.setattr(Gate, "release", locked)

    refused = failed(machine, 8, "PROVIDER_UNAVAILABLE", *generate(*ORDER))["error"]

    assert refused["retryable"] is False and "reserva se ha liberado" not in refused["hint"]
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5


@pytest.mark.parametrize("steps", [("reserve",), ("use",), ("use", "release")])
def test_a_lock_while_asking_is_an_error_and_not_the_old_job(
    machine: Machine,
    repo: Path,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    steps: tuple[str, ...],
) -> None:
    cap(machine)
    fake = serve()
    machine.ok(*generate(*ORDER))
    broken: list[str] = []

    def once(step: str) -> Callable[..., Any]:
        real = getattr(Gate, step)

        def call(*args: Any, **kwargs: Any) -> Any:
            if step in broken:
                return real(*args, **kwargs)
            broken.append(step)
            return locked()

        return call

    for step in steps:
        monkeypatch.setattr(Gate, step, once(step))

    status, document = machine.run(*generate(*ORDER, "--again"))

    assert status != 0 and document["ok"] is False, document
    assert document["error"]["code"] == "WRITE_LOCKED" and len(fake.requests) == 1
    assert broken == list(steps)


@pytest.mark.parametrize(("day", "stale"), [(1, False), (2, True)])
def test_an_old_price_is_warned_when_asking_too(
    machine: Machine, repo: Path, serve: Serve, clock: budgets.Clock, day: int, stale: bool
) -> None:
    # Read on 2026-12-01: 90 and 91 days later.
    clock.now = datetime(2027, 3, day, 12, 0, tzinfo=UTC)
    cap(machine)
    serve()

    document = machine.ok(*generate(*ORDER))

    assert ("PRICE_STALE" in [w["code"] for w in document["warnings"]]) is stale


@pytest.mark.parametrize("error", [CommandError, OSError])
def test_a_ledger_that_cannot_be_read_after_paying_still_says_it_was_paid(
    machine: Machine,
    repo: Path,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    error: type[Exception],
) -> None:
    cap(machine)

    def break_the_ledger(request: httpx.Request) -> httpx.Response:
        def refuse(*args: Any) -> Any:
            if error is OSError:
                raise OSError("gone")
            locked()

        monkeypatch.setattr(Gate, "holds", refuse)
        return accepted(request)

    serve(break_the_ledger)

    document = machine.ok(*generate(*ORDER))

    job = document["data"]["job"]
    assert document["meta"]["executed"] is True and job["remote_id"] == "job-77"
    assert job["spend"]["state"] == "unconfirmed" and job["spend"]["counted"] is None
    assert [w["code"] for w in document["warnings"]] == ["LEDGER_UNREADABLE"]


@pytest.mark.parametrize(
    "number",
    ["operations/abc", "projects/p-1/models/veo/operations/" + "7" * 200, "../../fuera?x=1#y"],
)
def test_the_number_of_a_provider_is_data_and_never_a_path(
    machine: Machine, repo: Path, serve: Serve, number: str
) -> None:
    cap(machine)
    serve(replying(200, {"id": number}))

    document = machine.ok(*generate(*ORDER))

    [path] = job_files(machine)
    assert job_of(path)["remote_id"] == number == document["data"]["job"]["remote_id"]
    assert path.parent.name == document["data"]["job"]["job_id"]
    assert [p.name for p in path.parent.iterdir()] == ["job.json"]
    assert not list(machine.store.rglob("*fuera*")) and not list(machine.store.rglob("*abc*"))


def test_a_site_not_declared_is_not_asked(machine: Machine, repo: Path, serve: Serve) -> None:
    generation.install(repo, domains=["otro.inventado.test"])
    cap(machine)
    fake = serve()

    failed(machine, 7, "INTEGRATION_NOT_RUNNABLE", *generate(*ORDER))

    assert not fake.requests and kinds(machine) == ["reserved", "released"]


@pytest.mark.parametrize("arrange", ["no_credential", "adapter", "archived", "secret"])
def test_what_cannot_be_asked_holds_nothing(
    machine: Machine, repo: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, arrange: str
) -> None:
    cap(machine)
    fake = serve()
    if arrange == "no_credential":
        monkeypatch.delenv("MCC_SECRET_INVENTADO")
        monkeypatch.setenv("MCC_CREDENTIALS_MODE", "keychain")
        monkeypatch.setattr(wiring, "read_keychain", lambda ref: None)
    if arrange == "adapter":
        generation.install(repo, generation.ADAPTER.replace("def submit(", "def other("))
    if arrange == "archived":
        machine.ok("project", "archive", "uno")
    if arrange == "secret":
        (repo / "prompt.txt").write_text(f"Usa {KEY}", encoding="utf-8")

    status, document = machine.run(*generate(*ORDER))

    assert status != 0 and KEY not in str(document), document
    assert not fake.requests and not ledger(machine) and not job_files(machine)


def edit(path: Path, **changes: Any) -> None:
    path.write_text(json.dumps(job_of(path) | changes), encoding="utf-8")


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "failed"},
        {"status": "prepared", "reservation_id": None, "remote_id": None},
        {"reserved": 0.0001, "estimated": 0.0001},
        {"reservation_id": "spn_" + "0" * 26},
        {"prompt": "otro texto"},
    ],
)
def test_an_edited_job_pays_and_closes_nothing(
    machine: Machine, repo: Path, serve: Serve, changes: dict[str, Any]
) -> None:
    cap(machine)
    fake = serve()
    machine.ok(*generate(*ORDER))
    edit(job_files(machine)[0], **changes)
    before = ledger(machine)

    machine.run(*generate(*ORDER))

    assert len(fake.requests) == 1 and ledger(machine) == before
    assert remaining(machine) == 1.5


def test_a_job_that_is_gone_is_still_paid_in_the_ledger(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    cap(machine)
    fake = serve()
    machine.ok(*generate(*ORDER))
    job_files(machine)[0].unlink()

    failed(machine, 5, "ALREADY_EXISTS", *generate(*ORDER))

    assert len(fake.requests) == 1


def test_only_the_named_project_changes(machine: Machine, repo: Path, serve: Serve) -> None:
    machine.create("dos")
    cap(machine)
    cap(machine, project="dos")
    fake = serve()
    machine.ok(*generate(*ORDER, project="dos"))
    before = tree(machine.folder("dos"))

    machine.ok(*generate(*ORDER))

    assert tree(machine.folder("dos")) == before and len(fake.requests) == 2
    assert len(job_files(machine)) == len(job_files(machine, "dos")) == 1


def test_a_paid_request_that_cannot_be_written_gives_its_number(
    machine: Machine, repo: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    real = Disk.replace

    def break_the_disk(request: httpx.Request) -> httpx.Response:
        def refuse(self: Disk, source: Path, target: Path) -> None:
            if target.name == "job.json":
                raise OSError("disk full")
            real(self, source, target)

        monkeypatch.setattr(Disk, "replace", refuse)
        return accepted(request)

    fake = serve(break_the_disk)

    error = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))["error"]

    assert "está pagada" in error["message"] and error["details"]["remote_id"] == "job-77"
    assert error["retryable"] is False and remaining(machine) == 1.5
    monkeypatch.setattr(Disk, "replace", real)
    failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))
    assert len(fake.requests) == 1


def test_without_its_job_written_nothing_is_sent_and_the_hold_is_freed(
    machine: Machine, repo: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    fake = serve()
    real = Disk.replace
    written: list[Path] = []

    def only_the_first(self: Disk, source: Path, target: Path) -> None:
        if target.name == "job.json":
            written.append(target)
            if len(written) > 1:
                raise OSError("disk full")
        real(self, source, target)

    monkeypatch.setattr(Disk, "replace", only_the_first)

    status, _ = machine.run(*generate(*ORDER))

    assert status != 0 and not fake.requests
    assert kinds(machine) == ["reserved", "released"] and remaining(machine) == 2


@pytest.mark.parametrize("break_it", ["charged", "unreadable"])
def test_what_cannot_be_understood_is_never_taken_for_free(
    machine: Machine, repo: Path, serve: Serve, break_it: str
) -> None:
    cap(machine)
    if break_it == "charged":
        generation.install(repo, generation.ADAPTER.replace('.get("charged")', '["charged"]'))
        serve(replying(422))
        failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))
        assert kinds(machine) == ["reserved", "used"]
    else:
        fake = serve()
        machine.ok(*generate(*ORDER))
        job_files(machine)[0].write_text("{", encoding="utf-8")
        status, document = machine.run(*generate(*ORDER, "--again"))
        assert status == 0 and len(fake.requests) == 2, document
        assert [w["code"] for w in document["warnings"]] == ["JOB_UNREADABLE"]


def test_the_text_says_what_was_spent_or_may_have_been(
    machine: Machine, repo: Path, serve: Serve, capsys: pytest.CaptureFixture[str]
) -> None:
    cap(machine)
    serve()

    sent = human(machine, capsys, 0, *generate(*ORDER))
    serve(replying(500))
    lost = human(machine, capsys, 9, *generate(*ORDER, "--param", "seconds=1"))

    assert "Reservados 0.5 usd, aún sin cerrar" in sent
    assert "Puede que se hayan gastado 0.1 usd" in lost


# Processes that die, and two at once.

FORK = multiprocessing.get_context("fork")


def _child(machine: Machine, args: tuple[str, ...], out: "Queue[tuple[int, str]]") -> None:
    status, document = machine.run(*args)
    out.put((status, json.dumps(document)))


def start(machine: Machine, *args: str) -> tuple[ForkProcess, "Queue[tuple[int, str]]"]:
    out: Queue[tuple[int, str]] = FORK.Queue()
    process = FORK.Process(target=_child, args=(machine, args, out))
    process.start()
    return process, out


def test_a_process_that_dies_before_sending_can_be_asked_again(
    machine: Machine, repo: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    fake = serve()
    real = Gate.reserve

    def die(self: Gate, *args: Any, **kwargs: Any) -> Any:
        real(self, *args, **kwargs)
        os._exit(17)

    with monkeypatch.context() as patch:
        patch.setattr(Gate, "reserve", die)
        process, _ = start(machine, *generate(*ORDER))
        process.join(30)

    assert process.exitcode == 17 and job_of(job_files(machine)[0])["status"] == "prepared"
    machine.ok(*generate(*ORDER))
    assert len(fake.requests) == 1
    # What the dead run held stays counted: the doubt never frees the cap.
    assert remaining(machine) == 1


def test_a_process_that_dies_while_sending_leaves_it_unknown(
    machine: Machine, repo: Path, serve: Serve
) -> None:
    cap(machine)
    serve(lambda request: os._exit(17))
    process, _ = start(machine, *generate(*ORDER))
    process.join(30)
    fake = serve()

    failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ORDER))

    assert process.exitcode == 17 and job_of(job_files(machine)[0])["status"] == "submitting"
    assert not fake.requests and remaining(machine) == 1.5


@pytest.mark.parametrize("again", [(), ("--again",)])
def test_two_processes_at_once_pay_once(
    machine: Machine, repo: Path, serve: Serve, tmp_path: Path, again: tuple[str, ...]
) -> None:
    cap(machine)
    sent = tmp_path / "sent"

    def slow(request: httpx.Request) -> httpx.Response:
        with sent.open("a") as file:
            file.write("x")
        # Long enough for the other one to ask while this one is in hand.
        time.sleep(3)
        return accepted(request)

    serve(slow)
    first = start(machine, *generate(*ORDER, *again))
    deadline = time.monotonic() + 30
    while not sent.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    second = start(machine, *generate(*ORDER, *again))
    results = []
    for process, out in (first, second):
        results.append(out.get(timeout=60))
        process.join(30)

    documents = [json.loads(document) for _, document in results]
    assert [status for status, _ in results] == [0, 0], documents
    assert sent.read_text() == "x" and kinds(machine).count("reserved") == 1
    assert [d["data"]["changed"] for d in documents] == [True, False]
    assert len({d["data"]["job"]["job_id"] for d in documents}) == 1
