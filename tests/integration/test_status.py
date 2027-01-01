"""`mcc status`: what waits and what is in red (story 5.8, part c, INV-11.9)."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest

from mcc.cli.wiring import create_app, execute
from tests.integration import test_permissions as permissions
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_queue_plan as plans
from tests.integration import test_send_permission as sending

Machine = plans.Machine
machine, video, surroundings = plans.machine, plans.video, plans.surroundings
add, change, NOON = plans.add, plans.change, plans.NOON


def status(m: Machine, project_id: str = "uno") -> dict[str, Any]:
    before = plans.tree(m.store)
    data: dict[str, Any] = m.ok("status", "--project", project_id)["data"]
    assert plans.tree(m.store) == before
    return data


def codes(data: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [(a["code"], a["video_id"]) for a in data["alerts"]]


def test_a_project_with_nothing_wrong_has_nothing_in_red(machine: Machine, video: bytes) -> None:
    video_id = add(machine, video, "una", 3)
    machine.ok(*permissions.BUDGET, "--source", "m", "--daily", "10", "--monthly", "50")

    data = status(machine)

    [account] = data["accounts"]
    assert data["alerts"] == []
    assert (account["account_id"], account["enabled"]) == ("insta", True)
    assert [i["video_id"] for i in account["queue"]] == [video_id]
    assert (account["sending"], account["measurements"]) == ([], [])
    [spend] = data["spend"]
    assert (spend["provider"], spend["day"]["remaining"]) == ("elevenlabs", 10)


def test_a_late_one_a_doubtful_one_and_a_stopped_account_are_in_red(
    machine: Machine, video: bytes
) -> None:
    late = add(machine, video, "tarde", -2)
    doubtful = add(machine, video + b"\0", "duda", 1)
    change(machine, "duda", "uno", **plans.DOUBTFUL)
    sending.account_file(machine, lambda a: a.update(credential_status="invalid"))

    data = status(machine)

    assert sorted(codes(data), key=str) == sorted(
        [
            ("publication_late", late),
            ("publication_unconfirmed", doubtful),
            ("account_stopped", None),
        ],
        key=str,
    )
    assert all(a["account_id"] == "insta" and a["detail"] for a in data["alerts"])


def test_what_is_to_be_measured_is_told_and_is_not_red(
    machine: Machine, video: bytes, surroundings: Callable[[datetime], None]
) -> None:
    video_id = add(machine, video, "una", 0)
    published = {
        "status": "published",
        "post_id": "17900",
        "url": "https://www.instagram.com/reel/AAAAbbbb111/",
        "published_at": (datetime.now(NOON.tzinfo) - timedelta(days=2)).isoformat(),
        "imported": True,
    }
    change(machine, "una", "uno", **published)

    data = status(machine)

    assert data["alerts"] == []
    [due] = data["accounts"][0]["measurements"]
    assert (due["video_id"], due["window_day"]) == (video_id, 2)


def test_only_what_is_of_the_project_is_told(machine: Machine, video: bytes) -> None:
    mine = add(machine, video, "una", -1)
    add(machine, video + b"\0", "otra", -2, "dos")

    data = status(machine)

    assert codes(data) == [("publication_late", mine)]
    assert [i["video_id"] for i in data["accounts"][0]["queue"]] == [mine]


@pytest.mark.parametrize("what", ["store", "project"])
def test_a_pause_is_in_red(machine: Machine, video: bytes, what: str) -> None:
    add(machine, video, "una", 3)
    if what == "store":
        (machine.store / "PAUSE").touch()
    else:
        machine.ok("project", "pause", "uno")

    assert codes(status(machine)) == [(f"{what}_paused", None)]


def test_what_cannot_be_read_is_in_red_and_the_rest_is_told(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", 3)
    machine.ok(*permissions.BUDGET, "--source", "m", "--daily", "10", "--monthly", "50")
    path = schedules.path_in(machine, "uno", "una")
    path.write_text("{")

    data = status(machine)

    [account] = data["accounts"]
    assert account["queue"] is None
    assert {a["code"] for a in data["alerts"]} == {"unreadable"}
    assert any(a["detail"].startswith("cola: ") for a in data["alerts"])
    assert data["spend"] is not None


def test_a_doubt_in_the_ledger_is_in_red(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", 3)
    folder = machine.folder("uno") / "spend"
    folder.mkdir(exist_ok=True)
    (folder / "202701-nube.jsonl").write_text("roto\n")

    assert codes(status(machine)) == [("spend_unreliable", None)]


def test_a_refused_one_and_a_copy_are_in_red(machine: Machine, video: bytes) -> None:
    refused = add(machine, video, "una", 1)
    copied = add(machine, video + b"\0", "otra", 2)
    change(machine, "una", "uno", status="failed")
    path = schedules.path_in(machine, "uno", "otra")
    path.with_name("insta.conflicto.json").write_bytes(path.read_bytes())

    data = status(machine)

    assert codes(data) == [("publication_failed", refused), ("publication_copy", copied)]
    [account] = data["accounts"]
    assert [i["video_id"] for i in account["failed"]] == [refused]
    assert [i["video_id"] for i in account["copies"]] == [copied]


def test_what_cannot_be_measured_is_in_red(machine: Machine, video: bytes) -> None:
    video_id = add(machine, video, "una", 0)
    then = (datetime.now(NOON.tzinfo) - timedelta(days=2)).isoformat()
    published = {"status": "published", "published_at": then, "imported": True}
    change(machine, "una", "uno", **published, post_id=None, url=None)

    assert codes(status(machine)) == [("publication_unmeasurable", video_id)]


def test_only_the_broken_measurements_of_the_project_are_told(
    machine: Machine, video: bytes
) -> None:
    mine = add(machine, video, "una", 0)
    add(machine, video + b"\0", "ajeno", 0, "dos")
    then = (datetime.now(NOON.tzinfo) - timedelta(days=2)).isoformat()
    for slug, project_id, post_id in (("una", "uno", "17900"), ("ajeno", "dos", "17901")):
        published = {"status": "published", "published_at": then, "post_id": post_id}
        change(machine, slug, project_id, **published, url=None, imported=True)
        folder = schedules.path_in(machine, project_id, slug).parent.parent / "metrics"
        folder.mkdir(exist_ok=True)
        (folder / "insta.jsonl").write_text("roto\n")

    data = status(machine)

    assert codes(data) == [("unreadable", mine)]
    [account] = data["accounts"]
    assert [f["video_id"] for f in account["measurements_failed"]] == [mine]
    assert account["measurements"] is not None


def test_a_broken_file_of_its_own_is_named(machine: Machine, video: bytes) -> None:
    add(machine, video, "mis-projects", 3)
    schedules.path_in(machine, "uno", "mis-projects").write_text("{")

    assert "mis-projects" in status(machine)["alerts"][0]["detail"]


def test_a_broken_file_of_another_project_is_not_named(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", 3)
    add(machine, video + b"\0", "ajeno", 2, "dos")
    schedules.path_in(machine, "dos", "ajeno").write_text("{")

    data = status(machine)

    assert codes(data)[0] == ("unreadable", None)
    assert "ajeno" not in str(data) and "dos/" not in str(data)


def test_both_pauses_are_told_also_without_the_ledger(machine: Machine, video: bytes) -> None:
    add(machine, video, "una", 3)
    machine.ok("project", "pause", "uno")
    (machine.store / "PAUSE").touch()
    folder = machine.folder("uno") / "spend"
    folder.mkdir(exist_ok=True)
    (folder / "202701-nube.jsonl").mkdir()

    found = [code for code, _ in codes(status(machine))]

    assert found[:2] == ["store_paused", "project_paused"]


def test_a_project_that_does_not_exist(machine: Machine) -> None:
    machine.ok("project", "create", "uno", "--kind", "generated")
    exit_code, document = machine.run("status", "--project", "nadie")

    assert (exit_code, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")


def test_a_person_reads_it(
    machine: Machine, video: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    add(machine, video, "una", -1)
    capsys.readouterr()

    assert execute(create_app(), ["status", "--project", "uno", "--human"]) == 0

    text = capsys.readouterr().out
    assert "EN ROJO  insta pub_" in text
    assert "insta (encendida): 1 en cola, 0 sin confirmar, 0 por medir." in text
