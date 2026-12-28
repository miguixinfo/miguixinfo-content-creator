"""Bug 9: a paid job keeps the number of its provider even when it looks like a key.

The service is invented and its provider is a fake in memory: nothing real is ever reached.
Every value with the shape of a credential is built in two pieces.
"""

import hashlib
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

from mcc.integrations import wiring
from mcc.integrations.api import reserve_budget
from mcc.workspace.adapters.outbound.manifests import Disk
from tests.integration import test_budget as budgets
from tests.integration import test_generate_execute as asking
from tests.integration import test_generate_follow as following
from tests.integration import test_generate_plan as plans
from tests.support.elevenlabs import Fake

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
repo = plans.repo
key = asking.key
waited = following.waited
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
serve = asking.serve
replying = asking.replying
codes = following.codes

# The shapes a detector of keys takes for one, and that a provider may give a job.
NUMBERS = [
    "EA" + "A0F3B9C1D7E5A2B4C6D8",
    "IG" + "Qk7mZ2xW9pLd4TsVb8NcRf1HgJy6UaEo3Ci5MhKq0",
    "AbCdEf-r" + "k_9fQ2mX7pL4tB8nW1zK5v",
    "ea" + "a0f3b9c1d7e5a2b4c6d8",
]


class Provider:
    """Accepts with `number` and says the job ended when asked."""

    def __init__(self, number: str) -> None:
        self.number = number
        self.said: dict[str, object] = {"state": "done", "cost": 0.3}
        self.fake = Fake(self.answer)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": self.number})
        return httpx.Response(200, json=self.said)


def assert_unsaid(number: str, *said: object) -> None:
    for text in said:
        assert number not in str(text) and quote(number, safe="") not in str(text)


@pytest.mark.parametrize("number", NUMBERS)
def test_it_is_kept_followed_and_never_shown(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    number: str,
) -> None:
    cap(machine)
    provider = Provider(number)
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)

    sent = machine.ok(*generate(*asking.ORDER))

    [path] = job_files(machine)
    job = job_of(path)
    assert (job["status"], job["remote_id"]) == ("submitted", number)
    assert sent["data"]["job"]["remote_id"] == "[oculto]"
    assert codes(sent) == ["REMOTE_ID_HIDDEN"]
    assert len(provider.fake.requests) == 1
    assert kinds(machine) == ["reserved", "used"] and remaining(machine) == 1.5
    [event] = events(machine)
    assert event["type"] == "generation.submitted"
    assert event["source"] == f"remote_sha256:{hashlib.sha256(number.encode()).hexdigest()}"

    listed = machine.ok(*following.jobs())
    assert [j["job_id"] for j in listed["data"]["jobs"]] == [job["job_id"]]
    assert codes(listed) == ["REMOTE_ID_HIDDEN"]
    again = machine.ok(*generate(*asking.ORDER))
    assert again["data"]["job"]["job_id"] == job["job_id"]
    text = human(machine, capsys, 0, *following.jobs())

    capsys.readouterr()
    ended = machine.ok(*following.resume(job["job_id"], "--execute"))
    logged = capsys.readouterr()

    query = provider.fake.requests[1]
    assert query.method == "GET" and query.url.path == f"/v1/videos/{number}"
    assert len(provider.fake.requests) == 2
    assert ended["data"]["job"]["status"] == "succeeded"
    assert codes(ended) == ["REMOTE_ID_HIDDEN"]
    assert kinds(machine) == ["reserved", "used", "settled"] and remaining(machine) == 1.7
    assert job_of(path)["remote_id"] == number
    assert_unsaid(number, sent, listed, again, text, ended, logged, events(machine))


def test_asking_and_waiting_in_one_order(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)

    capsys.readouterr()
    text = human(machine, capsys, 0, *generate("--execute"))

    assert len(provider.fake.requests) == 2 and "terminado" in text
    assert job_of(job_files(machine)[0])["status"] == "succeeded"
    assert_unsaid(NUMBERS[0], text, capsys.readouterr())


def test_a_failed_job_hides_it_too(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[1])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    job_id = machine.ok(*generate(*asking.ORDER))["data"]["job"]["job_id"]
    provider.said = {"state": "error"}

    document = failed(machine, 8, "GENERATION_FAILED", *following.resume(job_id, "--execute"))

    assert "REMOTE_ID_HIDDEN" in document["error"]["details"]["warnings"]
    assert_unsaid(NUMBERS[1], document)


def test_a_number_the_history_does_not_confirm_is_not_sent(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    provider = Provider("job-1")
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    job_id = machine.ok(*generate(*asking.ORDER))["data"]["job"]["job_id"]
    asking.edit(job_files(machine)[0], remote_id=NUMBERS[0])

    document = failed(machine, 3, "MANIFEST_INVALID", *following.resume(job_id, "--execute"))

    assert len(provider.fake.requests) == 1 and kinds(machine) == ["reserved", "used"]
    assert_unsaid(NUMBERS[0], document)


def test_when_the_job_cannot_be_written_the_message_keeps_the_number(
    machine: Machine, repo: Path, serve: asking.Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E09-REQ-08.10: it is the only copy left of what was paid."""
    cap(machine)
    real = Disk.replace

    def break_the_disk(request: httpx.Request) -> httpx.Response:
        def refuse(self: Disk, source: Path, target: Path) -> None:
            if target.name == "job.json":
                raise OSError("disk full")
            real(self, source, target)

        monkeypatch.setattr(Disk, "replace", refuse)
        return httpx.Response(200, json={"id": NUMBERS[0]})

    serve(break_the_disk)

    error = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*asking.ORDER))["error"]

    assert error["details"]["remote_id"] == NUMBERS[0] and NUMBERS[0] in error["hint"]


@pytest.mark.parametrize("answer", ["{key}", "op-{key}"])
def test_the_credential_given_back_is_never_kept(
    machine: Machine, repo: Path, serve: asking.Serve, answer: str
) -> None:
    cap(machine)
    serve(replying(200, {"id": answer.format(key=asking.KEY)}))

    document = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*asking.ORDER))

    assert asking.KEY not in str(document)
    assert asking.KEY not in job_files(machine)[0].read_text(encoding="utf-8")
    assert job_of(job_files(machine)[0])["remote_id"] is None


def test_the_request_id_of_the_program_is_judged_by_its_form(machine: Machine) -> None:
    cap(machine)
    # An identifier of an order, as `mcc` makes them, that by chance begins as a key.
    request_id = "ea" + "a" + "0f3b9c1d7e5a2b4c6d8e0f1a2b3c4"
    assert len(request_id) == 32

    grant = reserve_budget("uno", "inventado", "usd", 0.5, "gen:" + "0" * 64, request_id)

    assert grant.amount == 0.5 and ledger(machine)[0]["request_id"] == request_id
