"""`mcc queue list` and the plan of `mcc queue tick` (story 5.4, part a)."""

import json
import socket
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from mcc.publishing import wiring
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_draft as drafts
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.support.video_files import make

Machine = state.Machine
machine = state.machine
tree = state.tree
put = drafts.put

# 12:00 in Madrid, in winter.
NOON = datetime(2027, 1, 15, 11, 0, tzinfo=UTC)
ATTEMPT: dict[str, Any] = {
    "attempt_id": "a",
    "host_id": "nube",
    "started_at": "2027-01-15T10:00:00+01:00",
    "remote_handle": None,
    "commit_started_at": "2027-01-15T10:05:00+01:00",
    "outcome": "unknown",
    "error": None,
}
EARLY: dict[str, Any] = {
    "started_at": "2027-01-14T23:57:00+01:00",
    "commit_started_at": None,
    "outcome": "pending",
}
DOUBTFUL: dict[str, Any] = {"status": "publishing", "attempts": [ATTEMPT]}


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return make(tmp_path_factory.mktemp("files") / "v.mp4", frames=20, fps=5).read_bytes()


@pytest.fixture(autouse=True)
def surroundings(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """No network, a quality control that passes, and a clock that the test sets."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("la cola ha usado la red")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("MCC_HOST_ROLE", "local")
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)

    def set_clock(now: datetime) -> None:
        monkeypatch.setattr(wiring, "_now", lambda: now)

    set_clock(NOON)
    return set_clock


def settings(m: Machine, **changes: Any) -> None:
    sending.account_file(m, lambda a: a["publishing"].update(changes))


def add(m: Machine, content: bytes, slug: str, hours: float, project_id: str = "uno") -> str:
    """A scheduled video whose time is that many hours from `NOON`."""
    video_id = schedules.approved(m, content, slug, project_id)
    if not (m.store / "accounts" / "insta").exists():
        permissions.account(m)
        permissions.enable(m)
        settings(m, runner="local")
    m.ok("project", "add-account", project_id, "insta")
    m.ok(*drafts.draft(video_id, project_id=project_id))
    change(m, slug, project_id, status="scheduled", scheduled_at=at(hours))
    return video_id


def at(hours: float) -> str:
    return (NOON + timedelta(hours=hours)).isoformat()


def change(m: Machine, slug: str, project_id: str = "uno", **changes: Any) -> None:
    path = schedules.path_in(m, project_id, slug)
    path.write_text(json.dumps(json.loads(path.read_text()) | changes))


def ask(m: Machine, name: str, account: str = "insta") -> dict[str, Any]:
    """Runs it and proves that nothing was written, in the store or around it."""
    before = tree(m.store.parent)
    data: dict[str, Any] = m.ok("queue", name, "--account", account)["data"]
    assert tree(m.store.parent) == before
    return data


def tick(m: Machine) -> dict[str, Any]:
    data = ask(m, "tick")
    assert data["changed"] is False
    plan: dict[str, Any] = data["plan"]
    return plan


def codes(plan: dict[str, Any]) -> list[str]:
    return [i["code"] for i in plan["impediments"]]


def test_the_oldest_due_one_is_chosen_whatever_its_project(machine: Machine, video: bytes) -> None:
    add(machine, video, "reciente", -1)
    oldest = add(machine, video + b"\0", "antigua", -3, "dos")
    add(machine, video + b"\0\0", "futura", 1)

    plan = tick(machine)

    assert plan["ready"] is True, plan
    assert (plan["publication"]["project_id"], plan["publication"]["video_id"]) == ("dos", oldest)
    assert plan["publication"]["scheduled_at_local"] == "2027-01-15T09:00:00+01:00"
    items = ask(machine, "list")["items"]
    assert [i["due"] for i in items] == [True, True, False]
    assert items[0]["video_id"] == oldest


def test_a_time_with_another_offset_is_compared_as_an_instant(
    machine: Machine, video: bytes
) -> None:
    add(machine, video, "una", -1)
    older = add(machine, video + b"\0", "otra", -2)
    # 09:00 UTC, though its text sorts after the other.
    change(machine, "otra", scheduled_at="2027-01-15T18:00:00+09:00")

    assert tick(machine)["publication"]["video_id"] == older


def test_nothing_due_is_correct_and_changes_nothing(machine: Machine, video: bytes) -> None:
    permissions.account(machine)
    empty = ask(machine, "list")
    assert (empty["items"], empty["sending"]) == ([], [])
    assert tick(machine)["publication"] is None
    add(machine, video, "futura", 0.01)
    plan = tick(machine)
    assert (plan["ready"], plan["publication"], plan["impediments"]) == (False, None, [])


@pytest.mark.parametrize(
    ("changes", "counted"),
    [
        ({"status": "published", "published_at": "2027-01-15T00:01:00+01:00"}, 1),
        ({"status": "published", "published_at": "2027-01-14T23:59:00+01:00"}, 0),
        # 00:30 of the 15th in Madrid.
        ({"status": "measured", "published_at": "2027-01-14T23:30:00+00:00"}, 1),
        (DOUBTFUL, 1),
        ({"status": "publishing", "attempts": []}, 1),
        # Abandoned before the order: it did not go out.
        ({"status": "publishing", "attempts": [ATTEMPT | EARLY]}, 0),
        ({"status": "publishing", "attempts": [ATTEMPT | EARLY | {"outcome": "unknown"}]}, 0),
        ({"status": "failed", "attempts": [ATTEMPT]}, 1),
        ({"status": "failed", "attempts": [ATTEMPT | {"outcome": "rejected"}]}, 0),
        ({"status": "draft"}, 0),
    ],
    ids=["today", "yesterday", "local day", "doubtful", "undated", "abandoned",
         "yesterday in doubt",
         "failed in doubt", "rejected",
         "draft"],
)  # fmt: skip
def test_the_daily_limit_counts_every_project_and_what_is_in_doubt(
    machine: Machine, video: bytes, changes: dict[str, Any], counted: int
) -> None:
    add(machine, video, "vencida", -1)
    add(machine, video + b"\0", "anterior", -5, "dos")
    sent = {"post_id": "1"} if changes["status"] in ("published", "measured") else {}
    change(machine, "anterior", "dos", **changes | sent)

    data = ask(machine, "tick")

    # An account that does not say sends one a day.
    assert (data["account"]["max_per_day"], data["account"]["sent_today"]) == (1, counted)
    assert ("daily_limit_reached" in codes(data["plan"])) is bool(counted)
    settings(machine, max_per_day=2)
    assert "daily_limit_reached" not in codes(tick(machine))
    settings(machine, max_per_day=0)
    assert "daily_limit_reached" in codes(tick(machine))


def test_one_that_is_being_sent_over_midnight_counts_today(
    machine: Machine, video: bytes, surroundings: Callable[[datetime], None]
) -> None:
    add(machine, video, "vencida", -12)
    add(machine, video + b"\0", "anterior", -13)
    change(machine, "anterior", status="publishing", attempts=[ATTEMPT | EARLY])
    # 00:05 of the 15th in Madrid; it began at 23:57 and has not been ordered.
    surroundings(datetime(2027, 1, 14, 23, 5, tzinfo=UTC))

    data = ask(machine, "tick")

    assert data["account"]["sent_today"] == 1
    assert codes(data["plan"]) == ["send_in_progress", "daily_limit_reached"]


def test_the_limit_is_free_again_after_local_midnight(
    machine: Machine, video: bytes, surroundings: Callable[[datetime], None]
) -> None:
    add(machine, video, "vencida", -1)
    add(machine, video + b"\0", "anterior", -5)
    change(machine, "anterior", status="published", post_id="1",
           published_at="2027-01-15T10:00:00+01:00")  # fmt: skip

    surroundings(datetime(2027, 1, 15, 22, 59, tzinfo=UTC))
    assert codes(tick(machine)) == ["daily_limit_reached"]
    surroundings(datetime(2027, 1, 15, 23, 1, tzinfo=UTC))
    assert tick(machine)["ready"] is True


def test_a_copy_of_what_was_sent_counts_once_and_is_never_chosen(
    machine: Machine, video: bytes
) -> None:
    add(machine, video, "vencida", -1)
    path = schedules.path_in(machine, "uno", "vencida")
    copy = json.loads(path.read_text()) | DOUBTFUL
    for number in (1, 2):
        path.with_name(f"insta (conflicted copy {number}).json").write_text(json.dumps(copy))

    data = ask(machine, "tick")

    assert data["account"]["sent_today"] == 1
    assert {"daily_limit_reached", "duplicate_content"} <= set(codes(data["plan"]))
    path.unlink()
    assert tick(machine)["publication"] is None


def test_every_impediment_of_the_chosen_one_is_listed(machine: Machine, video: bytes) -> None:
    add(machine, video, "vencida", -30)
    settings(machine, runner="cloud", enabled=False)
    machine.ok("project", "pause", "uno")
    (machine.store / "PAUSE").write_text("")
    change(machine, "vencida", caption="#a " * 31)

    data = ask(machine, "tick")

    assert (data["account"]["runner"], data["account"]["host_role"]) == ("cloud", "local")
    assert set(codes(data["plan"])) == {
        "not_the_runner",
        "account_disabled",
        "project_paused",
        "store_paused",
        "schedule_expired",
    }
    assert [v["rule"] for v in data["plan"]["violations"]] == ["hashtags"]
    assert data["plan"]["ready"] is False


def test_the_runner_is_the_role_of_this_machine(
    machine: Machine, video: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(machine, video, "vencida", -1)
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    assert codes(tick(machine)) == ["not_the_runner"]
    # The default is not a declaration.
    monkeypatch.delenv("MCC_HOST_ROLE")
    data = ask(machine, "tick")
    assert (data["account"]["host_role"], codes(data["plan"])) == (None, ["not_the_runner"])
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    settings(machine, runner="cloud")
    assert tick(machine)["ready"] is True


def test_what_is_in_doubt_is_listed_apart_and_not_sent_again(
    machine: Machine, video: bytes
) -> None:
    video_id = add(machine, video, "dudosa", -1)
    change(machine, "dudosa", **DOUBTFUL)

    data = ask(machine, "list")

    assert data["items"] == []
    assert [s["video_id"] for s in data["sending"]] == [video_id]
    assert tick(machine)["publication"] is None


@pytest.mark.parametrize("video_id", ["vid_" + "0" * 26, None], ids=["unknown", "another"])
def test_a_file_that_names_another_video_is_not_ready(
    machine: Machine, video: bytes, video_id: str | None
) -> None:
    other = add(machine, video + b"\0", "otro", 5)
    add(machine, video, "vencida", -1)
    change(machine, "vencida", video_id=video_id or other)

    plan = tick(machine)

    assert plan["ready"] is False
    assert "publication_mismatch" in codes(plan)


def test_an_account_whose_zone_does_not_exist_is_told_and_not_counted(
    machine: Machine, video: bytes
) -> None:
    add(machine, video, "vencida", -1)
    sending.account_file(machine, lambda a: a.update(timezone="Nowhere"))

    data = ask(machine, "tick")

    assert data["account"]["sent_today"] is None
    assert "timezone_invalid" in codes(data["plan"])
    assert ask(machine, "list")["items"][0]["scheduled_at_local"] is None


def test_an_unknown_account_or_an_unreadable_publication_stops_both(
    machine: Machine, video: bytes
) -> None:
    add(machine, video, "vencida", -1)
    schedules.path_in(machine, "uno", "vencida").write_text("{")
    for name in ("list", "tick"):
        order = ["queue", name, "--account"]
        drafts.refused(machine, 4, "ACCOUNT_NOT_FOUND", [*order, "otra"])
        drafts.refused(machine, 3, "INVALID_IDENTIFIER", [*order, "../x"])
        drafts.refused(machine, 3, "MANIFEST_INVALID", [*order, "insta"])


def test_the_day_alone_of_an_imported_send_is_taken_as_written(
    machine: Machine, video: bytes
) -> None:
    add(machine, video, "vencida", -1)
    add(machine, video + b"\0", "antigua", -5)
    change(machine, "antigua", status="published", imported=True, time_unknown=True,
           published_at="2027-01-15T23:59:00+00:00")  # fmt: skip

    assert ask(machine, "tick")["account"]["sent_today"] == 1


def test_a_malformed_video_is_refused_without_repeating_it(machine: Machine, video: bytes) -> None:
    add(machine, video, "vencida", -1)
    odd = "\x1b[31m" + permissions.SECRET
    change(machine, "vencida", video_id=odd)

    for name in ("list", "tick"):
        order = ["queue", name, "--account", "insta"]
        document = drafts.refused(machine, 3, "MANIFEST_INVALID", order)
        assert permissions.SECRET not in json.dumps(document)
        assert "vencida/publications/insta.json" in document["error"]["message"]


def test_two_sends_with_a_repeated_identifier_are_two(machine: Machine, video: bytes) -> None:
    today = {"status": "published", "published_at": at(-2), "publication_id": "pub_" + "0" * 26}
    for number in (1, 2):
        add(machine, video + b"\0" * number, f"video-{number}", -5)
        change(machine, f"video-{number}", post_id=str(number), **today)

    assert ask(machine, "tick")["account"]["sent_today"] == 2


def test_what_was_sent_without_any_date_is_told_apart(machine: Machine, video: bytes) -> None:
    add(machine, video, "antigua", -5)
    change(machine, "antigua", status="published", imported=True, post_id="1")

    account = ask(machine, "tick")["account"]

    assert (account["sent_today"], account["sent_undated"]) == (0, 1)


def test_a_time_at_the_end_of_the_calendar_has_no_local_one(machine: Machine, video: bytes) -> None:
    add(machine, video, "lejana", 1)
    change(machine, "lejana", scheduled_at="9999-12-31T23:59:59+00:00")

    assert ask(machine, "list")["items"][0]["scheduled_at_local"] is None


def test_an_unreadable_video_is_not_told_as_another_file(machine: Machine, video: bytes) -> None:
    add(machine, video, "vencida", -1)
    add(machine, video + b"\0", "rota", 5)
    videos.manifest(machine, "rota").write_text("{")

    found = codes(tick(machine))

    assert "video_unreadable" in found
    assert "publication_mismatch" not in found
