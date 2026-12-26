"""Story 9.4, third part: following a paid job and closing what it cost (E09-REQ-08.3, 08.7
and 08.9, INV-5, INV-13).

The service is invented and its provider is a fake in memory: nothing real is ever reached. A
paid request is a `POST`; following only ever makes a `GET`.
"""

import hashlib
import itertools
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcc.integrations import wiring
from mcc.integrations.adapters.outbound.job_file import job_bytes
from mcc.integrations.application import jobs as following
from mcc.shared.api import WRITE_LOCKED, CommandError
from mcc.workspace.api import store_lock
from tests.integration import test_budget as budgets
from tests.integration import test_generate_execute as asking
from tests.integration import test_generate_plan as plans
from tests.support import generation
from tests.support.elevenlabs import Fake

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
tree = budgets.tree
repo = plans.repo
key = asking.key
cap = plans.cap
failed = plans.failed
generate = plans.generate
human = plans.human
job_files = asking.job_files
job_of = asking.job_of
ledger = asking.ledger
kinds = asking.kinds
events = asking.events
remaining = asking.remaining
edit = asking.edit
start = asking.start

KEY = asking.KEY
ASK = ("--execute", "--wait", "0")


@dataclass
class Time:
    """What `--wait` sees: nothing is ever really waited for."""

    now: float = 0.0
    pauses: list[float] = field(default_factory=list)

    def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def waited(monkeypatch: pytest.MonkeyPatch) -> Time:
    fake = Time()
    monkeypatch.setattr(wiring, "_clock", lambda: fake.now)
    monkeypatch.setattr(wiring, "_sleep", fake.sleep)
    return fake


class Provider:
    """Takes each paid request with a number of its own and answers the queries with `said`."""

    def __init__(self, fake_said: Any) -> None:
        self.said = fake_said
        self.numbers = itertools.count(1)
        self.fake = Fake(self.answer)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": f"job-{next(self.numbers)}"})
        if callable(self.said):
            response: httpx.Response = self.said(request)
            return response
        return httpx.Response(200, content=json.dumps(self.said).encode())

    def sent(self, method: str = "POST") -> list[httpx.Request]:
        return [r for r in self.fake.requests if r.method == method]


RUNNING = {"state": "running"}
DONE = {"state": "done", "cost": 0.3}


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, machine: Machine, repo: Path) -> Provider:
    cap(machine)
    fake = Provider(RUNNING)
    monkeypatch.setattr(wiring, "_transport", fake.fake.transport)
    return fake


def resume(job_id: str, *extra: str, project: str = "uno") -> tuple[str, ...]:
    return ("integrations", "resume", job_id, "--project", project, *extra)


def jobs(project: str = "uno") -> tuple[str, ...]:
    return ("integrations", "jobs", "--project", project)


def ask(m: Machine, *extra: str, project: str = "uno") -> str:
    document = m.ok(*generate(*ASK, *extra, project=project))
    job_id: str = document["data"]["job"]["job_id"]
    return job_id


def codes(document: dict[str, Any]) -> list[str]:
    return [warning["code"] for warning in document["warnings"]]


def closes(m: Machine) -> list[dict[str, Any]]:
    return [line for line in ledger(m) if line["kind"] in ("settled", "released")]


def another_machine(m: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCC_STATE_DIR", str(m.state.parent / "state-mac"))
    monkeypatch.setenv("MCC_HOST_ID", "mac")


# Following without paying.


def test_resume_only_asks_and_closes_with_the_cost(machine: Machine, provider: Provider) -> None:
    job_id = ask(machine)
    provider.said = DONE

    document = machine.ok(*resume(job_id, "--execute"))

    assert len(provider.sent()) == 1
    [query] = provider.sent("GET")
    assert query.headers["x-api-key"] == KEY and not query.content
    assert query.url.path == "/v1/videos/job-1"
    job = document["data"]["job"]
    assert document["meta"]["executed"] is True and document["data"]["changed"] is True
    assert (job["status"], job["cost"]) == ("succeeded", 0.3)
    assert job["spend"] == {"state": "settled", "counted": 0.3, "assumed": False, "unit": "usd"}
    assert kinds(machine) == ["reserved", "used", "settled"] and remaining(machine) == 1.7
    assert job_of(job_files(machine)[0])["status"] == "succeeded"
    assert [e["type"] for e in events(machine)] == ["generation.submitted", "generation.succeeded"]
    assert events(machine)[1]["reason"] == f"sha256:{job['request_sha256']}"
    assert "Un faro" not in str(document) + str(events(machine))


def test_resuming_twice_closes_once(machine: Machine, provider: Provider) -> None:
    job_id = ask(machine)
    provider.said = DONE
    first = machine.ok(*resume(job_id, "--execute"))["data"]["job"]
    before = tree(machine.store)
    provider.said = {"state": "done", "cost": 1.5}

    again = machine.ok(*resume(job_id, "--execute"))

    assert again["data"]["changed"] is False and again["data"]["job"] == first
    assert len(provider.sent("GET")) == 1 and tree(machine.store) == before


def test_without_execute_nothing_is_asked_or_written(machine: Machine, provider: Provider) -> None:
    job_id = ask(machine)
    before = tree(machine.store)

    document = machine.ok(*resume(job_id))

    assert not provider.sent("GET") and tree(machine.store) == before
    assert document["meta"]["executed"] is False
    assert document["data"]["resume"] == " ".join(["mcc", *resume(job_id, "--execute")])


@pytest.mark.parametrize(
    ("cost", "counted", "assumed"),
    [
        (None, 0.5, True),
        (0, 0, False),
        (0.2, 0.2, False),
        ("mucho", 0.5, True),
        (True, 0.5, True),
        (-1, 0.5, True),
        (float("nan"), 0.5, True),
        (float("inf"), 0.5, True),
        (2_000_000_000, 0.5, True),
    ],
)
@pytest.mark.parametrize("state", ["done", "error"])
def test_what_it_counts_when_it_ends(
    machine: Machine,
    provider: Provider,
    state: str,
    cost: object,
    counted: float,
    assumed: bool,
) -> None:
    job_id = ask(machine)
    provider.said = {"state": state} | ({} if cost is None else {"cost": cost})

    status, document = machine.run(*resume(job_id, "--execute"))

    if state == "done":
        assert status == 0, document
    else:
        assert (status, document["error"]["code"]) == (8, "GENERATION_FAILED"), document
        assert document["error"]["retryable"] is False
    spent = document["data"]["job"]["spend"]
    assert (spent["state"], spent["counted"], spent["assumed"]) == ("settled", counted, assumed)
    assert remaining(machine) == pytest.approx(2 - counted)
    ended = "succeeded" if state == "done" else "failed"
    assert job_of(job_files(machine)[0])["status"] == ended
    assert events(machine)[-1]["type"] == f"generation.{ended}"


def test_a_cost_over_what_was_reserved_counts_whole(machine: Machine, provider: Provider) -> None:
    job_id = ask(machine)
    provider.said = {"state": "done", "cost": 0.9}

    document = machine.ok(*resume(job_id, "--execute"))

    assert "SPEND_OVERRUN" in codes(document)
    assert document["data"]["job"]["spend"]["counted"] == 0.9 and remaining(machine) == 1.1


def broken(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=request)


@pytest.mark.parametrize(
    "said",
    [
        broken,
        lambda r: httpx.Response(500),
        lambda r: httpx.Response(503),
        lambda r: httpx.Response(429),
        lambda r: httpx.Response(302, headers={"location": "https://otro.test/"}),
        lambda r: httpx.Response(200, content=b"<html>"),
        lambda r: httpx.Response(200, json={"state": "paused", "cost": 0}),
    ],
)
def test_a_query_that_fails_changes_nothing_and_can_be_repeated(
    machine: Machine, provider: Provider, said: Any
) -> None:
    job_id = ask(machine)
    before = tree(machine.store)
    provider.said = said

    document = machine.ok(*resume(job_id, "--execute", "--wait", "0"))

    assert tree(machine.store) == before and len(provider.sent()) == 1
    assert codes(document) == ["JOB_RUNNING"] and document["data"]["changed"] is False
    assert "no ha contestado" in document["warnings"][0]["message"]
    provider.said = DONE
    assert machine.ok(*resume(job_id, "--execute"))["data"]["job"]["spend"]["counted"] == 0.3


@pytest.mark.parametrize(
    ("status", "exit_code", "code", "retryable"),
    [
        (404, 9, "GENERATION_UNKNOWN", False),
        (410, 9, "GENERATION_UNKNOWN", False),
        (401, 8, "AUTH_REJECTED", False),
        (403, 8, "AUTH_REJECTED", False),
        (400, 8, "PROVIDER_UNAVAILABLE", True),
    ],
)
def test_a_provider_that_disowns_the_job_releases_nothing(
    machine: Machine,
    provider: Provider,
    status: int,
    exit_code: int,
    code: str,
    retryable: bool,
) -> None:
    job_id = ask(machine)
    before = tree(machine.store)
    provider.said = lambda request: httpx.Response(status)

    error = failed(machine, exit_code, code, *resume(job_id, "--execute"))["error"]

    assert error["retryable"] is retryable and tree(machine.store) == before
    assert remaining(machine) == 1.5


# Waiting.


def test_when_the_wait_runs_out_it_says_how_to_go_on(
    machine: Machine, provider: Provider, waited: Time
) -> None:
    document = machine.ok(*generate("--execute", "--wait", "100"))

    job = document["data"]["job"]
    order = f"mcc integrations resume {job['job_id']} --project uno --execute"
    assert job["status"] == "submitted" and document["data"]["resume"] == order
    assert codes(document) == ["JOB_RUNNING"] and order in document["warnings"][0]["message"]
    assert waited.pauses == [5, 10, 20, 30, 30] and waited.now <= 100
    assert len(provider.sent()) == 1 and len(provider.sent("GET")) == 6


def test_it_waits_ten_minutes_unless_told(
    machine: Machine, provider: Provider, waited: Time
) -> None:
    machine.ok(*generate("--execute"))

    assert 570 <= waited.now <= 600 and len(provider.sent()) == 1


def test_it_stops_waiting_as_soon_as_it_ends(
    machine: Machine, provider: Provider, waited: Time
) -> None:
    answers = iter([RUNNING, DONE])
    provider.said = lambda request: httpx.Response(200, json=next(answers))

    document = machine.ok(*generate("--execute"))

    assert document["data"]["job"]["status"] == "succeeded" and waited.pauses == [5]
    assert document["data"]["changed"] is True and remaining(machine) == 1.7


@pytest.mark.parametrize("seconds", ["-1", "1801"])
def test_a_wait_out_of_bounds_is_refused_before_anything(
    machine: Machine, provider: Provider, seconds: str
) -> None:
    failed(machine, 2, "USAGE_ERROR", *generate("--execute", "--wait", seconds))
    failed(machine, 2, "USAGE_ERROR", *resume("gen_" + "0" * 26, "--wait", seconds))

    assert not provider.fake.requests and not ledger(machine)


def test_a_failure_while_waiting_never_hides_what_was_paid(
    machine: Machine, provider: Provider
) -> None:
    provider.said = lambda request: httpx.Response(404)

    document = machine.ok(*generate("--execute"))

    assert document["data"]["job"]["remote_id"] == "job-1"
    assert codes(document) == ["JOB_RUNNING"] and remaining(machine) == 1.5


# What is never sent again, and what never went.


@pytest.mark.parametrize("answer", [500, 503])
@pytest.mark.parametrize("extra", [(), ("--execute",)])
def test_an_unknown_job_is_not_resent(
    machine: Machine, provider: Provider, answer: int, extra: tuple[str, ...]
) -> None:
    provider.fake.answer = lambda request: httpx.Response(answer)
    failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ASK))
    job_id = job_files(machine)[0].parent.name

    error = failed(machine, 9, "GENERATION_UNKNOWN", *resume(job_id, *extra))["error"]

    assert error["retryable"] is False and len(provider.fake.requests) == 1
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5


def test_a_run_that_died_while_sending_is_unknown(machine: Machine, provider: Provider) -> None:
    import os

    provider.fake.answer = lambda request: os._exit(17)
    process, _ = start(machine, *generate(*ASK))
    process.join(30)
    job_id = job_files(machine)[0].parent.name

    failed(machine, 9, "GENERATION_UNKNOWN", *resume(job_id, "--execute"))
    listed = machine.ok(*jobs())["data"]["jobs"]

    assert process.exitcode == 17 and listed[0]["status"] == "unknown"
    assert not provider.fake.requests and remaining(machine) == 1.5


def die_after_reserving(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> str:
    import os

    from mcc.integrations.application.gate import Gate

    real = Gate.reserve

    def die(self: Gate, *args: Any, **kwargs: Any) -> Any:
        real(self, *args, **kwargs)
        os._exit(17)

    with monkeypatch.context() as patch:
        patch.setattr(Gate, "reserve", die)
        process, _ = start(machine, *generate(*ASK))
        process.join(30)
    assert process.exitcode == 17
    return job_files(machine)[0].parent.name


def test_what_a_dead_run_held_and_never_sent_is_released(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = die_after_reserving(machine, monkeypatch)

    plan = machine.ok(*resume(job_id))
    assert kinds(machine) == ["reserved"] and remaining(machine) == 1.5
    document = machine.ok(*resume(job_id, "--execute"))
    again = machine.ok(*resume(job_id, "--execute"))

    assert plan["data"]["resume"] and document["data"]["changed"] is True
    assert document["data"]["job"]["spend"]["state"] == "released"
    assert kinds(machine) == ["reserved", "released"] and remaining(machine) == 2
    assert again["data"]["changed"] is False and not provider.fake.requests


def test_another_machine_releases_nothing(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = die_after_reserving(machine, monkeypatch)
    another_machine(machine, monkeypatch)

    document = machine.ok(*resume(job_id, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"] and kinds(machine) == ["reserved"]


def test_another_machine_follows_it_and_the_opening_one_closes(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = ask(machine)
    provider.said = DONE

    with monkeypatch.context() as elsewhere:
        another_machine(machine, elsewhere)
        there = machine.ok(*resume(job_id, "--execute"))

    assert codes(there) == ["SPEND_NOT_SETTLED"] and "«nube»" in there["warnings"][0]["message"]
    assert there["data"]["job"]["status"] == "succeeded"
    assert there["data"]["job"]["spend"]["state"] == "open" and not closes(machine)

    here = machine.ok(*resume(job_id, "--execute"))

    assert here["data"]["job"]["spend"]["counted"] == 0.3 and len(closes(machine)) == 1
    assert len(provider.sent()) == 1


def test_a_machine_without_the_ledger_says_where_the_spend_closes(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = ask(machine)
    provider.said = DONE
    shutil.rmtree(machine.folder("uno") / "spend")
    another_machine(machine, monkeypatch)

    document = machine.ok(*resume(job_id, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"]
    assert "«nube»" in document["warnings"][0]["message"]
    assert document["data"]["job"]["status"] == "succeeded" and not closes(machine)


def test_days_later_it_is_still_closed_with_the_real_cost(
    machine: Machine, provider: Provider, clock: budgets.Clock
) -> None:
    job_id = ask(machine)
    clock.forward(hours=72)
    provider.said = DONE

    spent = machine.ok(*resume(job_id, "--execute"))["data"]["job"]["spend"]

    assert (spent["state"], spent["counted"]) == ("settled", 0.3) and len(closes(machine)) == 1


def test_two_resumes_at_once_close_once(
    machine: Machine, provider: Provider, tmp_path: Path
) -> None:
    job_id = ask(machine)
    asked = tmp_path / "asked"

    def together(request: httpx.Request) -> httpx.Response:
        with asked.open("a") as file:
            file.write("x")
        deadline = time.monotonic() + 20
        while len(asked.read_text()) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        return httpx.Response(200, json=DONE)

    provider.said = together
    runs = [start(machine, *resume(job_id, "--execute")) for _ in range(2)]
    results = []
    for process, out in runs:
        results.append(out.get(timeout=60))
        process.join(30)

    documents = [json.loads(document) for _, document in results]
    assert [status for status, _ in results] == [0, 0], documents
    assert documents[0]["data"]["job"] == documents[1]["data"]["job"]
    assert sorted(d["data"]["changed"] for d in documents) == [False, True]
    assert len(closes(machine)) == 1 and remaining(machine) == 1.7


@pytest.mark.parametrize(("state", "exit_code"), [("paused", 0), ("archived", 5)])
def test_a_paused_project_is_followed_and_an_archived_one_is_not(
    machine: Machine, provider: Provider, state: str, exit_code: int
) -> None:
    job_id = ask(machine)
    machine.ok("project", "pause" if state == "paused" else "archive", "uno")
    provider.said = DONE

    status, document = machine.run(*resume(job_id, "--execute"))

    assert (status == 0) is (exit_code == 0), document
    assert len(provider.sent("GET")) == (state == "paused")
    assert len(closes(machine)) == (state == "paused") and len(provider.sent()) == 1


# An edited file closes and releases nothing that is not its own.


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "succeeded", "cost": 0},
        {"status": "failed", "cost": 0},
        {"status": "prepared"},
        {"reserved": 0.0001, "estimated": 0.0001, "cost": 0},
    ],
)
def test_an_edited_job_is_asked_about_and_closed_with_what_the_provider_says(
    machine: Machine, provider: Provider, changes: dict[str, Any]
) -> None:
    job_id = ask(machine)
    edit(job_files(machine)[0], **changes)

    assert not closes(machine)
    provider.said = {"state": "done"}
    machine.run(*resume(job_id, "--execute"))

    [close] = closes(machine)
    assert (close["kind"], close["amount"]) == ("settled", 0.5) and len(provider.sent()) == 1


def test_only_the_reservation_of_the_ledger_is_closed(machine: Machine, provider: Provider) -> None:
    first = ask(machine)
    ask(machine, "--param", "seconds=1")
    mine, other = (line for line in ledger(machine) if line["kind"] == "reserved")
    path = machine.folder("uno") / "library" / "generated" / first / "job.json"
    edit(path, reservation_id=other["entry_id"])
    provider.said = DONE

    machine.ok(*resume(first, "--execute"))

    assert [line["reservation_id"] for line in closes(machine)] == [mine["entry_id"]]


def test_the_number_of_another_job_closes_nothing(machine: Machine, provider: Provider) -> None:
    first = ask(machine)
    ask(machine, "--param", "seconds=1")
    path = machine.folder("uno") / "library" / "generated" / first / "job.json"
    edit(path, remote_id="job-2")
    provider.said = {"state": "done", "cost": 0.1}

    document = machine.ok(*resume(first, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"] and not closes(machine)


def test_a_job_of_another_project_closes_nothing(machine: Machine, provider: Provider) -> None:
    machine.create("dos")
    cap(machine, project="dos")
    job_id = ask(machine, project="dos")
    shutil.copytree(
        machine.folder("dos") / "library", machine.folder("uno") / "library", dirs_exist_ok=True
    )
    before = tree(machine.folder("dos"))
    provider.said = DONE

    document = machine.ok(*resume(job_id, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"] and not ledger(machine)
    assert tree(machine.folder("dos")) == before


@pytest.mark.parametrize(
    "changes",
    [{"prompt": "otro"}, {"remote_id": "sk_" + "4b7d9f1a3c5e8024" * 2}, {"job_id": "gen_x"}],
)
def test_a_job_that_cannot_be_trusted_is_not_followed(
    machine: Machine, provider: Provider, changes: dict[str, Any]
) -> None:
    job_id = ask(machine)
    path = job_files(machine)[0]
    path.write_text(json.dumps(job_of(path) | changes), encoding="utf-8")

    document = failed(machine, 3, "MANIFEST_INVALID", *resume(job_id, "--execute"))

    assert not provider.sent("GET") and not closes(machine) and "4b7d9f1a" not in str(document)


@pytest.mark.parametrize("job_id", ["gen_" + "0" * 26, "../../fuera", "sk_" + "4b7d9f1a" * 4])
def test_a_job_that_is_not_there(machine: Machine, provider: Provider, job_id: str) -> None:
    document = failed(machine, 4, "JOB_NOT_FOUND", *resume(job_id, "--execute"))

    assert "4b7d9f1a" not in str(document)


# The adapter only asks, and only of its own sites.


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"GET", f"{URL}', '"POST", f"{URL}'),
        ('headers, b"")', 'headers, b"{}")'),
        ('f"{URL}/', 'f"https://otro.test/'),
    ],
)
def test_a_query_that_could_pay_or_go_elsewhere_is_not_sent(
    machine: Machine, provider: Provider, repo: Path, old: str, new: str
) -> None:
    job_id = ask(machine)
    assert old in generation.ADAPTER
    generation.install(repo, generation.ADAPTER.replace(old, new))

    failed(machine, 7, "INTEGRATION_NOT_RUNNABLE", *resume(job_id, "--execute"))

    assert len(provider.fake.requests) == 1 and not closes(machine)


def test_an_adapter_that_cannot_follow_is_not_paid(
    machine: Machine, provider: Provider, repo: Path
) -> None:
    generation.install(repo, generation.ADAPTER.replace("def progress(", "def other("))

    failed(machine, 7, "INTEGRATION_NOT_RUNNABLE", *generate(*ASK))

    assert not provider.fake.requests and not ledger(machine) and not job_files(machine)


# The list.


def test_jobs_lists_those_of_one_project(
    machine: Machine, provider: Provider, clock: budgets.Clock
) -> None:
    machine.create("dos")
    cap(machine, project="dos")
    ask(machine, project="dos")
    first = ask(machine)
    provider.said = DONE
    machine.ok(*resume(first, "--execute"))
    clock.forward(hours=2)
    second = ask(machine, "--param", "seconds=1")
    before = tree(machine.store)

    document = machine.ok(*jobs())

    listed = document["data"]["jobs"]
    assert [job["job_id"] for job in listed] == [first, second]
    assert [job["status"] for job in listed] == ["succeeded", "submitted"]
    assert [job["spend"]["counted"] for job in listed] == [0.3, 0.1]
    assert [job["reserved"] for job in listed] == [0.5, 0.1]
    held = [line["entry_id"] for line in ledger(machine) if line["kind"] == "reserved"]
    assert [job["reservation_id"] for job in listed] == held
    assert [job["age_s"] for job in listed] == [7200, 0] and listed[0]["resume"] is None
    assert listed[1]["resume"] == " ".join(["mcc", *resume(second, "--execute")])
    assert tree(machine.store) == before and "Un faro" not in str(document)


def test_the_job_of_one_project_is_not_followed_from_another(
    machine: Machine, provider: Provider
) -> None:
    machine.create("dos")
    cap(machine, project="dos")
    theirs = ask(machine, project="dos")
    mine = ask(machine)
    before = tree(machine.folder("dos"))
    provider.said = DONE

    failed(machine, 4, "JOB_NOT_FOUND", *resume(theirs, "--execute"))
    assert not provider.sent("GET") and not closes(machine)
    machine.ok(*resume(mine, "--execute"))

    assert tree(machine.folder("dos")) == before and len(closes(machine)) == 1


def test_one_job_that_cannot_be_read_does_not_hide_the_rest(
    machine: Machine, provider: Provider
) -> None:
    first = ask(machine)
    second = ask(machine, "--param", "seconds=1")
    (machine.folder("uno") / "library" / "generated" / first / "job.json").write_text("{")

    document = machine.ok(*jobs())

    assert [job["job_id"] for job in document["data"]["jobs"]] == [second]
    assert codes(document) == ["JOB_UNREADABLE"] and first in document["warnings"][0]["message"]


def test_jobs_never_prints_what_looks_like_a_key(machine: Machine, provider: Provider) -> None:
    ask(machine)
    secret = "sk_" + "9f8e7d6c5b4a3921" * 2
    edit(job_files(machine)[0], host_id=secret, created_at=secret, reservation_id=secret)

    document = machine.ok(*jobs())

    assert secret not in str(document) and document["data"]["jobs"][0]["age_s"] is None


def test_the_text_says_spent_may_be_spent_and_reserved(
    machine: Machine, provider: Provider, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "No hay trabajos." in human(machine, capsys, 0, *jobs())
    first = ask(machine)
    provider.said = DONE
    assert "Gastados 0.3 usd" in human(machine, capsys, 0, *resume(first, "--execute"))
    ask(machine, "--param", "seconds=1")
    provider.fake.answer = lambda request: httpx.Response(500)
    failed(machine, 9, "GENERATION_UNKNOWN", *generate(*ASK, "--param", "seconds=2"))

    text = human(machine, capsys, 0, *jobs())

    assert "Gastados 0.3 usd" in text and "Reservados 0.1 usd, aún sin cerrar" in text
    assert "Puede que se hayan gastado 0.2 usd" in text


# What a damaged ledger, an edited number or an interruption must not change.


def make_it_look_unsent(machine: Machine) -> None:
    edit(job_files(machine)[0], status="prepared", remote_id=None)


def ledger_file(machine: Machine) -> Path:
    [path] = (machine.folder("uno") / "spend").glob("*.jsonl")
    return path


def reserved_today(machine: Machine) -> float:
    document = machine.ok("budget", "status", "--project", "uno")
    return float(document["data"]["items"][0]["day"]["reserved"])


def test_a_job_with_a_used_line_is_not_released(machine: Machine, provider: Provider) -> None:
    job_id = ask(machine)
    make_it_look_unsent(machine)

    error = failed(machine, 9, "GENERATION_UNKNOWN", *resume(job_id, "--execute"))["error"]

    assert error["retryable"] is False
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5


@pytest.mark.parametrize("extra", [(), ("--execute",)])
def test_a_damaged_ledger_releases_nothing(
    machine: Machine, provider: Provider, extra: tuple[str, ...]
) -> None:
    job_id = ask(machine)
    make_it_look_unsent(machine)
    path = ledger_file(machine)
    reserved, used = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text(reserved + used[: len(used) // 2], encoding="utf-8")
    before = path.read_bytes()

    error = failed(machine, 9, "GENERATION_UNKNOWN", *resume(job_id, *extra))["error"]

    assert error["retryable"] is False and path.read_bytes() == before
    assert reserved_today(machine) == 0.5


def test_resume_waits_for_whoever_holds_the_request(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = die_after_reserving(machine, monkeypatch)
    fingerprint = job_of(job_files(machine)[0])["request_sha256"]
    monkeypatch.setattr(following, "_TURN_WAIT_S", 0.1)

    with store_lock("uno", f"generation/uno/{fingerprint}", timeout=0):
        failed(machine, 5, "WRITE_LOCKED", *resume(job_id, "--execute"))

    assert kinds(machine) == ["reserved"] and remaining(machine) == 1.5


@pytest.mark.parametrize("position", [0, 1])
def test_each_of_two_equal_jobs_closes_its_own_reservation(
    machine: Machine, provider: Provider, position: int
) -> None:
    asked = [ask(machine), ask(machine, "--again")]
    held = [line["entry_id"] for line in ledger(machine) if line["kind"] == "reserved"]
    provider.said = DONE

    document = machine.ok(*resume(asked[position], "--execute"))

    assert document["data"]["job"]["reservation_id"] == held[position]
    assert [line["reservation_id"] for line in closes(machine)] == [held[position]]


def assert_left_open(machine: Machine, job_id: str) -> None:
    document = machine.ok(*resume(job_id, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"] and not closes(machine)
    assert document["data"]["job"]["spend"]["state"] == "open"
    assert document["data"]["job"]["spend"]["counted"] == 0.5


def test_the_number_given_at_acceptance_is_recorded(machine: Machine, provider: Provider) -> None:
    ask(machine)

    [event] = events(machine)
    assert event["source"] == f"remote_sha256:{hashlib.sha256(b'job-1').hexdigest()}"


def test_the_number_of_a_job_of_another_project_does_not_set_the_cost(
    machine: Machine, provider: Provider
) -> None:
    machine.create("dos")
    cap(machine, project="dos")
    ask(machine, project="dos")
    job_id = ask(machine)
    edit(job_files(machine)[0], remote_id="job-1")
    provider.said = {"state": "done", "cost": 0}

    assert_left_open(machine, job_id)
    assert remaining(machine) == 1.5


def test_a_number_nobody_of_the_project_holds_does_not_set_the_cost(
    machine: Machine, provider: Provider
) -> None:
    job_id = ask(machine)
    edit(job_files(machine)[0], remote_id="job-99")
    provider.said = {"state": "done", "cost": 0}

    assert_left_open(machine, job_id)


def test_a_job_accepted_with_no_record_of_its_number_stays_counted(
    machine: Machine, provider: Provider
) -> None:
    job_id = ask(machine)
    shutil.rmtree(machine.folder("uno") / "events")
    provider.said = DONE

    assert_left_open(machine, job_id)


def test_a_sibling_that_cannot_be_read_keeps_the_reservation_open(
    machine: Machine, provider: Provider
) -> None:
    first = ask(machine)
    second = ask(machine, "--param", "seconds=1")
    (machine.folder("uno") / "library" / "generated" / second / "job.json").write_text("{")
    provider.said = DONE

    document = machine.ok(*resume(first, "--execute"))

    assert codes(document) == ["SPEND_NOT_SETTLED"] and not closes(machine)
    assert document["data"]["job"]["spend"]["counted"] == 0.5


def interrupted(seconds: float) -> None:
    raise KeyboardInterrupt


@pytest.mark.parametrize("order", ["generate", "resume"])
def test_an_interrupted_wait_says_how_to_go_on(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch, order: str
) -> None:
    asked = ask(machine) if order == "resume" else None
    monkeypatch.setattr(wiring, "_sleep", interrupted)

    document = machine.ok(
        *(resume(asked, "--execute") if asked else generate("--execute", "--wait", "100"))
    )

    job = document["data"]["job"]
    command = f"mcc integrations resume {job['job_id']} --project uno --execute"
    assert job["status"] == "submitted" and document["data"]["resume"] == command
    assert codes(document) == ["JOB_RUNNING"]
    message = document["warnings"][0]["message"]
    assert "interrumpido" in message and command in message
    assert len(provider.sent()) == 1 and remaining(machine) == 1.5


def test_a_job_file_that_fails_after_the_close_does_not_hide_the_ledger(
    machine: Machine, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(job: Any) -> bytes:
        if job.status == "succeeded":
            raise CommandError(WRITE_LOCKED, "Ocupado.", "Repite.")
        return job_bytes(job)

    monkeypatch.setattr(wiring, "job_bytes", failing)
    provider.said = DONE

    document = machine.ok(*generate("--execute"))

    spent = document["data"]["job"]["spend"]
    assert (spent["state"], spent["counted"]) == ("settled", 0.3)
    assert codes(document) == ["JOB_RUNNING"]
    assert "No se ha podido actualizar el trabajo" in document["warnings"][0]["message"]


def test_jobs_says_that_the_ledger_cannot_be_read(machine: Machine, provider: Provider) -> None:
    ask(machine)
    with ledger_file(machine).open("a", encoding="utf-8") as file:
        file.write("{\n")

    document = machine.ok(*jobs())

    assert codes(document) == ["LEDGER_UNREADABLE"]


@pytest.mark.parametrize("seconds", ["-1", "1801"])
def test_a_wait_out_of_bounds_is_refused_in_the_plan_too(
    machine: Machine, provider: Provider, seconds: str
) -> None:
    failed(machine, 2, "USAGE_ERROR", *generate("--wait", seconds))
