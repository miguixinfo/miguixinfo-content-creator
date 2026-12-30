"""The reserve, its order and the limits of an account (story 5.5, E05-REQ-10)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from mcc.publishing import wiring
from mcc.publishing.application.queue import Queue, Reserve
from mcc.shared.api import CommandError
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_draft as drafts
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
add, settings, ask, refused = plans.add, plans.settings, plans.ask, reconciles.refused
TICK = sends.TICK


def reserve(m: Machine, content: bytes, slug: str, project_id: str = "uno") -> str:
    """An approved video with a draft for the account, marked as a reserve."""
    video_id = add(m, content, slug, 0, project_id)
    plans.change(m, slug, project_id, status="draft", scheduled_at=None)
    m.ok("video", "set-reserve", video_id, "--project", project_id)
    settings(m, reserve_after="12:00")
    return video_id


def stored(m: Machine, slug: str, project_id: str = "uno") -> dict[str, Any]:
    found: dict[str, Any] = json.loads(schedules.path_in(m, project_id, slug).read_text())
    return found


def is_reserve(m: Machine, video_id: str, project_id: str = "uno") -> bool:
    data = m.ok("video", "show", video_id, "--project", project_id)["data"]
    return bool(data["video"]["reserve"])


def warned(document: dict[str, Any]) -> list[str]:
    return [w["code"] for w in document["warnings"]]


@pytest.mark.parametrize(("minutes", "goes"), [(-1, False), (0, True), (1, True)])
def test_it_goes_out_once_its_time_comes_and_stops_being_a_reserve(
    machine: Machine,
    video: bytes,
    clock: sends.Clock,
    network: FakeInstagram,
    minutes: int,
    goes: bool,
) -> None:
    video_id = reserve(machine, video, "una")
    clock.now += timedelta(minutes=minutes)
    plan = ask(machine, "tick")["plan"]
    wanted = {"project_id": "uno", "video_id": video_id, "not_ready": []} if goes else None
    assert plan["reserve"] == wanted

    document = machine.ok(*TICK)

    assert document["data"]["changed"] is goes
    assert network.calls["publish"] == int(goes)
    assert is_reserve(machine, video_id) is not goes
    if goes:
        assert document["data"]["publication"]["video_id"] == video_id
        assert stored(machine, "una")["status"] == "published"
        assert warned(document) == ["RESERVE_USED"]
        # The next day is empty again, and there is nothing to fill it with.
        clock.now += timedelta(days=1)
        assert warned(machine.ok(*TICK)) == ["RESERVE_MISSING"]
        assert network.calls["publish"] == 1


@pytest.mark.parametrize("hours", [-2, 5])
def test_a_day_with_a_publication_needs_no_reserve(
    machine: Machine, video: bytes, network: FakeInstagram, hours: int
) -> None:
    reserve(machine, video, "una")
    other = add(machine, video + b"\0", "otra", hours)

    machine.ok(*TICK)
    machine.ok(*TICK)

    assert network.calls["publish"] == (1 if hours < 0 else 0)
    assert stored(machine, "una")["status"] == "draft"
    assert stored(machine, "otra")["video_id"] == other


def test_one_scheduled_for_tomorrow_leaves_today_empty(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    add(machine, video + b"\0", "otra", 13)
    machine.ok(*TICK)
    assert stored(machine, "una")["status"] == "published"


def test_a_send_in_doubt_is_not_a_gap(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    add(machine, video + b"\0", "otra", -1)
    settings(machine, max_per_day=5)
    network.faults["publish"] = lambda n: lost()
    refused(machine, 9, "PUBLICATION_UNKNOWN", *TICK)
    network.requests.clear()

    machine.ok(*TICK)

    assert (network.requests, stored(machine, "una")["status"]) == ([], "draft")


def test_one_taken_back_for_being_late_leaves_the_day_to_the_reserve(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = reserve(machine, video, "una")
    add(machine, video + b"\0", "vieja", -21)
    document = machine.ok(*TICK)
    assert warned(document) == ["PUBLICATION_EXPIRED", "RESERVE_USED"]
    assert document["data"]["publication"]["video_id"] == video_id


@pytest.mark.parametrize(
    ("lacks", "code"),
    [("draft", "publication_not_found"), ("authorization", ""), ("paused", "project_paused")],
)
def test_one_that_is_not_ready_does_not_go_out_and_says_what_it_lacks(
    machine: Machine, video: bytes, network: FakeInstagram, lacks: str, code: str
) -> None:
    video_id = reserve(machine, video, "una")
    if lacks == "draft":
        schedules.path_in(machine, "uno", "una").unlink()
    elif lacks == "paused":
        machine.ok("project", "pause", "uno")
    else:
        revoked = sending.line("authorization.revoked", "insta", sending.later())
        sending.record(machine, revoked)
    before = tree(machine.store)

    lacking = ask(machine, "tick")["plan"]["reserve"]
    document = machine.ok(*TICK)

    assert (lacking["video_id"], lacking["not_ready"][0]["video_id"]) == (None, video_id)
    found = lacking["not_ready"][0]["impediments"]
    assert found and (not code or code in found)
    assert warned(document) == ["RESERVE_NOT_READY"]
    assert found[0] in document["warnings"][0]["message"]
    assert (network.requests, tree(machine.store)) == ([], before)


def test_the_oldest_one_that_is_ready_goes_out(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    first = reserve(machine, video, "primera")
    second = reserve(machine, video + b"\0", "segunda")
    third = reserve(machine, video + b"\0\0", "tercera")
    schedules.path_in(machine, "uno", "primera").unlink()

    document = machine.ok(*TICK)

    assert first < second < third
    assert document["data"]["publication"]["video_id"] == second
    assert warned(document) == ["RESERVE_NOT_READY", "RESERVE_USED"]
    assert (is_reserve(machine, first), is_reserve(machine, third)) == (True, True)


def test_one_that_fails_is_still_marked_and_does_not_go_out_on_its_own(
    machine: Machine, video: bytes, clock: sends.Clock, network: FakeInstagram
) -> None:
    video_id = reserve(machine, video, "una")
    network.faults["container"] = lambda n: error(400, 100)
    document = refused(machine, 8, "PROVIDER_UNAVAILABLE", *TICK)
    assert document["data"]["changed"] is True
    assert (stored(machine, "una")["status"], is_reserve(machine, video_id)) == ("failed", True)
    network.faults.clear()
    clock.now += timedelta(days=1)
    assert warned(machine.ok(*TICK)) == ["RESERVE_NOT_READY"]


def test_one_in_doubt_stops_being_a_reserve_when_it_is_found(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = reserve(machine, video, "una")
    network.faults["publish"] = lambda n: lost()
    refused(machine, 9, "PUBLICATION_UNKNOWN", *TICK)
    assert is_reserve(machine, video_id) is True
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"
    machine.ok(*schedules.order("reconcile", video_id, "--execute"))
    assert is_reserve(machine, video_id) is False


@pytest.mark.parametrize("why", ["off", "no time", "no zone", "limit", "stopped"])
def test_without_a_time_or_with_the_account_stopped_there_is_no_reserve(
    machine: Machine, video: bytes, network: FakeInstagram, why: str
) -> None:
    reserve(machine, video, "una")
    if why == "off":
        settings(machine, reserve_after=None)
    elif why == "no time":
        settings(machine, reserve_after="mediodía")
    elif why == "no zone":
        sending.account_file(machine, lambda a: a.update(timezone="Nada/Nada"))
    elif why == "limit":
        settings(machine, max_per_day=0)
    else:
        sending.account_file(machine, lambda a: a.update(credential_status="invalid"))
    machine.run(*TICK)
    assert (network.requests, stored(machine, "una")["status"]) == ([], "draft")


def test_another_project_is_not_touched(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    add(machine, video + b"\0", "ajena", 30, "dos")
    before = tree(machine.store / "projects" / "dos")
    machine.ok(*TICK)
    assert stored(machine, "una")["status"] == "published"
    assert tree(machine.store / "projects" / "dos") == before


@pytest.mark.parametrize(
    ("at", "goes"),
    [
        # 20:48 in Madrid the day the clocks go forward and the day they go back.
        (datetime(2027, 3, 28, 18, 47, tzinfo=UTC), False),
        (datetime(2027, 3, 28, 18, 48, tzinfo=UTC), True),
        (datetime(2027, 10, 31, 19, 47, tzinfo=UTC), False),
        (datetime(2027, 10, 31, 19, 48, tzinfo=UTC), True),
    ],
)
def test_its_time_is_that_of_the_account(
    machine: Machine, video: bytes, clock: sends.Clock, at: datetime, goes: bool
) -> None:
    reserve(machine, video, "una")
    settings(machine, reserve_after="20:48")
    clock.now = at
    assert (ask(machine, "tick")["plan"]["reserve"] is not None) is goes


def test_marking_it_is_recorded_once_and_gives_no_permission(
    machine: Machine, video: bytes
) -> None:
    video_id = add(machine, video, "una", 5)
    order = ("video", "set-reserve", video_id, "--project", "uno")
    before = machine.ok("project", "show", "uno")["data"]

    assert machine.ok(*order, "--dry-run")["data"]["plan"] == {"reserve": True}
    assert is_reserve(machine, video_id) is False
    assert machine.ok(*order)["data"]["changed"] is True
    assert machine.ok(*order)["data"]["changed"] is False
    assert is_reserve(machine, video_id) is True
    assert machine.ok(*order, "--off")["data"]["changed"] is True
    assert machine.ok(*order, "--off")["data"]["changed"] is False

    events = [e for e in machine.events() if e["type"] == "video.reserve_set"]
    assert [(e["from"], e["to"]) for e in events] == [("no", "yes"), ("yes", "no")]
    assert machine.ok("project", "show", "uno")["data"] == before


def test_the_limits_change_one_by_one_and_can_be_emptied(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", 5)
    settings(machine, enabled=False)
    order = ("account", "set-limits", "insta")

    def limits() -> dict[str, Any]:
        data = machine.ok("account", "show", "insta")["data"]
        found: dict[str, Any] = data["account"]["publishing"]
        return found

    before = limits()
    change = (*order, "--max-per-day", "2", "--reserve-after", "20:48")
    assert machine.ok(*change, "--dry-run")["data"]["plan"] == {"changes": True}
    assert limits() == before
    assert machine.ok(*change)["data"]["changed"] is True
    assert machine.ok(*change)["data"]["changed"] is False
    assert limits() == before | {"max_per_day": 2, "reserve_after": "20:48"}
    assert limits()["enabled"] is False
    machine.ok(*order, "--reserve-after", "none", "--stale-after-h", "6")
    assert limits() == before | {"max_per_day": 2, "stale_after_h": 6}

    event = next(e for e in machine.events() if e["type"] == "account.limits_set")
    assert event["subject_id"] == "insta"
    assert event["to"] == "max_per_day=2 reserve_after=20:48"


@pytest.mark.parametrize(
    ("extra", "exit_code", "code"),
    [
        ((), 2, "USAGE_ERROR"),
        (("--max-per-day", "-1"), 2, "USAGE_ERROR"),
        (("--max-per-day", "uno"), 2, "USAGE_ERROR"),
        (("--max-per-day", "51"), 3, "MANIFEST_INVALID"),
        (("--stale-after-h", "8761"), 3, "MANIFEST_INVALID"),
        (("--reserve-after", "24:00"), 3, "MANIFEST_INVALID"),
        (("--reserve-after", "8:00"), 3, "MANIFEST_INVALID"),
        (("--reserve-after", "23:31"), 3, "MANIFEST_INVALID"),
        (("--stale-after-h", "0"), 3, "MANIFEST_INVALID"),
    ],
)
def test_a_limit_that_means_nothing_is_refused(
    machine: Machine, extra: tuple[str, ...], exit_code: int, code: str
) -> None:
    permissions.account(machine)
    before = tree(machine.store)
    drafts.refused(machine, exit_code, code, ["account", "set-limits", "insta", *extra])
    assert tree(machine.store) == before


@pytest.mark.parametrize("limit", [1, 5])
def test_two_runs_at_once_send_one_reserve_and_leave_none_in_the_queue(
    machine: Machine,
    video: bytes,
    clock: sends.Clock,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
) -> None:
    reserve(machine, video, "primera")
    reserve(machine, video + b"\0", "segunda")
    settings(machine, max_per_day=limit)
    real = Queue.reserve

    def other(self: Queue, account_id: str) -> Reserve:
        # The other run chooses and opens its attempt while this one looks for a reserve.
        monkeypatch.setattr(Queue, "reserve", real)
        attempt = plans.ATTEMPT | {
            "started_at": clock.now.isoformat(),
            "commit_started_at": None,
            "outcome": "pending",
        }
        at = clock.now.isoformat()
        plans.change(machine, "primera", status="publishing", scheduled_at=at, attempts=[attempt])
        return real(self, account_id)

    monkeypatch.setattr(Queue, "reserve", other)
    refused(machine, 5, "REVISION_CONFLICT", *TICK)

    assert (network.requests, stored(machine, "segunda")["status"]) == ([], "draft")
    refused(machine, 5, "SEND_IN_PROGRESS", *TICK)


@pytest.mark.parametrize("status", ["published", "scheduled"])
def test_a_reserve_never_goes_out_with_something_else_in_the_day(
    machine: Machine, video: bytes, clock: sends.Clock, network: FakeInstagram, status: str
) -> None:
    reserve(machine, video, "una")
    add(machine, video + b"\0", "otra", 30)
    settings(machine, max_per_day=5)

    def meanwhile() -> None:
        sent = {"published_at": clock.now.isoformat(), "post_id": "1"}
        changes = sent if status == "published" else {"scheduled_at": plans.at(5)}
        plans.change(machine, "otra", status=status, **changes)

    clock.during = meanwhile
    refused(machine, 5, "SEND_IN_PROGRESS", *TICK)
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("where", ["second turn", "content"])
def test_a_failure_before_it_begins_leaves_the_draft_as_it_was(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    first = reserve(machine, video, "primera")
    reserve(machine, video + b"\0", "segunda")
    schedules.path_in(machine, "uno", "primera").unlink()
    real, calls = Queue.turn, []

    def turn(self: Queue, account_id: str) -> Any:
        calls.append(1)
        if len(calls) == 2:
            raise CommandError("TOOL_MISSING", "falta ffprobe", "x")
        return real(self, account_id)

    def content(*args: str) -> bytes:
        raise CommandError("RENDER_CHANGED", "otro", "x")

    if where == "content":
        monkeypatch.setattr(wiring, "_content", content)
    else:
        monkeypatch.setattr(Queue, "turn", turn)
    before = tree(machine.store)

    _, document = machine.run(*TICK)

    assert (network.requests, tree(machine.store)) == ([], before)
    assert document["data"]["changed"] is False
    assert document["error"]["details"]["warnings"] == ["RESERVE_NOT_READY"]
    assert is_reserve(machine, first) is True


def test_a_failure_uses_one_reserve_a_day(
    machine: Machine, video: bytes, clock: sends.Clock, network: FakeInstagram
) -> None:
    reserve(machine, video, "primera")
    reserve(machine, video + b"\0", "segunda")
    network.faults["container"] = lambda n: error(400, 100)
    refused(machine, 8, "PROVIDER_UNAVAILABLE", *TICK)
    clock.now += timedelta(minutes=15)
    assert ask(machine, "tick")["plan"]["reserve"] is None
    assert machine.ok(*TICK)["data"]["changed"] is False
    assert stored(machine, "segunda")["status"] == "draft"
    network.faults.clear()
    clock.now += timedelta(days=1)
    machine.ok(*TICK)
    assert stored(machine, "segunda")["status"] == "published"


def test_its_history_says_both_steps(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    machine.ok(*TICK)
    steps = [(e["from"], e["to"]) for e in machine.events() if e["type"].startswith("publication")]
    wanted = [("draft", "scheduled"), ("scheduled", "publishing"), ("publishing", "published")]
    assert steps[-3:] == wanted


def test_it_does_not_take_the_place_of_the_next_day(
    machine: Machine, video: bytes, clock: sends.Clock, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    # 23:50 and 23:44 in Madrid.
    clock.now = datetime(2027, 1, 15, 22, 50, tzinfo=UTC)
    assert ask(machine, "tick")["plan"]["reserve"] is None
    clock.now = datetime(2027, 1, 15, 22, 44, tzinfo=UTC)
    network.faults["upload"] = lambda n: slow(clock, n)
    refused(machine, 5, "INVALID_TRANSITION", *TICK)
    assert network.calls["publish"] == 0


def slow(clock: sends.Clock, number: int) -> None:
    clock.now += timedelta(minutes=20)


def test_what_cannot_be_read_and_what_waits_for_another_day_are_told(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = reserve(machine, video, "una")
    plans.change(machine, "una", status="scheduled", scheduled_at=plans.at(30))
    lacking = ask(machine, "tick")["plan"]["reserve"]["not_ready"]
    wanted = {"project_id": "uno", "video_id": video_id, "impediments": ["already_scheduled"]}
    assert lacking == [wanted]
    path = schedules.path_in(machine, "uno", "una").parents[1] / "video.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"status": "nada"}))
    schedules.path_in(machine, "uno", "una").unlink()
    assert warned(machine.ok(*TICK)) == ["RESERVE_UNREADABLE"]


def test_a_draft_edited_by_hand_may_be_a_reserve(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    reserve(machine, video, "una")
    plans.change(machine, "una", source="a mano", scheduled_at=plans.at(-3))
    machine.ok(*TICK)
    assert stored(machine, "una")["status"] == "published"
