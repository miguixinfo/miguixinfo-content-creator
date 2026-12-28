"""E06-REQ-11.14, 11.15, INV-12 and INV-13: `mcc sync restore`, with a folder as the cloud.

No order writes the mark of a cleanup yet: the tests write its event.
"""

import json
from datetime import datetime
from typing import Any

import pytest

from tests.integration.test_project import create, snapshot, store
from tests.integration.test_sync_cloud_cleaned import (
    CONTENT,
    MANIFEST,
    RENDER,
    brought,
    mark,
    uploaded_and_cleaned,
    video,
    warned,
)
from tests.integration.test_sync_push import VIDEO, base, here, push, pushed, sha, there, uploads
from tests.integration.test_sync_status import KEY, REMOTE, Cloud, cloud, codes, write

__all__ = ["cloud", "store"]

SOURCE = "msg-42"
ORDER = ("sync", "restore", "--project", "viajes")


def video_id(machine: Cloud) -> str:
    content = json.loads(here(machine, f"{VIDEO}/{MANIFEST}").read_text("utf-8"))
    return str(content["id"])


def restore(machine: Cloud, *args: str, video: str | None = None) -> tuple[int, dict[str, Any]]:
    return machine.run(*ORDER, "--video", video or video_id(machine), *args)


def done(machine: Cloud) -> tuple[int, dict[str, Any]]:
    return restore(machine, "--execute", "--source", SOURCE)


def events(machine: Cloud, kind: str = "sync.cloud_restored") -> list[dict[str, Any]]:
    logs = (machine.store / "projects" / "viajes" / "events").glob("*.jsonl")
    lines = [line for log in logs for line in log.read_text("utf-8").splitlines()]
    return [event for line in lines if (event := json.loads(line))["type"] == kind]


def refused(machine: Cloud, exit_code: int, code: str) -> dict[str, Any]:
    """Refused with and without `--execute`: nothing is sent, noted or changed."""
    before = snapshot(machine.fake.root), snapshot(machine.store / "projects")
    sent = uploads(machine)
    documents = [restore(machine), done(machine)]
    for found, document in documents:
        assert (found, document["error"]["code"]) == (exit_code, code), document
    assert uploads(machine) == sent
    assert (snapshot(machine.fake.root), snapshot(machine.store / "projects")) == before
    return documents[1][1]


def test_the_plan_only_reads(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    before = snapshot(cloud.fake.root), snapshot(cloud.store)
    calls = len(cloud.fake.calls())

    exit_code, document = restore(cloud)

    assert exit_code == 0, document
    data = document["data"]
    assert data["plan"] == {
        "files": [
            {
                "path": RENDER,
                "video_id": video_id(cloud),
                "action": "upload",
                "size_bytes": len(CONTENT),
            }
        ],
        "total_bytes": len(CONTENT),
    }
    assert (data["changed"], data["uploaded"], data["restored"]) == (False, [], [])
    assert (snapshot(cloud.fake.root), snapshot(cloud.store)) == before
    assert {call[0] for call in cloud.fake.calls()[calls:]} <= {"listremotes", "lsjson", "cat"}
    text = cloud.mcc(*ORDER, "--video", video_id(cloud), "--human").stdout
    assert RENDER in text


def test_it_goes_back_up_as_push_sends_it_and_the_mark_is_cancelled(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    calls = len(cloud.fake.calls())

    exit_code, document = done(cloud)

    assert exit_code == 0, document
    data = document["data"]
    assert data["uploaded"] == data["restored"] == [RENDER]
    assert data["changed"] is True and data["pending"] == []
    assert there(cloud, RENDER).read_bytes() == CONTENT == here(cloud, RENDER).read_bytes()
    assert base(cloud)["files"][RENDER]["sha256"] == sha(CONTENT)
    orders = cloud.fake.calls()[calls:]
    assert {call[0] for call in orders} <= {"listremotes", "lsjson", "cat", "copyto"}
    [copy] = [call for call in orders if call[0] == "copyto"]
    assert "--immutable" in copy
    assert any(a.startswith(f"--backup-dir={REMOTE}/_versions/") for a in copy)
    [event] = events(cloud)
    assert (event["subject_id"], event["from"], event["to"]) == (
        RENDER,
        video_id(cloud),
        sha(CONTENT),
    )
    assert (event["remote"], event["actor"], event["source"]) == (REMOTE, "owner", SOURCE)

    assert "cloud_cleaned" not in cloud.data()
    exit_code, document = push(cloud)
    assert exit_code == 0, document
    assert "cloud_cleaned" not in [i["change"] for i in document["data"]["not_pushed"]]
    assert "CLOUD_CLEANED_NOT_PUSHED" not in codes(document)
    assert cloud.data()["summary"]["differences"] == {}


def test_repeating_it_sends_and_notes_nothing_more(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    assert done(cloud)[0] == 0
    sent = uploads(cloud)

    exit_code, document = done(cloud)

    assert exit_code == 0, document
    assert document["data"]["plan"]["files"] == [] and document["data"]["changed"] is False
    assert uploads(cloud) == sent
    assert len(events(cloud)) == 1


def test_it_says_later_than_the_mark_also_with_a_clock_behind(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    # Ten years ahead of the clock of this machine.
    mark(cloud, RENDER, CONTENT, minutes=10 * 366 * 24 * 60)

    assert done(cloud)[0] == 0

    [event] = events(cloud)
    last = max(datetime.fromisoformat(e["at"]) for e in events(cloud, "sync.cloud_cleaned"))
    assert datetime.fromisoformat(event["at"]) > last
    assert "cloud_cleaned" not in cloud.data()


def test_what_the_cloud_already_has_is_not_sent_again(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    # Taken out of the trash by hand.
    write(there(cloud, RENDER), CONTENT)
    sent = uploads(cloud)

    exit_code, document = done(cloud)

    assert exit_code == 0, document
    data = document["data"]
    assert [f["action"] for f in data["plan"]["files"]] == ["unmark"]
    assert (data["uploaded"], data["restored"]) == ([], [RENDER])
    assert uploads(cloud) == sent
    assert len(events(cloud)) == 1


@pytest.mark.parametrize("cut", ["event", "verify"])
def test_cut_after_the_upload_it_is_completed_by_repeating(cloud: Cloud, cut: str) -> None:
    uploaded_and_cleaned(cloud)
    folder = cloud.store / "projects" / "viajes" / "events"
    identifier = video_id(cloud)
    if cut == "event":
        # Killed as soon as the file is in the cloud.
        cloud.fake.configure(kill_after="renders/v001.mp4")
        cloud.mcc(*ORDER, "--video", identifier, "--execute", "--source", SOURCE)
        cloud.fake.configure(kill_after=None)
    else:
        cloud.fake.configure(corrupt="renders/v001.mp4")
        exit_code, document = done(cloud)
        assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED")
        assert document["data"]["restored"] == []
        there(cloud, RENDER).write_bytes(CONTENT)
        cloud.fake.configure(corrupt=None)
    assert folder.is_dir() and events(cloud) == []
    assert there(cloud, RENDER).read_bytes() == CONTENT
    sent = uploads(cloud)

    exit_code, document = done(cloud)

    assert exit_code == 0, document
    assert document["data"]["restored"] == [RENDER]
    assert uploads(cloud) == sent
    assert len(events(cloud)) == 1


def test_a_failed_upload_notes_nothing_and_hides_the_token(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    cloud.fake.configure(fail={"upload": {"match": "v001.mp4", "stderr": KEY}})

    exit_code, document = done(cloud)

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")
    assert document["data"]["pending"] == [{"path": RENDER, "reason": "attempted_failed"}]
    assert events(cloud) == [] and KEY not in json.dumps(document)
    cloud.fake.configure(fail={})
    assert done(cloud)[1]["data"]["restored"] == [RENDER]


def test_an_event_that_cannot_be_written_is_a_failure(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    folder = cloud.store / "projects" / "viajes" / "events"
    modes = {p: p.stat().st_mode for p in (folder, *folder.iterdir())}
    for path in modes:
        path.chmod(0o500)
    try:
        exit_code, document = done(cloud)
    finally:
        for path, mode in modes.items():
            path.chmod(mode)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE")
    assert document["data"]["uploaded"] == [RENDER] and document["data"]["restored"] == []
    assert done(cloud)[1]["data"]["restored"] == [RENDER]


@pytest.mark.parametrize(
    ("arguments", "exit_code", "code"),
    [
        (("--execute",), 6, "AUTHORIZATION_REQUIRED"),
        (("--execute", "--source", " "), 2, "USAGE_ERROR"),
        (("--execute", "--source", KEY), 2, "USAGE_ERROR"),
    ],
)
def test_without_the_message_nothing_is_sent(
    cloud: Cloud, arguments: tuple[str, ...], exit_code: int, code: str
) -> None:
    uploaded_and_cleaned(cloud)
    sent = uploads(cloud)

    found, document = restore(cloud, *arguments)

    assert (found, document["error"]["code"]) == (exit_code, code), document
    assert uploads(cloud) == sent and not there(cloud, RENDER).exists()


def test_without_a_local_copy(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    here(cloud, RENDER).unlink()

    document = refused(cloud, 4, "RENDER_NOT_FOUND")

    assert document["data"]["pending"] == [{"path": RENDER, "reason": "no_local_copy"}]
    [message] = [w["message"] for w in document["data"]["warnings"] if w["code"] == "NO_LOCAL_COPY"]
    assert RENDER in message


def test_with_another_content_here(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    here(cloud, RENDER).write_bytes(b"another render")

    refused(cloud, 5, "RENDER_CHANGED")


def test_with_another_content_in_the_cloud(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    write(there(cloud, RENDER), b"another render")

    refused(cloud, 5, "SYNC_CONFLICT")


def test_with_a_name_that_the_cloud_repeats(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    cloud.local("notes.md", "one")
    pushed(cloud)
    cloud.fake.configure(twice=["notes.md"])

    refused(cloud, 5, "SYNC_CONFLICT")


def test_with_a_project_in_conflict(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    for side, name in ((here(cloud, "project.yaml"), "aquí"), (there(cloud, "project.yaml"), "a")):
        side.write_text(side.read_text("utf-8") + f"# {name}\n", "utf-8")

    refused(cloud, 5, "SYNC_CONFLICT")


def test_one_file_that_cannot_go_up_holds_back_all(cloud: Cloud) -> None:
    cloud.connect()
    video(cloud, renders=("v001.mp4", "v002.mp4"))
    pushed(cloud, "--new-folder")
    for number, name in enumerate(("v001.mp4", "v002.mp4")):
        mark(cloud, f"{VIDEO}/renders/{name}", CONTENT, minutes=number)
        there(cloud, f"{VIDEO}/renders/{name}").unlink()
    here(cloud, f"{VIDEO}/renders/v002.mp4").unlink()

    refused(cloud, 4, "RENDER_NOT_FOUND")


def test_a_video_of_another_project_is_not_found(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    cloud.connect("cocina")
    exit_code, document = cloud.run(
        "video", "create", "receta", "--project", "cocina", "--date", "20261201"
    )
    assert exit_code == 0, document
    other = next((cloud.store / "projects" / "cocina" / "videos").glob("*/video.json"))
    before = snapshot(cloud.store / "projects")

    exit_code, document = restore(
        cloud, "--execute", "--source", SOURCE, video=json.loads(other.read_text("utf-8"))["id"]
    )

    assert (exit_code, document["error"]["code"]) == (4, "VIDEO_NOT_FOUND"), document
    assert snapshot(cloud.store / "projects") == before
    assert not there(cloud, RENDER).exists()


def test_without_a_cloud_it_says_so(cloud: Cloud) -> None:
    create(cloud.store, "cocina")

    exit_code, document = cloud.run("sync", "restore", "--project", "cocina", "--video", "vid_01")

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_NOT_CONFIGURED"), document


def test_the_video_is_required(cloud: Cloud) -> None:
    cloud.connect()

    exit_code, document = cloud.run(*ORDER)

    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")


def test_a_machine_of_the_cloud_with_the_copy_may_do_it(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    other = brought(cloud)
    write(here(other, RENDER), CONTENT)
    other.extra = {"MCC_HOST_ROLE": "cloud"}

    exit_code, document = done(other)

    assert exit_code == 0, document
    assert there(other, RENDER).read_bytes() == CONTENT
    assert "cloud_cleaned" not in other.data()
    assert warned(document, "NO_LOCAL_COPY") == []
