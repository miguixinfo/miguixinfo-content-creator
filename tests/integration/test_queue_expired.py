"""What is too late goes back to draft and asks for another time (story 5.5, E05-REQ-09)."""

import json
from datetime import datetime, timedelta
from typing import Any

import pytest

from mcc.publishing import wiring
from mcc.publishing.application.queue import Queue
from mcc.shared.api import CommandError
from mcc.workspace.api import ProjectChange, note_change
from tests.integration import test_project_state as state
from tests.integration import test_publish_reconcile as reconciles
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_queue_plan as plans
from tests.integration import test_queue_send as sends
from tests.integration import test_send_permission as sending
from tests.support.instagram import FakeInstagram, error, lost

Machine = state.Machine
machine = state.machine
tree = state.tree
video, clock, network = sends.video, sends.clock, sends.network
add, settings, ask, change = plans.add, plans.settings, plans.ask, plans.change
TICK = sends.TICK
MINUTE = 1 / 60


def stored(m: Machine, slug: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(schedules.path_in(m, "uno", slug).read_text())
    return found


@pytest.mark.parametrize(
    ("limit", "hours", "expired"),
    [
        (None, 20, False),
        (None, 20 + MINUTE, True),
        (6, 6, False),
        (6, 6 + MINUTE, True),
        (30, 29, False),
        (0, 0, False),
        (0, MINUTE, True),
    ],
)
def test_it_goes_out_until_the_limit_of_the_account(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    limit: int | None,
    hours: float,
    expired: bool,
) -> None:
    add(machine, video, "una", -hours)
    settings(machine, stale_after_h=limit)
    plan = ask(machine, "tick")["plan"]
    assert (len(plan["expired"]), plan["publication"] is None) == (expired, expired)

    document = machine.ok(*TICK)

    found = stored(machine, "una")
    assert found["status"] == ("draft" if expired else "published")
    assert len(document["data"]["retired"]) == expired
    assert (document["data"]["changed"], document["meta"]["executed"]) == (True, True)
    assert network.calls["publish"] == (0 if expired else 1)
    if expired:
        assert (found["scheduled_at"], network.requests) == (None, [])


@pytest.mark.parametrize(
    ("scheduled", "now", "expired"),
    [
        # The clocks go forward at 2:00 and back at 3:00 in Madrid.
        ("2027-03-27T20:00:00+01:00", "2027-03-28T17:00:00+02:00", False),
        ("2027-03-27T20:00:00+01:00", "2027-03-28T17:01:00+02:00", True),
        ("2027-10-30T20:00:00+02:00", "2027-10-31T15:00:00+01:00", False),
        ("2027-10-30T20:00:00+02:00", "2027-10-31T15:01:00+01:00", True),
    ],
)
def test_the_delay_counts_real_hours_when_the_clocks_change(
    machine: Machine,
    video: bytes,
    clock: sends.Clock,
    scheduled: str,
    now: str,
    expired: bool,
) -> None:
    add(machine, video, "una", -1)
    change(machine, "una", scheduled_at=scheduled)
    moment = datetime.fromisoformat(now)
    # Spring loses an hour and autumn wins it: 20 hours are 17:00 and 15:00.
    clock.now = moment
    assert bool(ask(machine, "tick")["plan"]["expired"]) is expired
    clock.now = moment - timedelta(minutes=2)
    assert ask(machine, "tick")["plan"]["expired"] == []


def test_the_next_one_goes_out_in_the_same_run_and_the_expired_one_is_told(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    old = add(machine, video, "vieja", -21)
    due = add(machine, video + b"\0", "vencida", -1)

    document = machine.ok(*TICK)

    data = document["data"]
    assert [r["video_id"] for r in data["retired"]] == [old]
    assert data["publication"]["video_id"] == due
    assert data["publication"]["status"] == "published"
    warning = next(w for w in document["warnings"] if w["code"] == "PUBLICATION_EXPIRED")
    assert data["retired"][0]["publication_id"] in warning["message"]
    event = next(e for e in machine.events() if e["type"] == "publication.expired")
    assert (event["from"], event["to"]) == ("scheduled", "draft")
    assert data["retired"][0]["scheduled_at"] in event["reason"]
    assert machine.ok(*TICK)["data"]["retired"] == []


def test_a_retired_one_can_be_scheduled_again(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = add(machine, video, "una", -21)
    machine.ok(*TICK)
    machine.ok(*schedules.order("schedule", video_id, "--at", plans.at(5)))
    assert stored(machine, "una")["status"] == "scheduled"


def test_a_paused_project_does_not_keep_it_in_the_queue(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -21)
    machine.ok("project", "pause", "uno")
    machine.ok(*TICK)
    assert stored(machine, "una")["status"] == "draft"


def test_one_that_cannot_be_written_does_not_stop_the_rest(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "vieja", -21, "dos")
    add(machine, video + b"\0", "vencida", -1)
    machine.ok("project", "archive", "dos")

    document = machine.ok(*TICK)

    assert [w["code"] for w in document["warnings"]] == ["PUBLICATION_NOT_RETIRED"]
    assert document["data"]["retired"] == []
    assert document["data"]["publication"]["status"] == "published"


def test_only_the_machine_that_sends_takes_it_back(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -21)
    settings(machine, runner="cloud")
    before = tree(machine.store)
    reconciles.refused(machine, 5, "NOT_THE_RUNNER", *TICK)
    settings(machine, runner="local", enabled=False)
    reconciles.refused(machine, 6, "AUTHORIZATION_REQUIRED", *TICK)
    settings(machine, runner="cloud", enabled=True)
    assert tree(machine.store) == before


def test_the_warnings_are_not_lost_when_the_next_one_fails(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "vieja", -21)
    add(machine, video + b"\0", "vencida", -1)
    machine.ok("project", "pause", "uno")

    exit_code, document = machine.run(*TICK)

    assert exit_code == 5
    assert document["error"]["details"]["warnings"] == ["PUBLICATION_EXPIRED"]
    assert (document["data"]["changed"], len(document["data"]["retired"])) == (True, 1)


def test_the_file_rules_when_the_history_cannot_be_written(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    def note(project_id: str, change: ProjectChange) -> Any:
        if change.type == "publication.expired":
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no se puede escribir", "x")
        return note_change(project_id, change)

    add(machine, video, "una", -21)
    monkeypatch.setattr("mcc.publishing.wiring.note_change", note)
    codes = [w["code"] for w in machine.ok(*TICK)["warnings"]]
    assert codes == ["PUBLICATION_EXPIRED", "EVENT_NOT_RECORDED"]
    assert stored(machine, "una")["status"] == "draft"


def later(m: Machine, network: FakeInstagram, how: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if how == "container":
        network.faults["container"] = lambda n: error(400, 100)
    elif how == "no answer":
        network.faults["publish"] = lambda n: lost()
    elif how == "changed":
        real = wiring._content

        def content(*args: str) -> bytes:
            change(m, "vencida", caption="Otra")
            return real(*args)

        monkeypatch.setattr(wiring, "_content", content)
    else:

        def turn(self: Queue, account_id: str) -> None:
            raise CommandError("MANIFEST_INVALID", "ilegible", "x")

        monkeypatch.setattr(Queue, "turn", turn)


@pytest.mark.parametrize(
    ("how", "exit_code"), [("container", 8), ("no answer", 9), ("changed", 5), ("turn", 3)]
)
def test_what_was_taken_back_is_told_whatever_happens_to_the_next_one(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
    exit_code: int,
) -> None:
    add(machine, video, "vieja", -21)
    add(machine, video + b"\0", "vencida", -1)
    later(machine, network, how, monkeypatch)

    code, document = machine.run(*TICK)

    assert (code, stored(machine, "vieja")["status"]) == (exit_code, "draft")
    assert document["error"]["details"]["warnings"] == ["PUBLICATION_EXPIRED"]
    assert (document["data"]["changed"], len(document["data"]["retired"])) == (True, 1)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"publishing": {"runner": "cloud"}}, "not_the_runner"),
        ({"publishing": {"enabled": False}}, "account_disabled"),
        ({"credential_status": "invalid"}, "credential_invalid"),
    ],
)
def test_the_plan_says_why_it_would_not_be_taken_back(
    machine: Machine, video: bytes, changes: dict[str, Any], code: str
) -> None:
    add(machine, video, "una", -21)
    publishing = changes.pop("publishing", {})
    sending.account_file(machine, lambda a: a.update(changes))
    settings(machine, **publishing)
    assert plans.codes(ask(machine, "tick")["plan"]) == [code]


def test_a_missing_tool_does_not_keep_it_in_the_queue(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    def examined(*args: object) -> None:
        raise CommandError("TOOL_MISSING", "falta ffprobe", "x")

    add(machine, video, "vieja", -21)
    add(machine, video + b"\0", "vencida", -1)
    monkeypatch.setattr(Queue, "_examined", examined)
    assert machine.run(*TICK)[0] == 7
    assert stored(machine, "vieja")["status"] == "draft"


def test_a_file_of_another_account_is_not_written(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -21)
    change(machine, "una", account_id="ajena")
    document = machine.ok(*TICK)
    assert [w["code"] for w in document["warnings"]] == ["PUBLICATION_NOT_RETIRED"]
    assert stored(machine, "una")["status"] == "scheduled"


def test_a_limit_too_long_to_count_never_expires(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", -21)
    settings(machine, stale_after_h=10**12)
    assert ask(machine, "tick")["plan"]["expired"] == []


def test_the_limit_of_the_day_does_not_keep_it_in_the_queue(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -21)
    settings(machine, max_per_day=0)
    assert ask(machine, "tick")["plan"]["impediments"] == []
    machine.ok(*TICK)
    assert stored(machine, "una")["status"] == "draft"


def test_what_may_be_repeated_still_says_so(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    def turn(self: Queue, account_id: str) -> None:
        raise CommandError("WRITE_LOCKED", "ocupado", "x", retryable=True)

    add(machine, video, "vieja", -21)
    monkeypatch.setattr(Queue, "turn", turn)
    assert machine.run(*TICK)[1]["error"]["retryable"] is True
