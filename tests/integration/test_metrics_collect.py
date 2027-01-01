"""`mcc metrics collect` against a fake Instagram (story 5.6, E05-REQ-11)."""

import json
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcc.metrics import wiring
from mcc.publishing.application.statistics import Publishings
from mcc.shared.api import CommandError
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
Clock = sends.Clock
add, change, settings, stored = plans.add, plans.change, plans.settings, sends.stored
refused = reconciles.refused
PLAN = ("metrics", "collect", "--account", "insta")
COLLECT = (*PLAN, "--execute")
FIELDS = ("views", "reach", "likes", "comments", "shares", "saves", "avg_watch_s", "retention_pct")


@pytest.fixture(autouse=True)
def surroundings(
    network: FakeInstagram, clock: Clock, monkeypatch: pytest.MonkeyPatch, machine: Machine
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("se ha usado la red")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(wiring, "_now", lambda: clock.now)


def published(
    m: Machine, content: bytes, slug: str, days: float, project_id: str = "uno", **more: Any
) -> str:
    """A video that went out that many days before `NOON`."""
    video_id = add(m, content, slug, -1, project_id)
    at = (plans.NOON - timedelta(days=days)).isoformat()
    sent = {"status": "published", "post_id": "9001", "published_at": at}
    change(m, slug, project_id, **(sent | more))
    return video_id


def path(m: Machine, slug: str = "una", project_id: str = "uno") -> Path:
    folder = schedules.path_in(m, project_id, slug).parent.parent
    return folder / "metrics" / "insta.jsonl"


def lines(m: Machine, slug: str = "una", project_id: str = "uno") -> list[dict[str, Any]]:
    file = path(m, slug, project_id)
    return [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []


def write(m: Machine, text: str, slug: str = "una") -> bytes:
    path(m, slug).parent.mkdir(exist_ok=True)
    path(m, slug).write_text(text)
    return path(m, slug).read_bytes()


def test_a_video_is_measured_in_each_window_and_nothing_written_changes(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock
) -> None:
    video_id = published(machine, video, "una", 0)
    began, measured, before = clock.now, [], b""

    for day in range(33):
        clock.now = began + timedelta(days=day)
        data = machine.ok(*COLLECT)["data"]
        if data["changed"]:
            measured.append(day)
            content = path(machine).read_bytes()
            assert content.startswith(before)
            before = content
            # Again on the same day.
            assert machine.ok(*COLLECT)["data"]["changed"] is False
            assert path(machine).read_bytes() == content

    assert measured == [2, 7, 28]
    found = lines(machine)
    assert [(x["window_day"], x["age_days"]) for x in found] == [(2, 2), (7, 7), (28, 28)]
    publication = stored(machine)
    assert found[0] == {
        "publication_id": publication["publication_id"],
        "window_day": 2,
        "age_days": 2,
        "fetched_at": (began + timedelta(days=2)).isoformat(),
        "views": 300,
        "reach": 250,
        "likes": 7,
        "comments": 0,
        "shares": 2,
        "saves": 3,
        "avg_watch_s": 2.4,
        "retention_pct": found[0]["retention_pct"],
        "followers": 120,
        "missing": {},
        "source": "instagram",
    }
    manifest = path(machine).parent.parent / "video.json"
    [render] = json.loads(manifest.read_text())["renders"]
    assert found[0]["retention_pct"] == round(240 / render["duration_s"], 1)
    assert publication["status"] == "measured"
    event = machine.events()[-1]
    assert (event["type"], event["from"], event["to"]) == (
        "publication.measured",
        "published",
        "measured",
    )
    # One call for each publication, and one for the account.
    assert dict(network.calls) == {"accounts": 3, "figures": 3}
    assert video_id == publication["video_id"]


@pytest.mark.parametrize(
    ("age", "window"),
    [(1, None), (2, 2), (5, 2), (6, None), (7, 7), (10, 7), (11, None), (28, 28), (31, 28),
     (32, None)],
)  # fmt: skip
def test_the_margin_of_each_window(
    machine: Machine, video: bytes, network: FakeInstagram, age: int, window: int | None
) -> None:
    published(machine, video, "una", age)

    data = machine.ok(*COLLECT)["data"]

    assert [x["window_day"] for x in lines(machine)] == ([window] if window else [])
    assert [x["window_day"] for x in data["measured"]] == ([window] if window else [])
    lost = [w for w in (2, 7, 28) if age > w + 3]
    assert [x["window_day"] for x in data["lost"]] == lost
    assert bool(network.requests) is (window is not None)


@pytest.mark.parametrize(
    ("at", "now", "more", "age"),
    [
        # 23:30 in Madrid, and a little after midnight two days later.
        ("2027-01-12T22:30:00+00:00", "2027-01-14T23:05:00+00:00", {}, 3),
        ("2027-01-12T23:30:00+00:00", "2027-01-14T22:55:00+00:00", {}, 1),
        # Its time means nothing, nor does the zone that it was written in.
        ("2027-01-13T00:00:00+14:00", "2027-01-15T11:00:00+00:00", {"time_unknown": True}, 2),
    ],
)
def test_the_age_is_in_days_of_the_account(
    machine: Machine,
    video: bytes,
    clock: Clock,
    at: str,
    now: str,
    more: dict[str, Any],
    age: int,
) -> None:
    published(machine, video, "una", 2, published_at=at, **more)
    clock.now = datetime.fromisoformat(now)

    data = machine.ok(*COLLECT)["data"]

    assert [x["age_days"] for x in data["measured"]] == ([age] if age > 1 else [])


IMPORTED = {
    "publication_id": None,
    "window_day": 2,
    "age_days": 3,
    "fetched_at": "2027-01-13T00:00:00+01:00",
    "views": None,
    "likes": 4,
    "missing": {"publication_id": "not_imported"},
    "source": "cerebro/videos/una.json",
}


def test_an_imported_window_is_not_measured_again(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 4)
    before = write(machine, json.dumps(IMPORTED))

    assert machine.ok(*COLLECT)["data"]["changed"] is False

    assert (path(machine).read_bytes(), network.requests) == (before, [])


@pytest.mark.parametrize("wrong", [{"source": None}, {"fetched_at": None},
                                   {"publication_id": "pub_otra"}])  # fmt: skip
def test_what_is_not_a_fact_of_it_does_not_cover_its_window(
    machine: Machine, video: bytes, wrong: dict[str, Any]
) -> None:
    published(machine, video, "una", 4)
    # Without its last end of line.
    before = write(machine, json.dumps(IMPORTED | wrong))

    machine.ok(*COLLECT)

    assert path(machine).read_bytes().startswith(before + b"\n")
    assert [x["window_day"] for x in lines(machine)] == [2, 2]


def test_a_first_run_after_two_weeks_says_what_was_lost(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 15)

    document = machine.ok(*COLLECT)

    data = document["data"]
    assert [x["window_day"] for x in data["lost"]] == [2, 7]
    assert (data["changed"], lines(machine), network.requests) == (False, [], [])


@pytest.mark.parametrize("fault", [(400, 10, None), (403, 10, None), (403, 200, None)])
def test_without_the_permission_the_rest_is_kept_and_it_says_its_name(
    machine: Machine, video: bytes, network: FakeInstagram, fault: tuple[int, int, int | None]
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 7)
    network.faults["figures"] = lambda n: error(*fault) if n == 1 else None

    document = machine.ok(*COLLECT)

    for line in (*lines(machine), *lines(machine, "otra")):
        assert (line["likes"], line["comments"], line["followers"]) == (7, 0, 120)
        private = ("views", "reach", "shares", "saves", "avg_watch_s", "retention_pct")
        assert [line[name] for name in private] == [None] * 6
        assert line["missing"] == dict.fromkeys(private, "permission_missing")
    # Once it is known, it is not asked for again.
    assert network.calls["figures"] == 3
    assert document["data"]["missing_permission"] == "instagram_manage_insights"
    [warning] = document["warnings"]
    assert warning["code"] == "STATISTICS_PERMISSION_MISSING"
    assert "instagram_manage_insights" in warning["message"]
    assert "secreto" not in json.dumps(document) and "INSTAGRAM_MAIN" not in json.dumps(document)
    account = machine.ok("account", "show", "insta")["data"]["account"]
    assert account["credential_status"] == "unknown"


def test_a_zero_is_kept_and_what_does_not_come_is_not_a_zero(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    network.figures = {
        "like_count": True,
        "comments_count": -1,
        "views": 0,
        "reach": "12",
        "shares": None,
        "ig_reels_avg_watch_time": 0,
    }
    network.followers = None

    machine.ok(*COLLECT)

    [line] = lines(machine)
    assert [line[name] for name in FIELDS] == [0, None, None, None, None, None, 0.0, 0.0]
    gone = ("likes", "comments", "reach", "shares", "saves", "followers")
    assert line["missing"] == dict.fromkeys(gone, "not_returned")


def test_without_the_length_of_the_file_there_is_no_retention(
    machine: Machine, video: bytes
) -> None:
    published(machine, video, "una", 2, imported=True, render_id=None, sha256=None)

    machine.ok(*COLLECT)

    [line] = lines(machine)
    assert (line["avg_watch_s"], line["retention_pct"]) == (2.4, None)
    assert line["missing"] == {"retention_pct": "duration_unknown"}


def test_without_execute_it_only_says_what_it_would_measure(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    published(machine, video, "una", 2)
    # Whichever machine it is.
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    before = tree(machine.store)

    document = machine.ok(*PLAN)

    [item] = document["data"]["plan"]["measures"]
    assert (item["window_day"], item["age_days"], item["project_id"]) == (2, 2, "uno")
    assert (document["data"]["changed"], document["meta"]["executed"]) == (False, False)
    assert (network.requests, tree(machine.store)) == ([], before)


def test_one_that_fails_does_not_lose_the_others(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    for number, slug in enumerate(("a", "b", "c")):
        published(machine, video + b"\0" * number, slug, 2)
    network.faults["figures"] = lambda n: lost() if n == 2 else None

    document = refused(machine, 8, "PROVIDER_UNAVAILABLE", *COLLECT)

    data = document["data"]
    assert (len(data["measured"]), data["changed"]) == (2, True)
    [missing] = data["failed"]
    measured = {x["publication_id"] for x in data["measured"]}
    assert missing["publication_id"] not in measured
    assert missing["publication_id"] in document["error"]["message"]
    assert sum(len(lines(machine, slug)) for slug in ("a", "b", "c")) == 2
    # The next run measures only that one.
    network.calls.clear()
    assert len(machine.ok(*COLLECT)["data"]["measured"]) == 1
    assert network.calls["figures"] == 1


@pytest.mark.parametrize(
    ("where", "answer", "code", "status"),
    [
        ("accounts", (401, 190, None), "AUTH_REJECTED", "invalid"),
        ("accounts", (400, 4, None), "PROVIDER_UNAVAILABLE", "unknown"),
        ("accounts", (500, 2, None), "PROVIDER_UNAVAILABLE", "unknown"),
        ("figures", (400, 200, 5258005), "AUTH_REJECTED", "invalid"),
        ("figures", (400, 190, None), "AUTH_REJECTED", "invalid"),
        ("figures", (403, 4, None), "PROVIDER_UNAVAILABLE", "unknown"),
        # Whoever says it: Meta blocks who insists after a 403.
        ("figures", (403, 1, None), "PROVIDER_UNAVAILABLE", "unknown"),
        ("figures", (403, 2, None), "PROVIDER_UNAVAILABLE", "unknown"),
    ],
)
def test_after_a_limit_or_a_rejection_it_does_not_insist(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    where: str,
    answer: tuple[int, int, int | None],
    code: str,
    status: str,
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    network.faults[where] = lambda n: error(*answer)

    document = refused(machine, 8, code, *COLLECT)

    assert network.calls[where] == 1
    assert (lines(machine), lines(machine, "otra")) == ([], [])
    failed = [x["code"] for x in document["data"]["failed"]]
    assert failed == (["not_attempted"] * 2 if where == "accounts" else [code, "not_attempted"])
    account = machine.ok("account", "show", "insta")["data"]["account"]
    assert account["credential_status"] == status
    if status == "invalid":
        assert "mcc doctor --online" in document["error"]["hint"]
        network.requests.clear()
        refused(machine, 8, "AUTH_REJECTED", *COLLECT)
        assert network.requests == []


def test_only_the_machine_that_publishes_measures(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    settings(machine, runner="cloud")
    before = tree(machine.store)

    refused(machine, 5, "NOT_THE_RUNNER", *COLLECT)

    assert (network.requests, tree(machine.store)) == ([], before)


def test_an_account_switched_off_is_measured(machine: Machine, video: bytes) -> None:
    published(machine, video, "una", 2)
    settings(machine, enabled=False)

    assert machine.ok(*COLLECT)["data"]["changed"] is True


def test_each_measurement_stays_in_its_project(machine: Machine, video: bytes) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 7, "dos", post_id="9002")

    machine.ok(*COLLECT)

    for slug, project_id in (("una", "uno"), ("otra", "dos")):
        [line] = lines(machine, slug, project_id)
        assert line["publication_id"] == stored(machine, slug, project_id)["publication_id"]
    files = [f for f in machine.store.rglob("*.jsonl") if f.parent.name == "metrics"]
    assert sorted(files) == sorted([path(machine), path(machine, "otra", "dos")])


def test_a_broken_file_is_named_and_left_as_it_is(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    before = write(machine, '{"roto')

    document = refused(machine, 3, "MANIFEST_INVALID", *COLLECT)

    assert path(machine).read_bytes() == before
    assert len(lines(machine, "otra")) == 1
    assert len(document["data"]["failed"]) == 1
    assert network.calls["figures"] == 1


def test_a_publication_that_cannot_be_read_does_not_stop_the_others(
    machine: Machine, video: bytes
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    schedules.path_in(machine, "uno", "una").write_text("{")

    document = refused(machine, 3, "MANIFEST_INVALID", *COLLECT)

    assert document["data"]["failed"][0]["project_id"] == "uno"
    assert len(lines(machine, "otra")) == 1


def test_nothing_is_asked_for_an_archived_project(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    machine.ok("project", "archive", "uno")

    document = machine.run(*COLLECT)[1]

    assert (document["ok"], network.requests, lines(machine)) == (False, [], [])


def test_one_without_its_identifier_or_its_date_is_told_and_is_no_failure(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2, imported=True, post_id=None)
    published(machine, video + b"\0", "otra", 2, imported=True, published_at=None)

    data = machine.ok(*COLLECT)["data"]

    reasons = sorted(x["reason"] for x in data["unmeasurable"])
    assert reasons == ["post_id_missing", "published_at_missing"]
    assert network.requests == []


def test_one_measured_but_not_closed_is_closed_by_the_next_run(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    published(machine, video, "una", 28)

    def fail(*args: object) -> None:
        raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no se puede escribir", "x")

    with monkeypatch.context() as patch:
        patch.setattr(Publishings, "close", fail)
        document = refused(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *COLLECT)
    assert (document["data"]["changed"], len(lines(machine))) == (True, 1)
    assert stored(machine)["status"] == "published"
    assert len(machine.ok(*PLAN)["data"]["plan"]["closes"]) == 1
    network.requests.clear()

    data = machine.ok(*COLLECT)["data"]

    assert (data["changed"], len(data["closed"]), network.requests) == (True, 1, [])
    assert (stored(machine)["status"], len(lines(machine))) == ("measured", 1)
    assert machine.ok(*COLLECT)["data"]["changed"] is False


def test_two_at_once_leave_one_measurement(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)

    def other(number: int) -> None:
        write(machine, json.dumps(IMPORTED) + "\n")

    network.faults["figures"] = other

    assert machine.ok(*COLLECT)["data"]["changed"] is False
    assert lines(machine) == [IMPORTED]


def test_the_brain_compares_what_was_measured(machine: Machine, video: bytes, clock: Clock) -> None:
    # The brain looks at the real clock.
    clock.now = datetime.now(UTC)
    at = (clock.now - timedelta(days=7)).isoformat()
    published(machine, video, "una", 7, published_at=at)
    project = machine.store / "projects" / "uno" / "project.yaml"
    text = project.read_text()
    assert "niche: null" in text
    project.write_text(text.replace("niche: null", "niche: faros"))
    machine.ok(*COLLECT)

    data = machine.ok("brain", "compare", "format", "--project", "uno")["data"]

    assert (data["excluded"], data["incomplete"]) == ([], False)
    assert '"median": 300' in json.dumps(data)


def test_an_account_of_another_network_is_not_asked_there(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    sending.account_file(machine, lambda a: a.update(platform="youtube"))

    document = machine.run(*COLLECT)[1]

    assert (document["ok"], network.requests, lines(machine)) == (False, [], [])


def test_a_rejection_is_what_is_told_whatever_failed_before(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    write(machine, '{"roto')
    network.faults["figures"] = lambda n: error(400, 190)

    document = refused(machine, 8, "AUTH_REJECTED", *COLLECT)

    assert "mcc doctor --online" in document["error"]["hint"]
    assert len(document["data"]["failed"]) == 2


def test_a_file_too_long_to_be_read_whole_is_left_as_it_is(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    line = json.dumps(IMPORTED | {"age_days": 1, "window_day": None}) + "\n"
    before = write(machine, line + " " * (1024 * 1024) + "\n" + line)

    refused(machine, 3, "MANIFEST_INVALID", *COLLECT)

    assert (path(machine).read_bytes(), network.requests) == (before, [])


@pytest.mark.parametrize("odd", [[2], {"a": 1}, "2", None])
def test_an_odd_window_written_by_hand_breaks_nothing(
    machine: Machine, video: bytes, odd: object
) -> None:
    published(machine, video, "una", 7)
    write(machine, json.dumps(IMPORTED | {"window_day": odd}) + "\n")

    assert len(machine.ok(*COLLECT)["data"]["measured"]) == 1


def test_a_missing_permission_is_remembered_though_the_rest_fails(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    network.faults["figures"] = lambda n: error(403, 10) if n == 1 else lost()

    document = refused(machine, 8, "PROVIDER_UNAVAILABLE", *COLLECT)

    assert network.calls["figures"] == 3
    assert document["data"]["missing_permission"] == "instagram_manage_insights"


def test_one_that_another_run_closed_is_no_failure(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 28)

    def other(number: int) -> None:
        write(machine, json.dumps(IMPORTED | {"window_day": 28, "age_days": 28}) + "\n")
        change(machine, "una", status="measured")

    network.faults["figures"] = other

    data = machine.ok(*COLLECT)["data"]

    assert (data["changed"], data["closed"], len(lines(machine))) == (False, [], 1)


def test_an_imported_one_without_its_date_is_closed_if_it_has_its_last_window(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2, imported=True, published_at=None)
    write(machine, json.dumps(IMPORTED | {"window_day": 28, "age_days": 29}) + "\n")

    data = machine.ok(*COLLECT)["data"]

    assert (len(data["closed"]), data["unmeasurable"], network.requests) == (1, [], [])


def test_a_paused_store_is_measured(machine: Machine, video: bytes) -> None:
    published(machine, video, "una", 2)
    (machine.store / "PAUSE").touch()

    assert machine.ok(*COLLECT)["data"]["changed"] is True


def test_after_a_403_of_somebody_in_between_it_does_not_insist(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    published(machine, video, "una", 2)
    published(machine, video + b"\0", "otra", 2)
    network.faults["figures"] = lambda n: httpx.Response(403, text="Forbidden")

    refused(machine, 8, "PROVIDER_UNAVAILABLE", *COLLECT)

    assert network.calls["figures"] == 1


def test_a_full_file_takes_no_more(machine: Machine, video: bytes) -> None:
    published(machine, video, "una", 2)
    before = write(machine, " " * (1024 * 1024 - 1) + "\n")

    refused(machine, 3, "MANIFEST_INVALID", *COLLECT)

    assert path(machine).read_bytes() == before
