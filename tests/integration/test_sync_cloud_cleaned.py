"""E06-REQ-11.8, 11.9, 11.10, 11.12 and INV-12: a render that was taken out of the cloud.

No order writes the mark yet: the tests write its event as any order writes the history.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import Actor, Event
from mcc.workspace.adapters.outbound.events import FileEventLog
from tests.integration.test_project import store
from tests.integration.test_sync_pull import pull, pulled, second_machine
from tests.integration.test_sync_push import VIDEO, here, pending, push, pushed, sha, there, uploads
from tests.integration.test_sync_resolve import applied, plan
from tests.integration.test_sync_status import REMOTE, Cloud, cloud, codes, paths, write

__all__ = ["cloud", "store"]

CONTENT = b"the final render"
MANIFEST = "video.json"
RENDER = f"{VIDEO}/renders/v001.mp4"


def mark(
    machine: Cloud,
    path: str,
    content: bytes,
    *,
    kind: str = "cleaned",
    host: str = "mac-a",
    minutes: int = 0,
    project_id: str = "viajes",
) -> None:
    """The event of a mark, added to the history of that machine."""
    at = datetime(2026, 12, 20, 12, tzinfo=UTC) + timedelta(minutes=minutes)
    FileEventLog(str(machine.store / "projects" / project_id)).append(
        Event(
            event_id=f"evt_{minutes:026d}",
            at=at.isoformat(),
            host_id=host,
            actor=Actor.OWNER,
            type=f"sync.cloud_{kind}",
            subject_id=path,
            from_state="vid_01",
            to_state=sha(content),
            request_id="req-1",
        )
    )


def video(machine: Cloud, title: str = "Viaje", renders: tuple[str, ...] = ("v001.mp4",)) -> str:
    """A video with its final renders, only on this side; the folder of the video."""
    exit_code, document = machine.run(
        "video", "create", "viaje", "--project", "viajes", "--date", "20261201"
    )
    assert exit_code == 0, document
    content = json.loads(here(machine, f"{VIDEO}/{MANIFEST}").read_text("utf-8"))
    content |= {"title": title, "status": "archived", "approval": None}
    content["renders"] = [
        {
            "render_id": f"rnd-{number}",
            "kind": "final",
            "version": number,
            "path": f"renders/{name}",
            "sha256": sha(CONTENT),
            "duration_s": 10.0,
        }
        for number, name in enumerate(renders, 1)
    ]
    machine.local(f"{VIDEO}/{MANIFEST}", json.dumps(content))
    for name in renders:
        machine.local(f"{VIDEO}/renders/{name}", CONTENT)
    return VIDEO


def retitle(path: Path, title: str) -> None:
    content = json.loads(path.read_text("utf-8"))
    content["title"] = title
    path.write_text(json.dumps(content), "utf-8")


def uploaded_and_cleaned(cloud: Cloud) -> None:
    """A video that went up and then was taken out of the cloud, the mark already up."""
    cloud.connect()
    video(cloud)
    pushed(cloud, "--new-folder")
    mark(cloud, RENDER, CONTENT)
    there(cloud, RENDER).unlink()
    pushed(cloud)


def brought(cloud: Cloud) -> Cloud:
    other = second_machine(cloud)
    exit_code, document = pull(other, "--remote", REMOTE)
    assert exit_code == 0, document
    return other


def not_uploaded(machine: Cloud) -> dict[str, Any]:
    exit_code, document = push(machine)
    assert exit_code == 0, document
    assert not there(machine, RENDER).exists()
    assert RENDER not in document["data"]["uploaded"]
    assert RENDER not in [item["path"] for item in document["data"]["plan"]["files"]]
    assert RENDER not in pending(document["data"])
    assert {"path": RENDER, "change": "cloud_cleaned"} in document["data"]["not_pushed"]
    return document


def test_push_does_not_upload_it_from_another_machine(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    other = brought(cloud)
    # It has the render and no base of it, and its history is up to date.
    write(here(other, RENDER), CONTENT)

    not_uploaded(other)


def test_push_reads_the_marks_of_the_cloud(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "one")
    pushed(cloud, "--new-folder")
    other = brought(cloud)
    video(cloud)
    pushed(cloud)
    mark(cloud, RENDER, CONTENT)
    there(cloud, RENDER).unlink()
    pushed(cloud)
    # The other machine knows nothing of the mark, and has the same render.
    write(here(other, RENDER), CONTENT)
    assert not list((other.store / "projects" / "viajes" / "events").glob("*-mac-a.jsonl"))

    not_uploaded(other)


def test_another_content_at_that_path_follows_the_table(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    other = brought(cloud)
    write(here(other, RENDER), b"another render")

    data = pushed(other)

    assert RENDER in data["uploaded"]
    assert there(other, RENDER).read_bytes() == b"another render"


def test_a_later_restore_cancels_the_mark_and_the_last_one_wins(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    other = brought(cloud)
    write(here(other, RENDER), CONTENT)
    mark(other, RENDER, CONTENT, kind="restored", host="mac-b", minutes=1)

    assert RENDER in pushed(other)["uploaded"]

    there(cloud, RENDER).unlink()
    mark(other, RENDER, CONTENT, host="mac-b", minutes=2)
    (other.store / ".mcc" / "sync" / "viajes.json").unlink()
    pushed(other)
    assert not there(cloud, RENDER).exists()


def test_a_mark_counts_only_while_the_cloud_lacks_the_file(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    # Taken out of the trash by hand: an ordinary file again.
    there(cloud, RENDER).write_bytes(CONTENT)

    data = cloud.data()

    assert "cloud_cleaned" not in data
    assert data["summary"]["differences"] == {}


def test_a_mark_holds_back_nothing_but_renders(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "one")
    pushed(cloud, "--new-folder")
    cloud.local("new.md", "n")
    mark(cloud, "new.md", b"n")

    assert "new.md" in pushed(cloud)["uploaded"]


def test_resolve_keeps_local_without_uploading_it(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    retitle(here(cloud, f"{VIDEO}/{MANIFEST}"), "aquí")
    retitle(there(cloud, f"{VIDEO}/{MANIFEST}"), "nube")

    shown = plan(cloud, VIDEO)
    exit_code, document = cloud.run(
        "sync",
        "resolve",
        VIDEO,
        "--project",
        "viajes",
        "--keep",
        "local",
        "--plan",
        shown["plan"]["plan_id"],
        "--execute",
    )

    assert exit_code == 0, document
    assert document["data"]["resolved"] == [f"{VIDEO}/{MANIFEST}"]
    assert not there(cloud, RENDER).exists()
    # Only the first push ever sent it.
    assert uploads(cloud).count(RENDER) == 1
    [warning] = [w for w in document["warnings"] if w["code"] == "RENDER_NOT_IN_CLOUD"]
    assert RENDER in warning["message"]
    assert paths(cloud.data(), "cloud_cleaned") == {RENDER: "cloud_cleaned"}


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_resolve_leaves_it_alone_also_without_a_base(cloud: Cloud, keep: str) -> None:
    uploaded_and_cleaned(cloud)
    retitle(there(cloud, f"{VIDEO}/{MANIFEST}"), "nube")
    (cloud.store / ".mcc" / "sync" / "viajes.json").unlink()

    applied(cloud, VIDEO, keep)

    assert not there(cloud, RENDER).exists()
    assert here(cloud, RENDER).read_bytes() == CONTENT


def test_a_new_machine_gets_the_project_but_that_render(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    retitle(here(cloud, f"{VIDEO}/{MANIFEST}"), "despues")
    exit_code, document = push(cloud)
    assert (exit_code, document["data"]["uploaded"]) == (0, [f"{VIDEO}/{MANIFEST}"])
    assert "RENDER_NOT_IN_CLOUD" in codes(document)
    assert paths(cloud.data(), "cloud_cleaned") == {RENDER: "cloud_cleaned"}

    other = second_machine(cloud)
    exit_code, document = pull(other, "--remote", REMOTE)

    assert exit_code == 0, document
    data = document["data"]
    assert f"{VIDEO}/{MANIFEST}" in data["downloaded"]
    assert not here(other, RENDER).exists()
    assert data["not_pulled"] == [{"path": RENDER, "change": "cloud_cleaned"}]
    assert data["conflicts"] == [] and data["pending"] == []
    assert "RENDER_NOT_IN_CLOUD" in codes(document)
    assert "despues" in here(other, f"{VIDEO}/{MANIFEST}").read_text("utf-8")


def test_status_lists_it_as_cleaned_and_nothing_else(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)

    exit_code, document = cloud.status()

    assert exit_code == 0
    data = document["data"]
    assert paths(data, "cloud_cleaned") == {RENDER: "cloud_cleaned"}
    assert data["summary"]["differences"] == {"cloud_cleaned": {"files": 1, "bytes": len(CONTENT)}}
    for group in ("local_only", "remote_only", "differs", "deleted_both"):
        assert data[group] == []
    assert "NO_LOCAL_COPY" not in codes(document)
    assert "RENDER_NOT_IN_CLOUD" not in codes(document)
    assert RENDER in cloud.mcc("sync", "status", "--project", "viajes", "--human").stdout


def assert_no_copy_here(machine: Cloud) -> None:
    for order in (("status",), ("pull", "--execute")):
        exit_code, document = machine.run("sync", order[0], "--project", "viajes", *order[1:])
        assert exit_code == 0, document
        [warning] = [w for w in document["warnings"] if w["code"] == "NO_LOCAL_COPY"]
        assert RENDER in warning["message"]
        listed = document["data"]["cloud_cleaned" if order[0] == "status" else "not_pulled"]
        found = [(i["path"], i["change"]) for i in listed if i["path"] == RENDER]
        assert found == [(RENDER, "cloud_cleaned")]


def test_no_copy_here_either_after_deleting_it(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    here(cloud, RENDER).unlink()

    assert_no_copy_here(cloud)


def test_no_copy_on_a_machine_that_never_had_it(cloud: Cloud) -> None:
    uploaded_and_cleaned(cloud)
    other = brought(cloud)

    assert_no_copy_here(other)
    assert pulled(other)["downloaded"] == []
