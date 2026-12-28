"""Bug 9: a paid job keeps the number of its provider even when it looks like a key.

The service is invented and its provider is a fake in memory: nothing real is ever reached.
Every value with the shape of a credential is built in two pieces.
"""

import hashlib
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from mcc.cli.wiring import create_app, execute
from mcc.integrations import wiring
from mcc.integrations.api import reserve_budget
from mcc.integrations.application.jobs import Jobs
from mcc.integrations.domain import spend
from mcc.shared.api import CommandError
from mcc.storage.api import holds_secret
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
    "AI" + "zaSyD9tSrke72PouQMnMXa7eZSW0jkFMBWY",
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


def mark_of(number: str) -> str:
    return f"remote_sha256:{hashlib.sha256(number.encode()).hexdigest()}"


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
    assert event["source"] == mark_of(number)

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


def test_no_address_with_the_number_reaches_the_log(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    capsys.readouterr()

    # Not through `machine.ok`, which takes what was written for itself.
    status = execute(create_app(), [*generate("--execute")])
    said = capsys.readouterr()

    assert status == 0 and len(provider.fake.requests) == 2
    assert job_of(job_files(machine)[0])["status"] == "succeeded"
    assert "HTTP Request" not in said.err
    assert_unsaid(NUMBERS[0], said.out, said.err)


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
    # Written by hand in `job.json`, the number can still be confirmed.
    [event] = events(machine)
    assert (event["type"], event["source"]) == ("generation.submitted", mark_of(NUMBERS[0]))


@pytest.mark.parametrize("answer", ["{key}", "op-{key}", "op-{piece}-1", "{upper}"])
def test_the_credential_given_back_is_never_kept(
    machine: Machine, repo: Path, serve: asking.Serve, answer: str
) -> None:
    cap(machine)
    given = answer.format(key=asking.KEY, piece=asking.KEY[5:17], upper=asking.KEY.upper())
    serve(replying(200, {"id": given}))

    document = failed(machine, 9, "GENERATION_UNKNOWN", *generate(*asking.ORDER))

    assert asking.KEY not in str(document)
    assert given not in str(document)
    assert asking.KEY not in job_files(machine)[0].read_text(encoding="utf-8")
    assert job_of(job_files(machine)[0])["remote_id"] is None


def lose_the_event(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Jobs, "_event", lambda *args, **kwargs: None)


def cut_before_the_event(monkeypatch: pytest.MonkeyPatch) -> None:
    def cut(*args: object, **kwargs: object) -> None:
        raise RuntimeError("cut")

    monkeypatch.setattr(Jobs, "_event", cut)


def assert_not_offered(document: dict[str, Any]) -> None:
    assert "resume" not in document["data"]
    assert "mcc integrations resume" not in str(document)


def test_the_number_just_given_is_followed_though_its_event_was_lost(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    lose_the_event(monkeypatch)

    document = machine.ok(*generate("--execute"))

    assert len(provider.fake.requests) == 2 and events(machine) == []
    assert document["data"]["job"]["status"] == "succeeded"
    assert codes(document) == ["REMOTE_ID_HIDDEN"]
    assert kinds(machine) == ["reserved", "used", "settled"] and remaining(machine) == 1.7


@pytest.mark.parametrize("wait", [("--wait", "0"), ("--wait", "5")])
def test_resume_is_not_offered_when_it_would_refuse(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    waited: following.Time,
    wait: tuple[str, str],
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    provider.said = {"state": "running"}
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    lose_the_event(monkeypatch)

    sent = machine.ok(*generate("--execute", *wait))
    asked = len(provider.fake.requests)
    job_id = sent["data"]["job"]["job_id"]

    assert_not_offered(sent)
    if wait == ("--wait", "5"):
        assert "JOB_RUNNING" in codes(sent) and "No se puede retomar" in str(sent["warnings"])
    assert_refused(machine, capsys, job_id)
    assert len(provider.fake.requests) == asked


def assert_refused(machine: Machine, capsys: pytest.CaptureFixture[str], job_id: str) -> None:
    """Nothing offers `resume`, which refuses and asks nobody."""
    listed = machine.ok(*following.jobs())
    assert [j["resume"] for j in listed["data"]["jobs"]] == [None]
    text = human(machine, capsys, 0, *following.jobs())
    assert "No se puede retomar" in text and "mcc integrations resume" not in text
    assert_not_offered(machine.ok(*following.resume(job_id)))
    assert_not_offered(machine.ok(*generate(*asking.ORDER)))
    document = failed(machine, 3, "MANIFEST_INVALID", *following.resume(job_id, "--execute"))
    assert_unsaid(NUMBERS[0], listed, text, document)


def test_a_cut_between_the_job_and_its_event(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    with monkeypatch.context() as cut:
        cut_before_the_event(cut)
        status, _ = machine.run(*generate(*asking.ORDER))
    assert status != 0
    job = job_of(job_files(machine)[0])
    assert (job["status"], job["remote_id"]) == ("submitted", NUMBERS[0])
    assert events(machine) == []

    assert_refused(machine, capsys, job["job_id"])

    assert len(provider.fake.requests) == 1 and kinds(machine) == ["reserved", "used"]


def test_an_ordinary_number_is_resumed_without_its_event(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    provider = Provider("job-1")
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    lose_the_event(monkeypatch)
    sent = machine.ok(*generate(*asking.ORDER))

    assert "integrations resume" in sent["data"]["resume"]
    ended = machine.ok(*following.resume(sent["data"]["job"]["job_id"], "--execute"))

    assert ended["data"]["job"]["status"] == "succeeded" and len(provider.fake.requests) == 2


def test_a_ledger_that_cannot_be_read_does_not_say_the_number(
    machine: Machine,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cap(machine)
    provider = Provider(NUMBERS[0])
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)

    def unreadable(*args: object) -> None:
        raise OSError("unreadable")

    monkeypatch.setattr(Jobs, "_hold", unreadable)

    text = human(machine, capsys, 0, *generate(*asking.ORDER))

    assert "número [oculto]" in text
    assert_unsaid(NUMBERS[0], text)


def assert_sync_takes_the_history(machine: Machine) -> None:
    """With the same reading as `sync`, which keeps a whole file for one key in it."""
    folder = machine.folder("uno")
    files = [*folder.glob("spend/*.jsonl"), *folder.glob("events/*.jsonl")]
    assert files
    for file in files:
        assert not holds_secret(file.read_bytes(), file.relative_to(folder).as_posix())


def test_an_order_whose_id_begins_like_a_meta_key_leaves_a_ledger_that_travels(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap(machine)
    provider = Provider("job-1")
    monkeypatch.setattr(wiring, "_transport", provider.fake.transport)
    chosen = uuid.UUID("eaa" + "0" * 9 + "4000" + "8" + "0" * 15)
    monkeypatch.setattr(uuid, "uuid4", lambda: chosen)

    machine.ok(*generate(*asking.ORDER))

    assert kinds(machine) == ["reserved", "used"]
    assert any(event["request_id"] == chosen.hex for event in events(machine))
    assert_sync_takes_the_history(machine)


def test_an_identifier_that_begins_like_a_meta_key_is_reserved(machine: Machine) -> None:
    cap(machine)
    # An identifier of an order, as `mcc` makes them, that by chance begins as a key.
    request_id = "ea" + "a" + "0f3b9c1d7e5a2b4c6d8e0f1a2b3c4"
    assert len(request_id) == 32

    grant = reserve_budget("uno", "inventado", "usd", 0.5, "gen:" + "0" * 64, request_id)

    assert grant.amount == 0.5 and ledger(machine)[0]["request_id"] == request_id
    assert_sync_takes_the_history(machine)


def test_the_ledger_takes_no_identifier_the_detector_takes_for_a_key(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Were the detector to take one of its own for a key again, `sync` would hold the whole
    month back and another machine would not see what was spent (INV-5)."""
    cap(machine)
    monkeypatch.setattr(spend, "looks_secret", lambda value: value.startswith("eaa"))
    request_id = "ea" + "a" + "0f3b9c1d7e5a2b4c6d8e0f1a2b3c4"

    with pytest.raises(CommandError):
        reserve_budget("uno", "inventado", "usd", 0.5, "gen:" + "0" * 64, request_id)

    assert ledger(machine) == []
