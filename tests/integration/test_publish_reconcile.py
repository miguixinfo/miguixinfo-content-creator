"""`mcc publish reconcile` and the attempts of a process that died (story 5.4, part d)."""

import json
import os
import signal
from datetime import datetime, timedelta
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from mcc.integrations.api import ProxyInjected
from mcc.publishing.adapters.outbound.instagram import Instagram
from mcc.publishing.application.ports import Target
from mcc.publishing.application.reconcile import LAST
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_queue_plan as plans
from tests.integration import test_queue_send as sends
from tests.support.instagram import FakeInstagram, error, lost

Machine = state.Machine
machine = state.machine
tree = state.tree
video, clock, network = sends.video, sends.clock, sends.network
Clock = sends.Clock
add, change, settings = plans.add, plans.change, plans.settings
stored, ended, types, TICK = sends.stored, sends.ended, sends.types, sends.TICK
CONFIRMED = ("--not-published", "--source", "mensaje-7")


@pytest.fixture
def doubtful(machine: Machine, video: bytes, network: FakeInstagram) -> str:
    """A send whose answer was lost."""
    video_id = add(machine, video, "una", -1)
    network.faults["publish"] = lambda n: lost()
    assert machine.run(*TICK)[0] == 9
    network.requests.clear()
    network.calls.clear()
    return video_id


def order(video_id: str, *extra: str) -> list[str]:
    return schedules.order("reconcile", video_id, *extra)


def refused(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    result, document = m.run(*args)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    return document


def test_what_is_in_the_account_is_published_with_its_link_and_its_time(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    network.captions, network.posted = ["Otra", "Hola #uno"], "2027-01-15T11:10:00+0000"

    document = machine.ok(*order(doubtful, "--execute"))

    publication = stored(machine)
    assert (publication["status"], publication["post_id"]) == ("published", "501")
    assert publication["url"] == "https://www.instagram.com/reel/P501/"
    assert publication["published_at"] == "2027-01-15T11:10:00+00:00"
    ended(machine, "published", "published")
    assert (document["data"]["changed"], document["meta"]["executed"]) == (True, True)
    assert (network.calls["publish"], types(machine)[-1]) == (0, "publication.published")
    # Again, there is nothing to close.
    before = tree(machine.store)
    calls = len(network.requests)
    assert machine.ok(*order(doubtful, "--execute"))["data"]["changed"] is False
    assert (len(network.requests), tree(machine.store)) == (calls, before)
    refused(machine, 5, "INVALID_TRANSITION", *order(doubtful, "--execute", *CONFIRMED))


def test_without_execute_it_neither_asks_nor_writes(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    before = tree(machine.store)

    data = machine.ok(*order(doubtful))["data"]

    assert data["plan"] == {"closes_abandoned": False, "asks_the_account": True}
    assert (network.requests, tree(machine.store)) == ([], before)


def test_what_does_not_appear_stays_until_somebody_confirms(
    machine: Machine, doubtful: str, network: FakeInstagram, clock: Clock
) -> None:
    network.captions = ["Otra"]
    before = tree(machine.store)

    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute"))
    refused(machine, 2, "USAGE_ERROR", *order(doubtful, "--execute", "--not-published"))
    refused(machine, 2, "USAGE_ERROR", *order(doubtful, "--execute", "--source", "x"))
    blank = ("--not-published", "--source", " ")
    refused(machine, 3, "PUBLICATION_INVALID", *order(doubtful, "--execute", *blank))
    assert tree(machine.store) == before

    # The network may still be at it.
    refused(machine, 5, "SEND_IN_PROGRESS", *order(doubtful, "--execute", *CONFIRMED))
    assert tree(machine.store) == before
    clock.now += timedelta(minutes=61)
    machine.ok(*order(doubtful, "--execute", *CONFIRMED))
    ended(machine, "failed", "rejected")
    event = machine.events()[-1]
    assert (event["type"], event["source"]) == ("publication.failed", "mensaje-7")
    assert machine.ok(*order(doubtful, "--execute", *CONFIRMED))["data"]["changed"] is False
    # Only now can it be given a time again.
    machine.ok(*schedules.schedule(doubtful, at="2027-01-20T10:00:00+01:00"))


def test_the_account_rules_over_who_says_that_it_did_not_go_out(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"

    machine.ok(*order(doubtful, "--execute", *CONFIRMED))

    assert stored(machine)["status"] == "published"


@pytest.mark.parametrize(
    ("posted", "captions", "found"),
    [
        ("2027-01-15T11:10:00+0000", ["Otro texto"], True),
        ("2027-01-15T11:10:00+0000", ["Una", "Dos"], False),
        # By hand, much later.
        ("2027-01-15T12:00:00+0000", ["Otro texto"], False),
        ("2027-01-15T10:00:00+0000", ["Otro texto"], False),
        (None, ["Otro texto"], False),
    ],
    ids=["the only one later", "two later", "much later", "earlier", "no time"],
)
def test_what_the_network_says_is_out_is_never_closed_as_not_published(
    machine: Machine,
    doubtful: str,
    network: FakeInstagram,
    posted: str | None,
    captions: list[str],
    found: bool,
) -> None:
    network.statuses, network.posted, network.captions = ("PUBLISHED",), posted, captions

    if found:
        machine.ok(*order(doubtful, "--execute", *CONFIRMED))
        assert stored(machine)["post_id"] == "500"
    else:
        refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute", *CONFIRMED))
        ended(machine, "publishing", "unknown")


def test_the_post_of_another_publication_is_not_this_one(
    machine: Machine, video: bytes, doubtful: str, network: FakeInstagram
) -> None:
    add(machine, video + b"\0", "otra", -5)
    sent = {"post_id": "500", "published_at": plans.at(-5)}
    change(machine, "otra", status="published", **sent)
    network.captions = ["Hola #uno"]

    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute"))


@pytest.mark.parametrize("extra", [(), CONFIRMED])
def test_if_the_account_cannot_be_asked_nothing_changes(
    machine: Machine, doubtful: str, network: FakeInstagram, extra: tuple[str, ...]
) -> None:
    network.faults["recent"] = lambda n: error(401, 190)
    before = tree(machine.store / "projects" / "uno" / "videos")

    document = refused(machine, 8, "AUTH_REJECTED", *order(doubtful, "--execute", *extra))

    assert "secreto" not in json.dumps(document)
    # Only the account changes: it stops (story 5.5).
    assert tree(machine.store / "projects" / "uno" / "videos") == before


def test_it_belongs_to_the_machine_that_publishes_also_with_the_account_off(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    settings(machine, runner="cloud")
    refused(machine, 5, "NOT_THE_RUNNER", *order(doubtful, "--execute"))
    assert network.requests == []
    settings(machine, runner="local", enabled=False)
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"
    machine.ok(*order(doubtful, "--execute"))


def test_what_is_not_in_doubt_or_does_not_exist_is_refused(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = add(machine, video, "una", 5)
    refused(machine, 5, "INVALID_TRANSITION", *order(video_id, "--execute"))
    schedules.path_in(machine, "uno", "una").unlink()
    refused(machine, 4, "PUBLICATION_NOT_FOUND", *order(video_id, "--execute"))
    assert network.requests == []


def killed(m: Machine, network: FakeInstagram, clock: Clock, when: str) -> None:
    """A run of the queue in a process that dies in that moment."""

    def die(*args: object) -> None:
        os.kill(os.getpid(), signal.SIGKILL)

    child = os.fork()
    if child == 0:
        if when == "waiting":
            clock.during = die  # in the long wait
        else:
            network.faults["publish"] = die
        execute(create_app(), TICK)
        os._exit(0)
    _, status = os.waitpid(child, 0)
    assert os.WIFSIGNALED(status)


@pytest.mark.parametrize("by", ["tick", "reconcile"])
@pytest.mark.parametrize("when", ["waiting", "ordering"])
def test_a_process_that_dies_is_waited_for_an_hour_and_then_closed(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, when: str, by: str
) -> None:
    video_id = add(machine, video, "una", -1)
    killed(machine, network, clock, when)
    attempt = ended(machine, "publishing", "pending")
    assert (attempt["commit_started_at"] is None) is (when == "waiting")
    run = TICK if by == "tick" else tuple(order(video_id, "--execute"))
    before = tree(machine.store)

    clock.now = datetime.fromisoformat(attempt["started_at"]) + timedelta(minutes=59)
    refused(machine, 5, "SEND_IN_PROGRESS", *run)
    assert (tree(machine.store), network.requests) == (before, [])

    clock.now += timedelta(minutes=2)
    if by == "tick":
        plan = machine.ok(*TICK[:-1])["data"]["plan"]
        assert [a["video_id"] for a in plan["abandoned"]] == [video_id]
        assert tree(machine.store) == before
    result, document = machine.run(*run)
    if when == "waiting":
        assert (result, document["data"]["changed"]) == (0, True)
        ended(machine, "failed", "rejected")
        assert network.calls["recent"] == int(by == "reconcile")
    else:
        assert (result, document["data"]["changed"]) == (0 if by == "tick" else 9, True)
        ended(machine, "publishing", "unknown")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("ordered", [False, True])
def test_once_closed_the_same_run_goes_on_with_the_next_one(
    machine: Machine, video: bytes, network: FakeInstagram, ordered: bool
) -> None:
    add(machine, video, "una", -1)
    add(machine, video + b"\0", "otra", -2)
    started = plans.at(-1.1)
    attempt = plans.ATTEMPT | {
        "outcome": "pending",
        "started_at": started,
        "commit_started_at": started if ordered else None,
    }
    change(machine, "otra", caption="Otro texto", status="publishing", attempts=[attempt])

    data = machine.ok(*TICK)["data"]

    assert data["closed"][0]["status"] == ("publishing" if ordered else "failed")
    # What nobody knows whether it went out counts in the limit of its day (one).
    assert network.calls["publish"] == int(not ordered)
    assert stored(machine)["status"] == ("scheduled" if ordered else "published")


def test_a_change_meanwhile_is_not_covered(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"

    def theirs(number: int) -> None:
        change(machine, "una", source="otra máquina")

    network.faults["recent"] = theirs

    refused(machine, 5, "REVISION_CONFLICT", *order(doubtful, "--execute"))

    ended(machine, "publishing", "unknown")


def test_the_key_is_never_shown(
    machine: Machine, doubtful: str, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_SECRET_INSTAGRAM_MAIN", permissions.SECRET)
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"

    document = machine.ok(*order(doubtful, "--execute"))

    assert network.sent("recent")[0].headers["authorization"] == f"Bearer {permissions.SECRET}"
    assert permissions.SECRET not in json.dumps(document)


def test_an_old_post_with_the_same_text_is_not_this_one(
    machine: Machine, doubtful: str, network: FakeInstagram
) -> None:
    network.captions, network.posted = ["Hola #uno"], "2026-12-20T10:00:00+0000"
    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute"))
    # Without its time nobody can tell, not even a person.
    network.posted = None
    document = refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute", *CONFIRMED))
    assert "sin hora" in document["error"]["message"]


def test_of_two_doubts_with_one_text_the_post_is_of_the_last_order_before_it(
    machine: Machine, video: bytes, doubtful: str, network: FakeInstagram, clock: Clock
) -> None:
    second = add(machine, video + b"\0", "otra", 20)
    attempt = plans.ATTEMPT | {"started_at": plans.at(20), "commit_started_at": plans.at(20.2)}
    change(machine, "otra", status="publishing", attempts=[attempt])
    clock.now += timedelta(hours=30)
    network.captions, network.posted = ["Hola #uno"], plans.at(20.21)

    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute"))
    machine.ok(*order(second, "--execute"))

    assert stored(machine, "otra")["post_id"] == "500"
    machine.ok(*order(doubtful, "--execute", *CONFIRMED))
    assert stored(machine)["status"] == "failed"


@pytest.mark.parametrize("fault", [lost, lambda: error(500, 1), lambda: error(401, 190)])
def test_if_the_upload_cannot_be_asked_for_nothing_is_closed(
    machine: Machine, doubtful: str, network: FakeInstagram, clock: Clock, fault: Any
) -> None:
    clock.now += timedelta(hours=2)
    network.faults["status"] = lambda n: fault()

    result, _ = machine.run(*order(doubtful, "--execute", *CONFIRMED))

    assert result == 8
    ended(machine, "publishing", "unknown")
    # One that expired no longer exists, which says nothing against the person.
    network.faults["status"] = lambda n: error(400, 100, 33)
    machine.ok(*order(doubtful, "--execute", *CONFIRMED))


@pytest.mark.parametrize("posts", [LAST, LAST - 1])
def test_a_list_that_does_not_reach_the_order_says_nothing(
    machine: Machine, doubtful: str, network: FakeInstagram, clock: Clock, posts: int
) -> None:
    network.more = posts < LAST
    clock.now += timedelta(days=60)
    network.captions, network.posted = ["Otra"] * posts, plans.at(24)

    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute", *CONFIRMED))


def test_one_cut_before_the_order_is_also_looked_for(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    """The note of the order may not have arrived from the machine that died."""
    video_id = add(machine, video, "una", -3)
    attempt = plans.ATTEMPT | {
        "started_at": plans.at(-2), "commit_started_at": None, "outcome": "pending",
    }  # fmt: skip
    change(machine, "una", status="publishing", attempts=[attempt])
    network.captions, network.posted = ["Hola #uno"], plans.at(-1.8)

    machine.ok(*order(video_id, "--execute"))

    assert stored(machine)["post_id"] == "500"


def test_an_attempt_that_cannot_be_closed_does_not_stop_the_queue(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    add(machine, video + b"\0", "otra", -5, "dos")
    attempt = plans.ATTEMPT | {
        "started_at": plans.at(-3), "commit_started_at": None, "outcome": "pending",
    }  # fmt: skip
    change(machine, "otra", "dos", caption="Otro", status="publishing", attempts=[attempt])
    machine.ok("project", "archive", "dos")

    document = machine.ok(*TICK)

    assert "ATTEMPT_NOT_CLOSED" in [w["code"] for w in document["warnings"]]
    assert stored(machine)["status"] == "published"
    ended(machine, "published", "published")


def test_a_copy_that_a_sync_left_is_not_closed(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", 5)
    path = schedules.path_in(machine, "uno", "una")
    attempt = plans.ATTEMPT | {"started_at": plans.at(-3), "outcome": "pending"}
    copy = json.loads(path.read_text()) | {"status": "publishing", "attempts": [attempt]}
    path.with_name("insta (conflicted copy).json").write_text(json.dumps(copy))
    before = tree(machine.store)

    data = machine.ok(*TICK)["data"]

    assert (data["closed"], tree(machine.store)) == ([], before)


def test_only_a_number_goes_into_the_address() -> None:
    fake = FakeInstagram()
    instagram = Instagram(ProxyInjected, lambda seconds: None, fake.transport())
    assert instagram.was_published(Target("uno", "A"), "1/../otra") is False
    assert fake.requests == []


@pytest.mark.parametrize("first_one", ["una", "otra"])
def test_one_stopped_by_the_post_of_another_in_doubt_does_not_take_it(
    machine: Machine,
    video: bytes,
    doubtful: str,
    network: FakeInstagram,
    clock: Clock,
    first_one: str,
) -> None:
    """Only one was ordered, and it came out: the second one saw it in the account."""
    second = add(machine, video + b"\0", "otra", 24)
    clock.now = plans.NOON + timedelta(hours=25)
    network.captions, network.posted = ["Hola #uno"], "2027-01-15T11:10:00+0000"
    assert machine.run(*TICK)[0] == 9
    assert ended(machine, "publishing", "unknown", "otra")["commit_started_at"] is None

    if first_one == "otra":
        said = refused(machine, 9, "PUBLICATION_UNKNOWN", *order(second, "--execute", *CONFIRMED))
        assert "otro envío" in said["error"]["message"]
    machine.ok(*order(doubtful, "--execute"))
    machine.ok(*order(second, "--execute", *CONFIRMED))

    assert stored(machine)["post_id"] == "500"
    assert stored(machine, "otra")["status"] == "failed"


def test_two_orders_almost_at_once_with_one_text_stay_in_doubt(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock
) -> None:
    ids = []
    for slug, start in (("una", 0.0), ("otra", 2 / 60)):
        ids.append(add(machine, video + slug.encode(), slug, -1))
        attempt = plans.ATTEMPT | {"commit_started_at": plans.at(start)}
        change(machine, slug, status="publishing", attempts=[attempt])
    clock.now += timedelta(hours=3)
    network.captions, network.posted = ["Hola #uno"], plans.at(0.5 / 60)

    for video_id in ids:
        refused(machine, 9, "PUBLICATION_UNKNOWN", *order(video_id, "--execute", *CONFIRMED))


def test_the_post_of_another_doubt_is_not_taken_for_one_with_another_text(
    machine: Machine, video: bytes, doubtful: str, network: FakeInstagram
) -> None:
    add(machine, video + b"\0", "otra", 5)
    attempt = plans.ATTEMPT | {"commit_started_at": "2027-01-15T11:10:00+00:00"}
    change(machine, "otra", caption="Otra", status="publishing", attempts=[attempt])
    network.statuses = ("PUBLISHED",)
    network.captions, network.posted = ["Otra"], "2027-01-15T11:10:30+0000"

    refused(machine, 9, "PUBLICATION_UNKNOWN", *order(doubtful, "--execute"))
