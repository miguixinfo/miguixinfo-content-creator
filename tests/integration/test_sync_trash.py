"""E06-REQ-11, INV-4, INV-12 and INV-13: `mcc sync cleanup --video`, with a folder as the cloud.

The command runs in this process so that its clock can be fixed; the fake rclone notes every
call and keeps apart what it was told to send to the trash.
"""

import hashlib
import json
import os
import signal
import subprocess
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.shared.api import WarningInfo
from mcc.storage import wiring as storage
from mcc.storage.application.push import Run
from mcc.workspace.api import ProjectChange
from mcc.workspace.wiring import note_change, store_lock
from tests.integration.test_project import snapshot, store
from tests.integration.test_sync_cleanup import Machine, machine
from tests.integration.test_sync_push import gone, hook, linux
from tests.integration.test_sync_status import KEY, REMOTE, codes
from tests.support.cli import MCC

__all__ = ["machine", "store"]

SOURCE = "msg-77"
CLEANUP = ("sync", "cleanup", "--project", "viajes")
ALLOWED = {"listremotes", "lsjson", "cat", "copyto", "deletefile"}


@pytest.fixture(autouse=True)
def local_machine(machine: Machine) -> None:
    machine.monkeypatch.setenv("MCC_HOST_ROLE", "local")
    machine.cloud.extra["MCC_HOST_ROLE"] = "local"


def render(slug: str, name: str = "v001.mp4") -> str:
    return f"videos/20261101-{slug}/renders/{name}"


def three(machine: Machine) -> list[str]:
    ids = [machine.video(slug, 40) for slug in ("uno", "dos", "tres")]
    machine.settle()
    return ids


def options(videos: list[str]) -> list[str]:
    return [word for video in videos for word in ("--video", video)]


def plan(machine: Machine, videos: list[str]) -> dict[str, Any]:
    exit_code, document = machine.order(*CLEANUP, *options(videos))
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]["plan"]
    return data


def confirmed(videos: list[str], plan_id: str, *more: str) -> list[str]:
    return [*CLEANUP, *options(videos), "--execute", "--plan", plan_id, "--source", SOURCE, *more]


def execute(machine: Machine, videos: list[str], plan_id: str) -> tuple[int, dict[str, Any]]:
    return machine.order(*confirmed(videos, plan_id))


def root(machine: Machine) -> Path:
    return machine.cloud.fake.root / "contenido" / "projects" / "viajes"


def local(machine: Machine) -> Path:
    return machine.cloud.store / "projects" / "viajes"


def renders(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.glob("videos/*/renders/*"))
    }


def trashed(machine: Machine) -> list[str]:
    folder = machine.cloud.fake.trash / "contenido" / "projects" / "viajes"
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def deletes(machine: Machine) -> list[list[str]]:
    return [call for call in machine.cloud.fake.calls() if call[0] == "deletefile"]


def events(machine: Machine, *kinds: str) -> list[dict[str, Any]]:
    logs = sorted((local(machine) / "events").glob("*.jsonl"))
    found = [json.loads(line) for log in logs for line in log.read_text("utf-8").splitlines()]
    return [e for e in found if e["type"] in kinds]


def nothing_taken(machine: Machine, before: dict[str, str]) -> None:
    assert deletes(machine) == [] and trashed(machine) == []
    assert renders(root(machine)) == before


def test_the_plan_is_the_exact_list_and_only_reads(machine: Machine) -> None:
    ids = three(machine)
    before = snapshot(machine.cloud.fake.root), snapshot(local(machine))
    calls = len(machine.cloud.fake.calls())

    exit_code, document = machine.order(*CLEANUP, *options(ids[:2]))

    assert exit_code == 0, document
    data = document["data"]
    hashes = renders(local(machine))
    assert data["plan"]["files"] == [
        {
            "path": render(slug),
            "video_id": video,
            "size_bytes": len(f"the render of {slug}"),
            "sha256": hashes[render(slug)],
        }
        for slug, video in (("dos", ids[1]), ("uno", ids[0]))
    ]
    assert data["plan"]["plan_id"].startswith("plan_")
    assert f"--execute --plan {data['plan']['plan_id']} --source" in data["confirm"]
    assert (data["changed"], data["removed"], data["space_freed"]) == (False, [], False)
    assert "papelera" in data["notes"][0] and "una sola copia" in data["notes"][1]
    assert data["restore"].startswith("mcc sync restore --project viajes --video ")
    assert "CLOUD_SPACE_NOT_FREED" in codes(document)
    assert (snapshot(machine.cloud.fake.root), snapshot(local(machine))) == before
    used = {call[0] for call in machine.cloud.fake.calls()[calls:]}
    assert used <= {"listremotes", "lsjson", "cat"}
    # The same list has the same name, another one does not.
    assert plan(machine, ids[1::-1])["plan_id"] == data["plan"]["plan_id"]
    assert plan(machine, ids)["plan_id"] != data["plan"]["plan_id"]


def test_two_of_three_go_to_the_trash_and_the_local_copy_stays(machine: Machine) -> None:
    ids = three(machine)
    here, there = renders(local(machine)), renders(root(machine))
    assert here == there
    calls = len(machine.cloud.fake.calls())

    exit_code, document = execute(machine, ids[:2], plan(machine, ids[:2])["plan_id"])

    assert exit_code == 0, document
    data = document["data"]
    assert data["removed"] == [render("dos"), render("uno")] and data["pending"] == []
    assert data["changed"] is True and data["space_freed"] is False
    assert renders(local(machine)) == here
    assert renders(root(machine)) == {render("tres"): there[render("tres")]}
    assert trashed(machine) == data["removed"]
    # Every order that rclone got: nothing that deletes for good, syncs or moves.
    orders = machine.cloud.fake.calls()[calls:]
    assert {call[0] for call in orders} <= ALLOWED
    assert not any("--drive-use-trash=false" in call for call in orders)
    assert deletes(machine) == [
        [
            "deletefile",
            "--ask-password=false",
            "--retries=1",
            "--drive-skip-gdocs",
            "--drive-skip-shortcuts",
            "--drive-use-trash=true",
            "--",
            f"{REMOTE}/projects/viajes/{path}",
        ]
        for path in data["removed"]
    ]
    gone = events(machine, "sync.cloud_cleaned")
    assert [(e["subject_id"], e["to"], e["remote"], e["source"], e["actor"]) for e in gone] == [
        (path, here[path], REMOTE, SOURCE, "owner") for path in data["removed"]
    ]
    assert [e["from"] for e in gone] == [ids[1], ids[0]]
    noted = events(machine, "sync.cloud_cleanup_started")
    assert [e["subject_id"] for e in noted] == data["removed"]
    for before_it, after_it in zip(noted, gone, strict=True):
        assert datetime.fromisoformat(before_it["at"]) < datetime.fromisoformat(after_it["at"])
    # The history that says so was in the cloud before anything was taken out.
    names = [call[0] for call in orders]
    assert names.index("copyto") < names.index("deletefile")
    status = machine.cloud.data()
    assert status["summary"]["differences"]["cloud_cleaned"]["files"] == 2
    exit_code, document = machine.order("sync", "push", "--project", "viajes", "--execute")
    assert exit_code == 0, document
    assert renders(root(machine)) == {render("tres"): there[render("tres")]}


def test_restore_brings_back_the_same_files(machine: Machine) -> None:
    ids = three(machine)
    there = renders(root(machine))
    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0
    assert renders(root(machine)) == {}

    exit_code, document = machine.order(
        "sync", "restore", "--project", "viajes", *options(ids), "--execute", "--source", "msg-9"
    )

    assert exit_code == 0, document
    assert renders(root(machine)) == there
    assert "cloud_cleaned" not in machine.cloud.data()


def test_it_says_later_than_the_last_event_also_with_a_clock_behind(machine: Machine) -> None:
    ids = three(machine)[:1]
    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0
    order = ("sync", "restore", "--project", "viajes", *options(ids), "--execute")
    assert machine.order(*order, "--source", "msg-9")[0] == 0
    # A restore dated far ahead by another machine.
    [restored] = events(machine, "sync.cloud_restored")
    ahead = restored | {"at": "2099-01-01T00:00:00+00:00", "event_id": "evt_" + "9" * 26}
    with (local(machine) / "events" / "20990101-mac-b.jsonl").open("w") as log:
        log.write(json.dumps(ahead) + "\n")

    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0

    ahead_of = datetime.fromisoformat(ahead["at"])
    last_noted = events(machine, "sync.cloud_cleanup_started")
    moments = sorted(datetime.fromisoformat(e["at"]) for e in last_noted)
    assert moments[-1] > ahead_of
    assert machine.cloud.data()["summary"]["differences"]["cloud_cleaned"]["files"] == 1


@pytest.mark.parametrize(
    ("drop", "exit_code", "code"),
    [
        (("--video",), 2, "USAGE_ERROR"),
        (("--plan",), 2, "USAGE_ERROR"),
        (("--source",), 6, "AUTHORIZATION_REQUIRED"),
    ],
)
def test_without_the_list_the_plan_or_the_message_nothing_goes(
    machine: Machine, drop: tuple[str, ...], exit_code: int, code: str
) -> None:
    ids = three(machine)[:1]
    before = renders(root(machine))
    words = confirmed(ids, plan(machine, ids)["plan_id"])
    at = words.index(drop[0])
    del words[at : at + 2]

    found, document = machine.order(*words)

    assert (found, document["error"]["code"]) == (exit_code, code), document
    nothing_taken(machine, before)


def test_neither_a_standing_authorization_nor_a_schedule_confirms(machine: Machine) -> None:
    ids = three(machine)[:1]
    account = (
        *("account", "create", "insta", "--platform", "instagram", "--handle", "@viajes"),
        *("--timezone", "Europe/Madrid", "--credential-ref", "INSTAGRAM_MAIN"),
    )
    for order in (
        account,
        ("project", "add-account", "viajes", "insta"),
        ("project", "authorize", "viajes", "insta", "--mode", "standing", "--source", "msg-1"),
    ):
        path = machine.cloud.store / "accounts" / "insta" / "account.yaml"
        if order[1] == "authorize":
            content = yaml.safe_load(path.read_text("utf-8"))
            content["publishing"]["enabled"] = True
            path.write_text(yaml.safe_dump(content), "utf-8")
        exit_code, document = machine.order(*order)
        assert exit_code == 0, document
    machine.settle()
    before = renders(root(machine))
    words = confirmed(ids, plan(machine, ids)["plan_id"])

    exit_code, document = machine.order(*words, "--actor", "schedule")

    assert (exit_code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED"), document
    at = words.index("--source")
    del words[at : at + 2]
    exit_code, document = machine.order(*words)
    assert (exit_code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED"), document
    nothing_taken(machine, before)


@pytest.mark.parametrize("words", [("--limit", "1"), ("--cursor", "1")])
def test_the_list_to_confirm_is_not_paged(machine: Machine, words: tuple[str, str]) -> None:
    ids = three(machine)

    exit_code, document = machine.order(*CLEANUP, *options(ids), *words)

    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR"), document


@pytest.mark.parametrize(
    "change", ["local_changed", "local_deleted", "local_damaged", "cloud_changed", "scheduled"]
)
def test_what_changed_since_the_plan_stops_it(machine: Machine, change: str) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    here, there = local(machine) / render("dos"), root(machine) / render("dos")
    if change == "local_changed":
        here.write_bytes(b"another render")
    elif change == "local_deleted":
        here.unlink()
    elif change == "local_damaged":
        here.write_bytes(here.read_bytes()[:-1] + b"?")
    elif change == "cloud_changed":
        there.write_bytes(b"another render")
    else:
        machine.publish(
            "videos/20261101-dos", ids[1], "otra", 1, "the render of dos", {"status": "scheduled"}
        )
    before = renders(root(machine))

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "CLEANUP_NOT_ALLOWED"), document
    assert [v["video_id"] for v in document["error"]["details"]["videos"]] == [ids[1]]
    nothing_taken(machine, before)


def test_a_list_that_is_another_one_now_stops_it(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    # A proxy that appears on both sides: still recommended, but not what was seen.
    machine.both("videos/20261101-uno/renders/v001-proxy.mp4", "the proxy")
    before = renders(root(machine))

    for wrong in (plan_id, "plan_" + "0" * 32):
        exit_code, document = execute(machine, ids, wrong)
        assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT"), document
        assert document["data"]["removed"] == []
    nothing_taken(machine, before)


def test_the_local_copy_is_checked_just_before_each_file(machine: Machine) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    # It changes while the first one is being taken out.
    hook(machine.cloud, "deletefile", "dos", write={str(local(machine) / render("uno")): "x"})

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "RENDER_CHANGED"), document
    data = document["data"]
    assert data["removed"] == trashed(machine) == [render("dos")]
    assert data["pending"] == [{"path": render("uno"), "reason": "changed_local"}]
    assert (root(machine) / render("uno")).is_file()
    assert [e["subject_id"] for e in events(machine, "sync.cloud_cleaned")] == [render("dos")]


def test_the_cloud_is_listed_again_just_before_each_file(machine: Machine) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    hook(machine.cloud, "deletefile", "dos", write={str(root(machine) / render("uno")): "x"})

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT"), document
    assert trashed(machine) == [render("dos")] and len(deletes(machine)) == 1


def test_a_video_scheduled_while_it_runs_stops_it(machine: Machine) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    note = local(machine) / "videos/20261101-uno/publications/canal.json"
    scheduled = json.loads(note.read_text("utf-8")) | {"status": "scheduled"}
    hook(machine.cloud, "deletefile", "dos", write={str(note): json.dumps(scheduled)})

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT"), document
    assert trashed(machine) == [render("dos")] and len(deletes(machine)) == 1


def test_the_trash_is_asked_for_whatever_the_configuration_says(machine: Machine) -> None:
    ids = three(machine)[:1]
    machine.cloud.fake.configure(use_trash=False)

    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0

    assert trashed(machine) == [render("uno")]
    assert all("--drive-use-trash=true" in call for call in deletes(machine))


def test_a_remote_that_is_not_of_drive_has_no_trash_to_trust(machine: Machine) -> None:
    ids = three(machine)[:1]
    before = renders(root(machine))
    words = confirmed(ids, plan(machine, ids)["plan_id"])
    machine.cloud.fake.configure(
        remotes={"mccdrive": {"type": "s3", "root": str(machine.cloud.fake.root)}}
    )

    exit_code, document = machine.order(*words)

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID"), document
    nothing_taken(machine, before)


@pytest.mark.parametrize("role", ["cloud", None])
def test_only_from_a_machine_declared_local(machine: Machine, role: str | None) -> None:
    ids = three(machine)[:1]
    before = renders(root(machine))
    words = confirmed(ids, plan(machine, ids)["plan_id"])
    machine.monkeypatch.delenv("MCC_HOST_ROLE")
    if role:
        machine.monkeypatch.setenv("MCC_HOST_ROLE", role)

    exit_code, document = machine.order(*words)

    assert (exit_code, document["error"]["code"]) == (7, "LOCAL_ONLY"), document
    nothing_taken(machine, before)
    exit_code, document = machine.order(*CLEANUP, *options(ids))
    assert exit_code == 0 and "LOCAL_ONLY" in codes(document), document


def test_the_config_file_declares_the_machine_too(machine: Machine) -> None:
    ids = three(machine)[:1]
    machine.monkeypatch.delenv("MCC_HOST_ROLE")
    config = machine.cloud.home / ".config" / "mcc" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('host_role = "local"\n', "utf-8")

    exit_code, document = execute(machine, ids, plan(machine, ids)["plan_id"])

    assert exit_code == 0, document
    assert trashed(machine) == [render("uno")]


def test_if_the_history_cannot_go_up_nothing_is_taken_out(machine: Machine) -> None:
    ids = three(machine)[:1]
    before = renders(root(machine))
    plan_id = plan(machine, ids)["plan_id"]
    machine.cloud.fake.configure(fail={"upload": {"match": "events/", "code": 1}})

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE"), document
    nothing_taken(machine, before)
    machine.cloud.fake.configure(fail={})
    # What was noted has no effect: the file is there, and the list is the same.
    assert "cloud_cleaned" not in machine.cloud.data()
    assert plan(machine, ids)["plan_id"] == plan_id


def test_killed_after_the_mark_the_file_is_as_it_was(machine: Machine) -> None:
    ids = three(machine)[:1]
    before = renders(root(machine))
    plan_id = plan(machine, ids)["plan_id"]
    hook(machine.cloud, "deletefile", "uno", kill=True)

    machine.cloud.mcc(*confirmed(ids, plan_id))

    assert events(machine, "sync.cloud_cleanup_started") and not events(
        machine, "sync.cloud_cleaned"
    )
    assert renders(root(machine)) == before and trashed(machine) == []
    assert "cloud_cleaned" not in machine.cloud.data()
    exit_code, document = execute(machine, ids, plan(machine, ids)["plan_id"])
    assert exit_code == 0, document
    assert trashed(machine) == [render("uno")]


@pytest.mark.parametrize("cut", ["error", "killed_after"])
def test_cut_after_one_of_three_the_new_plan_has_the_rest(machine: Machine, cut: str) -> None:
    ids = three(machine)
    plan_id = plan(machine, ids)["plan_id"]
    if cut == "error":
        machine.cloud.fake.configure(fail={"deletefile": {"match": "tres", "code": 1}})
        exit_code, document = execute(machine, ids, plan_id)
        assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE"), document
        assert document["data"]["removed"] == [render("dos")]
        assert document["data"]["pending"] == [
            {"path": render("tres"), "reason": "still_in_cloud"},
            {"path": render("uno"), "reason": "not_attempted"},
        ]
        machine.cloud.fake.configure(fail={})
    else:
        # Gone, and killed before it is noted: the event written before holds it.
        machine.cloud.fake.configure(kill_after="dos/renders")
        machine.cloud.mcc(*confirmed(ids, plan_id))
        machine.cloud.fake.configure(kill_after=None)
        assert not events(machine, "sync.cloud_cleaned")
    assert trashed(machine) == [render("dos")]
    assert machine.cloud.data()["summary"]["differences"]["cloud_cleaned"]["files"] == 1

    # The old list is not the one that there is.
    exit_code, document = execute(machine, ids, plan_id)
    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT"), document
    rest = plan(machine, ids)
    assert [f["path"] for f in rest["files"]] == [render("tres"), render("uno")]
    assert rest["already_cleaned"] == [ids[1]]
    exit_code, document = execute(machine, ids, rest["plan_id"])
    assert exit_code == 0, document
    assert trashed(machine) == [render("dos"), render("tres"), render("uno")]
    # Once more: nothing left, nothing asked of the cloud but to look.
    empty = plan(machine, ids)
    calls = len(deletes(machine))
    assert empty["files"] == [] and execute(machine, ids, empty["plan_id"])[0] == 0
    assert len(deletes(machine)) == calls


@pytest.mark.parametrize(
    ("fake", "gone", "exit_code", "code"),
    [
        # An error after it did go: the listing says so.
        ({"fail_after": {"match": "uno", "code": 1}}, True, 0, None),
        # It says that it went and it is still there.
        ({"keeps": True}, False, 8, "SYNC_VERIFY_FAILED"),
        # An error, and still there.
        ({"fail": {"deletefile": {"code": 4}}}, False, 8, "PROVIDER_UNAVAILABLE"),
    ],
)
def test_only_the_listing_says_that_it_is_gone(
    machine: Machine, fake: dict[str, Any], gone: bool, exit_code: int, code: str | None
) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    machine.cloud.fake.configure(**fake)

    found, document = execute(machine, ids, plan_id)

    assert found == exit_code, document
    assert (document.get("error") or {}).get("code") == code
    assert bool(events(machine, "sync.cloud_cleaned")) is gone
    assert document["data"]["removed"] == ([render("uno")] if gone else [])


def test_code_4_means_that_it_is_looked_at_again(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    # Someone takes it out between the last look and the order: rclone says it is not there.
    hook(machine.cloud, "deletefile", "uno", remove=[str(root(machine) / render("uno"))])

    exit_code, document = execute(machine, ids, plan_id)

    assert exit_code == 0, document
    assert document["data"]["removed"] == [render("uno")]


def test_a_name_that_the_cloud_repeats_after_the_plan_stops_it(machine: Machine) -> None:
    ids = three(machine)
    before = renders(root(machine))
    plan_id = plan(machine, ids[:1])["plan_id"]
    # Of another video of the project than the one asked for.
    machine.cloud.fake.configure(twice=[render("dos")])

    exit_code, document = execute(machine, ids[:1], plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "CLEANUP_NOT_ALLOWED"), document
    [refused] = document["error"]["details"]["videos"]
    assert "cloud_duplicate" in refused["reasons"]
    nothing_taken(machine, before)


def test_a_video_of_another_project_is_not_touched(machine: Machine) -> None:
    three(machine)
    exit_code, document = machine.order("project", "create", "cocina", "--kind", "generated")
    assert exit_code == 0, document
    exit_code, document = machine.order("video", "create", "otro", "--project", "cocina")
    assert exit_code == 0, document
    other = document["data"]["video"]["id"]
    before = renders(root(machine)), snapshot(machine.cloud.store / "projects" / "cocina")

    exit_code, document = execute(machine, [other], "plan_" + "0" * 32)

    assert (exit_code, document["error"]["code"]) == (4, "VIDEO_NOT_FOUND"), document
    nothing_taken(machine, before[0])
    assert snapshot(machine.cloud.store / "projects" / "cocina") == before[1]


def test_a_video_that_is_not_recommended_is_not_in_any_list(machine: Machine) -> None:
    recent = machine.video("reciente", 3)
    machine.settle()

    exit_code, document = machine.order(*CLEANUP, "--video", recent)

    assert (exit_code, document["error"]["code"]) == (5, "CLEANUP_NOT_ALLOWED"), document
    assert document["error"]["details"]["videos"] == [
        {"video_id": recent, "reasons": ["too_recent"]}
    ]


def test_an_rclone_error_says_no_key(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    machine.cloud.fake.configure(
        fail={"deletefile": {"code": 1, "stderr": "boom " + KEY}}, leak=True
    )

    exit_code, document = execute(machine, ids, plan_id)

    assert exit_code == 8, document
    assert KEY not in json.dumps(document)


def test_a_source_with_a_key_is_refused_and_not_repeated(machine: Machine) -> None:
    ids = three(machine)[:1]

    exit_code, document = machine.order(*CLEANUP, *options(ids), "--source", KEY)

    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR"), document
    assert KEY not in json.dumps(document)


def test_in_words_for_a_person(machine: Machine) -> None:
    ids = three(machine)[:1]
    machine.cloud.extra["MCC_HOST_ROLE"] = "local"

    text = machine.cloud.mcc(*CLEANUP, *options(ids), "--human").stdout

    assert render("uno") in text
    assert "no se libera" in text and "una sola copia" in text and "sync restore" in text


def refused_whole(
    machine: Machine, ids: list[str], plan_id: str, exit_code: int, code: str
) -> dict[str, Any]:
    """Confirmed, and refused without a single `deletefile`."""
    found, document = execute(machine, ids, plan_id)
    assert (found, document["error"]["code"]) == (exit_code, code), document
    assert deletes(machine) == [] and trashed(machine) == []
    return document


def test_a_mark_that_could_not_stand_takes_nothing_out(machine: Machine) -> None:
    ids = three(machine)[:1]
    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0
    order = ("sync", "restore", "--project", "viajes", *options(ids), "--execute")
    assert machine.order(*order, "--source", "msg-9")[0] == 0
    # The last moment that counts: nothing said after it does.
    [restored] = events(machine, "sync.cloud_restored")
    last = restored | {"at": "9999-12-30T23:59:59.999999+00:00", "event_id": "evt_" + "9" * 26}
    with (local(machine) / "events" / "99991230-mac-b.jsonl").open("w") as log:
        log.write(json.dumps(last) + "\n")
    before = renders(root(machine))
    called = len(deletes(machine))

    exit_code, document = execute(machine, ids, plan(machine, ids)["plan_id"])

    assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED"), document
    assert len(deletes(machine)) == called and renders(root(machine)) == before
    assert document["data"]["removed"] == [] and render("uno") in before


def at_the_second_look(machine: Machine, **what: Any) -> None:
    """When the project is listed again, after the events are noted."""
    hook(machine.cloud, "lsjson", "projects/viajes", skip=1, **what)


def test_a_name_repeated_between_the_two_looks_stops_it(machine: Machine) -> None:
    ids = three(machine)
    plan_id = plan(machine, ids[:1])["plan_id"]
    # Of another video of the project than the one asked for.
    at_the_second_look(machine, configure={"twice": [render("dos")]})

    refused_whole(machine, ids[:1], plan_id, 5, "CLEANUP_NOT_ALLOWED")


def test_a_publication_that_arrives_between_the_two_looks_stops_it(machine: Machine) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    folder = "videos/20261101-uno/publications"
    note = json.loads((local(machine) / folder / "canal.json").read_text("utf-8"))
    note |= {"account_id": "otra", "status": "scheduled"}
    there = root(machine) / folder / "otra.json"
    at_the_second_look(machine, write={str(there): json.dumps(note)})

    refused_whole(machine, ids, plan_id, 5, "CLEANUP_NOT_ALLOWED")

    assert there.is_file()


def test_a_history_that_arrives_wrong_takes_nothing_out(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    machine.cloud.fake.configure(corrupt="events/")

    document = refused_whole(machine, ids, plan_id, 8, "SYNC_VERIFY_FAILED")

    # Nothing left the cloud, but the history here did change.
    assert document["data"]["changed"] is True


@pytest.mark.parametrize("reason", ["changed_local", "verify_failed"])
def test_a_history_that_does_not_go_up_takes_nothing_out(machine: Machine, reason: str) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    machine.monkeypatch.setattr(Run, "upload", lambda *_: reason)

    refused_whole(machine, ids, plan_id, 8, "SYNC_VERIFY_FAILED")


def losing(machine: Machine, kind: str) -> None:
    """The history cannot be written for that type of event."""

    def note(project_id: str, change: ProjectChange) -> tuple[WarningInfo, ...]:
        if change.type == kind:
            return (WarningInfo("EVENT_NOT_RECORDED", "No."),)
        return note_change(project_id, change)

    machine.monkeypatch.setattr(storage, "note_change", note)


def test_if_it_cannot_be_noted_before_nothing_is_taken_out(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    losing(machine, "sync.cloud_cleanup_started")

    document = refused_whole(machine, ids, plan_id, 3, "CONTENT_ROOT_NOT_WRITABLE")

    assert document["data"]["changed"] is False


@pytest.mark.parametrize("videos", [1, 2])
def test_what_could_not_be_noted_as_gone_is_noted_the_next_time(
    machine: Machine, videos: int
) -> None:
    ids = three(machine)[:videos]
    plan_id = plan(machine, ids)["plan_id"]
    losing(machine, "sync.cloud_cleaned")

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE"), document
    first = [render("dos" if videos == 2 else "uno")]
    assert document["data"]["removed"] == first == trashed(machine)
    assert events(machine, "sync.cloud_cleaned") == []
    machine.monkeypatch.setattr(storage, "note_change", note_change)
    rest = plan(machine, ids)
    assert events(machine, "sync.cloud_cleaned") == [], "a plan writes nothing"

    assert execute(machine, ids, rest["plan_id"])[0] == 0

    noted = [e["subject_id"] for e in events(machine, "sync.cloud_cleaned")]
    assert sorted(noted) == sorted({render("uno"), *first})
    assert len(deletes(machine)) == videos
    # And only once.
    assert execute(machine, ids, plan(machine, ids)["plan_id"])[0] == 0
    assert len(events(machine, "sync.cloud_cleaned")) == videos


def test_a_name_repeated_just_before_the_file_stops_it(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    # The listing of that folder alone, the one before `deletefile`.
    hook(machine.cloud, "lsjson", "uno/renders", configure={"twice": ["v001.mp4"]})

    document = refused_whole(machine, ids, plan_id, 5, "REVISION_CONFLICT")

    assert document["data"]["pending"] == [{"path": render("uno"), "reason": "changed_remote"}]


@linux
def test_while_what_is_left_of_a_killed_cleanup_runs(machine: Machine, tmp_path: Path) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    told = tmp_path / "pids"
    hook(machine.cloud, "deletefile", "uno", hang=str(told), helper=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MCC_", "XDG_"))}
    env |= {"HOME": str(machine.cloud.home), "PATH": machine.cloud.path, "MCC_HOST_ROLE": "local"}
    env |= {"MCC_CONTENT_ROOT": str(machine.cloud.store)}
    process = subprocess.Popen(
        [MCC, *confirmed(ids, plan_id)],
        cwd=machine.cloud.home,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while not told.exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        process.send_signal(signal.SIGKILL)
        process.wait(30)
    finally:
        process.kill()
    pids = json.loads(told.read_text())
    called = len(deletes(machine))
    try:
        exit_code, document = execute(machine, ids, plan_id)

        assert (exit_code, document["error"]["code"]) == (5, "WRITE_LOCKED"), document
        assert len(deletes(machine)) == called
    finally:
        for pid in pids:
            with suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
    assert gone(pids[1])


def test_while_an_order_works_on_the_video(machine: Machine) -> None:
    ids = three(machine)[:1]
    plan_id = plan(machine, ids)["plan_id"]
    machine.monkeypatch.setattr(storage, "_PUSH_TURN_S", 0.1)

    with store_lock("viajes", f"video/{ids[0]}", timeout=0.1):
        refused_whole(machine, ids, plan_id, 5, "WRITE_LOCKED")


@pytest.mark.parametrize("then", ["removed", "rewritten", "removed_and_not_listed"])
def test_a_local_copy_lost_while_its_file_goes_stops_it(machine: Machine, then: str) -> None:
    ids = three(machine)[:2]
    plan_id = plan(machine, ids)["plan_id"]
    copy = local(machine) / render("dos")
    what: dict[str, Any] = {"remove": [str(copy)]}
    if then == "rewritten":
        what = {"write": {str(copy): "x"}}
    elif then == "removed_and_not_listed":
        what["configure"] = {"fail": {"lsjson": {"match": "dos/renders", "code": 1}}}
    hook(machine.cloud, "deletefile", "dos", **what)

    exit_code, document = execute(machine, ids, plan_id)

    assert (exit_code, document["error"]["code"]) == (5, "RENDER_CHANGED"), document
    error = document["error"]
    assert error["retryable"] is False
    assert "papelera" in error["message"] and render("dos") in error["message"]
    assert "web de Drive" in error["hint"] and "vacíe" in error["hint"]
    assert trashed(machine) == [render("dos")] and len(deletes(machine)) == 1
    listed = then != "removed_and_not_listed"
    assert [e["subject_id"] for e in events(machine, "sync.cloud_cleaned")] == (
        [render("dos")] if listed else []
    )


@pytest.mark.parametrize("failure", ["plan", "video"])
def test_what_could_not_be_read_is_said_with_an_error_too(machine: Machine, failure: str) -> None:
    ids = three(machine)[:1]
    machine.both("videos/20261101-roto/video.json", "{")
    plan_id = plan(machine, ids)["plan_id"]
    if failure == "plan":
        plan_id = "plan_" + "0" * 32
    else:
        (local(machine) / render("uno")).unlink()
    machine.monkeypatch.setenv("RCLONE_CONFIG_MCCDRIVE_ENDPOINT", "x")
    exit_code, planned = machine.order(*CLEANUP, *options(ids))
    unread = set(codes(planned)) - {"CLOUD_SPACE_NOT_FREED", "RCLONE_VARIABLES_IGNORED"}

    exit_code, document = execute(machine, ids, plan_id)

    assert exit_code == 5, document
    said = {w["code"] for w in document["data"]["warnings"]}
    assert "RCLONE_VARIABLES_IGNORED" in said
    if failure == "plan":
        assert unread and unread <= said
