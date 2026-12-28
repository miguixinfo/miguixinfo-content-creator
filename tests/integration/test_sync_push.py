"""E06-REQ-03 and 06: `mcc sync push` end to end, with a folder as the cloud."""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest

from mcc.storage.adapters.outbound import local_tree
from mcc.storage.adapters.outbound.local_tree import LocalTree
from tests.integration.test_project import create, snapshot, store
from tests.integration.test_sync_status import KEY, Cloud, cloud, codes, write
from tests.support.cli import MCC

__all__ = ["cloud", "store"]

FLAGS = ["--ask-password=false", "--retries=1", "--drive-skip-gdocs", "--drive-skip-shortcuts"]
BASE = "contenido"
VIDEO = "videos/20261201-viaje"


def push(
    cloud: Cloud, *args: str, project_id: str = "viajes", execute: bool = True
) -> tuple[int, dict[str, Any]]:
    flags = ("--execute",) if execute else ()
    return cloud.run("sync", "push", "--project", project_id, *flags, *args)


def pushed(cloud: Cloud, *args: str, **kwargs: Any) -> dict[str, Any]:
    exit_code, document = push(cloud, *args, **kwargs)
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]
    return data


def first_push(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "one")
    pushed(cloud, "--new-folder")


def there(cloud: Cloud, path: str, project_id: str = "viajes") -> Path:
    return cloud.fake.root / BASE / "projects" / project_id / path


def here(cloud: Cloud, path: str, project_id: str = "viajes") -> Path:
    return cloud.store / "projects" / project_id / path


def base(cloud: Cloud, project_id: str = "viajes") -> dict[str, Any]:
    file = cloud.store / ".mcc" / "sync" / f"{project_id}.json"
    document: dict[str, Any] = json.loads(file.read_text("utf-8"))
    return document


def versions(cloud: Cloud) -> list[bytes]:
    return sorted(
        file.read_bytes()
        for file in (cloud.fake.root / BASE).glob("_versions/**/*")
        if file.is_file()
    )


def uploads(cloud: Cloud) -> list[str]:
    return [
        call[-1].partition("/projects/viajes/")[2]
        for call in cloud.fake.calls()
        if call[0] == "copyto"
    ]


def pending(data: dict[str, Any]) -> dict[str, str]:
    return {item["path"]: item["reason"] for item in data["pending"]}


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_the_plan_is_the_default_and_writes_nothing(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "hello")
    before = snapshot(cloud.store), snapshot(cloud.fake.root)
    state = snapshot(cloud.home)

    exit_code, document = push(cloud, execute=False)

    assert exit_code == 0
    data = document["data"]
    assert data["changed"] is False
    assert document["meta"]["executed"] is False
    files = {item["path"]: (item["action"], item["size_bytes"]) for item in data["plan"]["files"]}
    assert files["notes.md"] == ("add", 5)
    assert data["plan"]["total_bytes"] == sum(size for _, size in files.values())
    assert codes(document) == ["REMOTE_FOLDER_ABSENT"]
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    assert snapshot(cloud.home) == state
    assert uploads(cloud) == []


def test_a_new_folder_of_the_cloud_has_to_be_confirmed(cloud: Cloud) -> None:
    cloud.connect()

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_REMOTE_ABSENT")
    assert pending(document["data"])["project.yaml"] == "not_attempted"
    assert uploads(cloud) == []
    assert not (cloud.store / ".mcc" / "sync").exists()


def test_a_folder_that_has_gone_stops_everything(cloud: Cloud) -> None:
    first_push(cloud)
    (cloud.fake.root / BASE).rename(cloud.fake.root / "gone")
    cloud.local("new.md", "n")

    for execute in (False, True):
        exit_code, document = push(cloud, "--new-folder", execute=execute)
        assert (exit_code, document["error"]["code"]) == (5, "SYNC_REMOTE_ABSENT")

    assert not (cloud.fake.root / BASE).exists()


def test_a_first_push_in_the_safe_order_and_then_nothing(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "n")
    cloud.local(f"{VIDEO}/video.json", "{}")
    cloud.local(f"{VIDEO}/voice/timings.json", "[]")
    cloud.local("spend/202612-h.jsonl", "{}\n")

    data = pushed(cloud, "--new-folder")

    order = uploads(cloud)
    assert order == data["uploaded"]
    assert order[0].startswith("events/")
    assert order[1] == "spend/202612-h.jsonl"
    assert order[-3:] == [f"{VIDEO}/voice/timings.json", f"{VIDEO}/video.json", "project.yaml"]
    assert data["changed"] is True
    assert data["pending"] == []
    for path in order:
        content = here(cloud, path).read_bytes()
        assert there(cloud, path).read_bytes() == content
        assert base(cloud)["files"][path] == {"sha256": sha(content), "size_bytes": len(content)}
    assert list((cloud.store / ".mcc" / "outgoing").iterdir()) == []
    revision = base(cloud)["revision"]

    again = pushed(cloud)

    assert (again["changed"], again["plan"]["files"]) == (False, [])
    assert uploads(cloud) == order
    assert base(cloud)["revision"] == revision


def test_a_replaced_file_stays_in_versions_every_time(cloud: Cloud) -> None:
    first_push(cloud)
    project = snapshot(cloud.store / "projects")

    for content in ("two", "three"):
        cloud.local("notes.md", content)
        data = pushed(cloud)
        assert [(f["path"], f["action"]) for f in data["plan"]["files"]] == [
            ("notes.md", "replace")
        ]
        assert re.fullmatch(r"_versions/\d{8}T\d{6}Z-[0-9a-f]{32}", data["versions"])
        kept = cloud.fake.root / BASE / data["versions"] / "projects" / "viajes" / "notes.md"
        assert kept.is_file()

    assert versions(cloud) == [b"one", b"two"]
    assert there(cloud, "notes.md").read_bytes() == b"three"
    assert snapshot(cloud.store / "projects") != project  # the test wrote it, `push` did not


def test_the_upload_commands(cloud: Cloud) -> None:
    first_push(cloud)
    first = [call for call in cloud.fake.calls() if call[0] == "copyto"]
    cloud.local("notes.md", "two")
    data = pushed(cloud)

    copies = [call for call in cloud.fake.calls() if call[0] == "copyto"]
    target = "mccdrive:contenido/projects/viajes/notes.md"
    add = next(call for call in first if call[-1] == target)
    replace = copies[-1]
    outgoing = cloud.store / ".mcc" / "outgoing"
    for call in (add, replace):
        assert re.fullmatch(r"viajes\.[0-9a-f]{32}", Path(call[-2]).name)
        assert Path(call[-2]).parent == outgoing
    assert len({call[-2] for call in copies}) == len(copies)
    backup = add[-4]
    assert re.fullmatch(
        r"--backup-dir=mccdrive:contenido/_versions/\d{8}T\d{6}Z-[0-9a-f]{32}/projects/viajes",
        backup,
    )
    assert add == ["copyto", *FLAGS, "--immutable", backup, "--", add[-2], target]
    backup = f"--backup-dir=mccdrive:contenido/{data['versions']}/projects/viajes"
    assert replace == ["copyto", *FLAGS, "--ignore-times", backup, "--", replace[-2], target]
    used = {call[0] for call in cloud.fake.calls()}
    assert used <= {"listremotes", "lsjson", "cat", "copyto"}
    for call in cloud.fake.calls():
        assert not {"sync", "delete", "purge", "move", "bisync"} & set(call)


def test_nothing_is_ever_deleted_and_other_directions_are_left(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.both("gone-here.md", "a")
    cloud.both("gone-there.md", "b")
    pushed(cloud)
    here(cloud, "gone-here.md").unlink()
    there(cloud, "gone-there.md").unlink()
    cloud.remote("only-there.md", "c")
    local = snapshot(cloud.store / "projects")

    data = pushed(cloud)

    assert {item["path"]: item["change"] for item in data["not_pushed"]} == {
        "gone-here.md": "deleted_local",
        "gone-there.md": "deleted_remote",
        "only-there.md": "pull",
    }
    assert there(cloud, "gone-here.md").read_bytes() == b"a"
    assert not there(cloud, "gone-there.md").exists()
    assert snapshot(cloud.store / "projects") == local


@pytest.mark.parametrize("case", ["log", "duplicate"])
def test_a_conflict_in_the_logs_or_a_repeated_name_copies_nothing(cloud: Cloud, case: str) -> None:
    first_push(cloud)
    for number in range(10):
        cloud.local(f"new-{number}.md", "n")
    if case == "log":
        cloud.local("spend/202612-h.jsonl", "mine\n")
        cloud.remote("spend/202612-h.jsonl", "theirs, longer\n")
    else:
        cloud.fake.configure(twice=["notes.md"])
    before = snapshot(cloud.fake.root), base(cloud)

    for execute in (False, True):
        exit_code, document = push(cloud, execute=execute)

        assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
        assert document["data"]["conflicts"]
        assert len(pending(document["data"])) >= 9

    assert (snapshot(cloud.fake.root), base(cloud)) == before


@pytest.mark.parametrize("case", ["changed_both", "deleted_changed", "spelling"])
def test_a_conflict_outside_the_videos_stays_and_the_rest_travels(cloud: Cloud, case: str) -> None:
    """E06-REQ-04.2, which replaces E06-REQ-03.11."""
    first_push(cloud)
    cloud.local("new.md", "n")
    if case == "changed_both":
        cloud.local("notes.md", "mine")
        cloud.remote("notes.md", "theirs")
    elif case == "deleted_changed":
        there(cloud, "notes.md").unlink()
        cloud.local("notes.md", "mine")
    else:
        cloud.remote("Extra.md", "x")
        cloud.local("extra.md", "y")
    before = snapshot(cloud.fake.root)

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    assert document["data"]["conflicts"]
    assert "new.md" in document["data"]["uploaded"]
    after = snapshot(cloud.fake.root)
    assert {path for path in before if before[path] and after[path] != before[path]} == set()


def test_a_log_is_only_replaced_by_its_continuation(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("spend/202612-h.jsonl", "1\n")
    pushed(cloud)
    cloud.local("spend/202612-h.jsonl", "1\n2\n")

    pushed(cloud)

    assert there(cloud, "spend/202612-h.jsonl").read_bytes() == b"1\n2\n"
    cloud.local("spend/202612-h.jsonl", "1\n")  # shorter: the other side continues it
    data = pushed(cloud)
    assert data["plan"]["files"] == []
    assert there(cloud, "spend/202612-h.jsonl").read_bytes() == b"1\n2\n"


def test_an_unfinished_line_waits_and_holds_the_manifest(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("spend/202612-h.jsonl", "1\n2")
    cloud.local(f"{VIDEO}/metrics.jsonl", "{")
    cloud.local(f"{VIDEO}/video.json", "{}")
    cloud.local("notes.md", "n")

    exit_code, document = push(cloud, "--new-folder")

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert "SYNC_LINE_PENDING" in [w["code"] for w in document["data"]["warnings"]]
    assert pending(document["data"]) == {
        "spend/202612-h.jsonl": "unterminated_line",
        f"{VIDEO}/metrics.jsonl": "unterminated_line",
        f"{VIDEO}/video.json": "held",
        "project.yaml": "held",
    }
    assert there(cloud, "notes.md").is_file()
    assert not there(cloud, "project.yaml").exists()
    assert not set(pending(document["data"])) & set(base(cloud)["files"])


def test_what_is_left_out_never_reaches_the_cloud(cloud: Cloud) -> None:
    cloud.connect()
    create(cloud.store, "otro")
    cloud.local("config.md", f"token = {KEY}")
    cloud.local(".env", KEY)
    cloud.local("rclone.conf", KEY)
    cloud.local("a.sqlite", "db")
    cloud.local("a.partial", "half")
    cloud.local("a.tmp", "scratch")
    cloud.local("spend/202612-h (1).jsonl", "copy\n")
    cloud.local("library/raw/clip.mp4", "original")
    cloud.local("notes.md", "n")
    others = snapshot(cloud.store / "projects" / "otro")

    exit_code, document = push(cloud, "--new-folder")

    assert exit_code == 0
    assert KEY not in json.dumps(document)
    remote = [f for f in cloud.fake.root.rglob("*") if f.is_file()]
    assert all(KEY.encode() not in f.read_bytes() for f in remote)
    names = {f.relative_to(cloud.fake.root / BASE / "projects" / "viajes").parts[0] for f in remote}
    assert names == {"events", "notes.md", "project.yaml"}
    assert snapshot(cloud.store / "projects" / "otro") == others
    assert not (cloud.fake.root / BASE / "projects" / "otro").exists()
    assert all("otro" not in " ".join(call) for call in cloud.fake.calls())
    assert "CONFLICT_COPY" in codes(document)


def test_originals_are_added_and_never_replaced(cloud: Cloud) -> None:
    cloud.connect()
    exit_code, _ = cloud.run(
        "project", "set-sync", "viajes", "--remote", "mccdrive:contenido",
        "--include-raw", "--source", "mensaje",
    )  # fmt: skip
    assert exit_code == 0
    cloud.local("library/raw/clip.mp4", "original")
    pushed(cloud, "--new-folder")
    assert there(cloud, "library/raw/clip.mp4").read_bytes() == b"original"
    cloud.local("library/raw/clip.mp4", "edited")

    exit_code, document = push(cloud)

    assert exit_code == 0
    assert document["data"]["kept_originals"] == ["library/raw/clip.mp4"]
    assert "ORIGINAL_NOT_REPLACED" in codes(document)
    assert there(cloud, "library/raw/clip.mp4").read_bytes() == b"original"


def video_project(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local(f"{VIDEO}/render.bin", "render")
    cloud.local(f"{VIDEO}/video.json", "{}")
    cloud.local("videos/20261202-otro/video.json", "{}")


def test_a_byte_altered_on_the_way_is_not_taken_for_good(cloud: Cloud) -> None:
    video_project(cloud)
    cloud.fake.configure(corrupt="render.bin")

    exit_code, document = push(cloud, "--new-folder")

    assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED")
    assert pending(document["data"]) == {
        f"{VIDEO}/render.bin": "verify_failed",
        f"{VIDEO}/video.json": "held",
        "project.yaml": "held",
    }
    assert f"{VIDEO}/render.bin" in document["error"]["details"]["paths"]
    assert f"{VIDEO}/render.bin" not in base(cloud)["files"]
    assert "videos/20261202-otro/video.json" in base(cloud)["files"]
    cloud.fake.configure(corrupt=None)
    exit_code, document = push(cloud)
    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")


def test_a_backup_that_cannot_be_found_stops_the_replacements(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("a.md", "1")
    pushed(cloud)
    cloud.local("a.md", "2")
    cloud.local("notes.md", "two")
    cloud.fake.configure(no_backup=True)

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED")
    assert pending(document["data"]) == {"a.md": "version_not_kept", "notes.md": "not_attempted"}
    assert document["data"]["changed"] is True
    assert there(cloud, "notes.md").read_bytes() == b"one"


def hook(cloud: Cloud, command: str, match: str, **what: Any) -> None:
    cloud.fake.configure(hooks=[{"command": command, "match": match, **what}])


@pytest.mark.parametrize("content", ["mine, later", f"token = {KEY}"])
def test_a_file_that_changes_here_after_the_plan_is_not_uploaded(
    cloud: Cloud, content: str
) -> None:
    video_project(cloud)
    render = here(cloud, f"{VIDEO}/render.bin").with_suffix(".md")
    render.write_text("render")
    # The cloud is listed once the store has been read.
    hook(cloud, "lsjson", "projects/viajes", write={str(render): content})

    exit_code, document = push(cloud, "--new-folder")

    secret = KEY in content
    code = (3, "SYNC_SECRET_FOUND") if secret else (5, "REVISION_CONFLICT")
    assert (exit_code, document["error"]["code"]) == code
    reason = "secret_content" if secret else "changed_local"
    assert pending(document["data"])[f"{VIDEO}/render.md"] == reason
    assert pending(document["data"])[f"{VIDEO}/video.json"] == "held"
    assert pending(document["data"])["project.yaml"] == "held"
    assert KEY not in json.dumps(document)
    assert not there(cloud, f"{VIDEO}/render.md").exists()
    assert there(cloud, f"{VIDEO}/render.bin").is_file()


def test_a_file_that_changes_here_while_it_travels(cloud: Cloud) -> None:
    video_project(cloud)
    render = here(cloud, f"{VIDEO}/render.bin")
    hook(cloud, "copyto", "render.bin", write={str(render): "newer"})

    exit_code, document = push(cloud, "--new-folder")

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert pending(document["data"])[f"{VIDEO}/video.json"] == "held"
    # What travelled was verified: the next time it is a change of this side alone.
    assert pushed(cloud)["plan"]["files"][0]["action"] == "replace"
    assert there(cloud, f"{VIDEO}/render.bin").read_bytes() == b"newer"


@pytest.mark.parametrize("case", ["changed", "appeared", "other_spelling", "gone"])
def test_the_cloud_is_asked_again_before_each_replacement(cloud: Cloud, case: str) -> None:
    first_push(cloud)
    cloud.local("a.md", "first")
    name = "b.md"
    if case != "appeared" and case != "other_spelling":
        cloud.local(name, "old")
        pushed(cloud)
    cloud.local("a.md", "second")
    cloud.local(name, "mine")
    target = there(cloud, "B.md" if case == "other_spelling" else name)
    what: dict[str, Any] = {"write": {str(target): "theirs"}}
    if case == "gone":
        what = {"remove": [str(target)]}
    hook(cloud, "copyto", "a.md", **what)
    before = uploads(cloud).count(name)

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert pending(document["data"]) == {name: "changed_remote"}
    assert uploads(cloud).count(name) == before
    if case == "gone":
        assert not target.exists()
    else:
        assert target.read_bytes() == b"theirs"


def test_a_cloud_without_hashes_is_verified_by_reading(cloud: Cloud) -> None:
    cloud.fake.configure(no_hash=["notes.md"])
    first_push(cloud)
    cloud.local("notes.md", "two")

    assert pushed(cloud)["uploaded"] == ["notes.md"]
    assert base(cloud)["files"]["notes.md"]["sha256"] == sha(b"two")
    assert versions(cloud) == [b"one"]


def test_a_base_that_cannot_be_read_never_lets_a_folder_be_made_again(cloud: Cloud) -> None:
    cloud.connect()
    write(cloud.store / ".mcc" / "sync" / "viajes.json", "not json")

    exit_code, document = push(cloud, "--new-folder")

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_REMOTE_ABSENT")
    assert uploads(cloud) == []


@pytest.mark.parametrize("taken", [".mcc/outgoing", ".mcc/sync/viajes.json.tmp/x"])
def test_a_store_that_cannot_be_written_is_told(cloud: Cloud, taken: str) -> None:
    cloud.connect()
    write(cloud.store / taken, "something where a file or folder goes")

    exit_code, document = push(cloud, "--new-folder")

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE")
    assert "project.yaml" in pending(document["data"])
    assert not there(cloud, "project.yaml").exists()


def test_cut_between_the_upload_and_the_base(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    cloud.fake.configure(kill_after="notes.md")
    result = cloud.mcc("sync", "push", "--project", "viajes", "--execute")
    assert result.returncode == -9
    assert base(cloud)["files"]["notes.md"]["sha256"] == sha(b"one")
    cloud.fake.configure(kill_after=None)

    data = pushed(cloud)

    assert (data["changed"], data["plan"]["files"]) == (False, [])
    assert base(cloud)["files"]["notes.md"]["sha256"] == sha(b"two")
    cloud.local("notes.md", "three")
    assert pushed(cloud)["changed"] is True
    assert versions(cloud) == [b"one", b"two"]


def test_cut_between_the_backup_and_the_upload(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    cloud.fake.configure(fail={"upload": {"match": "notes.md"}})

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")
    data = document["data"]
    kept = f"{data['versions']}/projects/viajes/notes.md"
    assert data["changed"] is True
    assert data["pending"] == [{"path": "notes.md", "reason": "attempted_failed", "kept_in": kept}]
    assert kept in document["error"]["hint"]
    assert not there(cloud, "notes.md").exists()
    assert versions(cloud) == [b"one"]
    cloud.fake.configure(fail={})

    data = pushed(cloud)

    assert [(f["path"], f["action"]) for f in data["plan"]["files"]] == [("notes.md", "add")]
    assert there(cloud, "notes.md").read_bytes() == b"two"
    # Once it arrived, a deletion in the cloud is a deletion again.
    assert json.loads((cloud.store / ".mcc/sync/viajes.replacing.json").read_text()) == {}
    there(cloud, "notes.md").unlink()
    cloud.local("notes.md", "three")
    exit_code, document = push(cloud)
    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")


@pytest.mark.parametrize("number", [0, 1, 2, 3])
def test_interrupted_at_every_upload_and_resumed(cloud: Cloud, number: int) -> None:
    video_project(cloud)
    cloud.fake.configure(
        hooks=[{"command": "copyto", "match": "projects/viajes", "skip": number, "kill": True}]
    )
    result = cloud.mcc(
        "sync", "push", "--project", "viajes", "--execute", "--new-folder"
    )  # fmt: skip
    assert result.returncode == -9

    data = pushed(cloud, "--new-folder")

    assert data["pending"] == []
    for file in (cloud.store / "projects" / "viajes").rglob("*"):
        if file.is_file():
            path = file.relative_to(cloud.store / "projects" / "viajes").as_posix()
            assert there(cloud, path).read_bytes() == file.read_bytes()
            assert base(cloud)["files"][path]["sha256"] == sha(file.read_bytes())
    assert versions(cloud) == []


def test_a_replacement_that_never_moved_anything_is_forgotten(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    note = cloud.store / ".mcc" / "sync" / "viajes.replacing.json"
    write(note, json.dumps({"notes.md": sha(b"one")}))
    cloud.local("notes.md", "one")  # nothing to push: the cloud still has the file

    pushed(cloud)

    assert json.loads(note.read_text()) == {}


def test_without_a_cloud(cloud: Cloud) -> None:
    create(cloud.store, "viajes")

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_NOT_CONFIGURED")
    assert cloud.fake.calls() == []


def test_paused_and_archived_projects_still_travel(cloud: Cloud) -> None:
    first_push(cloud)
    for order in ("pause", "archive"):
        assert cloud.run("project", order, "viajes")[0] == 0
        assert "project.yaml" in pushed(cloud)["uploaded"]
    write(cloud.store / "PAUSE", "")

    exit_code, document = push(cloud)

    assert exit_code == 0
    assert "PAUSE_IS_LOCAL" in codes(document)


def test_the_same_for_a_person(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")

    plan = cloud.mcc("sync", "push", "--project", "viajes", "--human").stdout
    done = cloud.mcc("sync", "push", "--project", "viajes", "--execute", "--human").stdout
    none = cloud.mcc("sync", "push", "--project", "viajes", "--human").stdout

    assert "replace notes.md (3 bytes)" in plan
    assert "Subidos 1 de 1" in done
    assert "No hay nada que subir." in none


@pytest.mark.parametrize("ignored", [True, False])
def test_an_add_over_a_file_that_just_appeared_is_a_conflict(cloud: Cloud, ignored: bool) -> None:
    first_push(cloud)
    cloud.local("b.md", "mine")
    cloud.local("c.md", "other")
    cloud.fake.configure(ignore_immutable=ignored)
    hook(cloud, "copyto", "b.md", write={str(there(cloud, "b.md")): "THEIRS"})

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    data = document["data"]
    assert pending(data) == {"b.md": "cloud_conflict"}
    assert "b.md" not in base(cloud)["files"]
    assert "c.md" in data["uploaded"]
    if ignored:
        kept = data["pending"][0]["kept_in"]
        assert kept == f"{data['versions']}/projects/viajes/b.md"
        assert (cloud.fake.root / BASE / kept).read_bytes() == b"THEIRS"
    else:
        assert "kept_in" not in data["pending"][0]
        assert there(cloud, "b.md").read_bytes() == b"THEIRS"


def test_other_bytes_moved_away_by_a_replacement_are_a_conflict(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "mine")
    hook(cloud, "copyto", "notes.md", write={str(there(cloud, "notes.md")): "THEIRS"})

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    assert document["data"]["changed"] is True
    assert versions(cloud) == [b"THEIRS"]
    assert base(cloud)["files"]["notes.md"]["sha256"] == sha(b"one")


def test_an_add_that_fails_and_leaves_nothing(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("b.md", "mine")
    cloud.fake.configure(fail={"upload": {"match": "b.md"}})

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")
    assert document["data"]["changed"] is False
    assert document["data"]["pending"] == [{"path": "b.md", "reason": "attempted_failed"}]


def test_a_replacement_whose_outcome_cannot_be_looked_at(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    cloud.fake.configure(
        fail={"upload": {"match": "notes.md"}},
        hooks=[{"command": "copyto", "match": "notes.md", "write": {}}],
    )
    # The cloud stops answering once the upload has been asked for.
    fake = cloud.fake.folder / "rclone"
    fake.write_text(
        fake.read_text("utf-8").replace(
            "command = args[0]\n",
            "command = args[0]\n"
            'if command == "lsjson" and any(h.get("done") for h in config.get("hooks", [])):\n'
            "    sys.exit(1)\n",
        ),
        encoding="utf-8",
    )

    exit_code, document = push(cloud)

    assert exit_code == 8
    assert document["data"]["changed"] is True
    assert pending(document["data"]) == {"notes.md": "attempted_failed"}
    assert document["data"]["pending"][0]["kept_in"].endswith("/notes.md")


def test_a_replacement_note_that_does_not_match_is_not_believed(cloud: Cloud) -> None:
    first_push(cloud)
    note = cloud.store / ".mcc" / "sync" / "viajes.replacing.json"
    write(note, json.dumps({"notes.md": sha(b"something else")}))
    there(cloud, "notes.md").unlink()
    cloud.local("notes.md", "two")

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")


def test_a_replacement_note_says_nothing_while_the_cloud_has_the_file(cloud: Cloud) -> None:
    first_push(cloud)
    note = cloud.store / ".mcc" / "sync" / "viajes.replacing.json"
    write(note, json.dumps({"notes.md": sha(b"one")}))
    cloud.local("notes.md", "two")

    data = pushed(cloud)

    assert [(f["path"], f["action"]) for f in data["plan"]["files"]] == [("notes.md", "replace")]


def test_a_plan_does_not_write_the_base_for_what_is_equal(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "same")
    cloud.remote("notes.md", "same")

    assert push(cloud, execute=False)[0] == 0

    assert not (cloud.store / ".mcc").exists() or not (cloud.store / ".mcc" / "sync").exists()


def test_a_file_withheld_for_a_key_is_told_and_holds_its_video(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local(f"{VIDEO}/script.md", f"di {KEY}")
    cloud.local(f"{VIDEO}/video.json", "{}")
    cloud.local("videos/20261202-otro/video.json", "{}")
    cloud.local("ajustes.yml", f"token: {KEY}")
    cloud.local("largo.txt", "word " * (2 * 1024 * 1024) + KEY)
    withheld = ["ajustes.yml", "largo.txt", f"{VIDEO}/script.md"]

    plan = push(cloud, "--new-folder", execute=False)[1]
    exit_code, document = push(cloud, "--new-folder")

    assert exit_code == 0
    for found in (plan, document):
        assert "SYNC_FILE_WITHHELD" in codes(found)
        assert found["data"]["withheld"] == withheld
        assert pending(found["data"]) == {f"{VIDEO}/video.json": "withheld_reference"}
        assert KEY not in json.dumps(found)
    assert not there(cloud, f"{VIDEO}/video.json").exists()
    assert there(cloud, "videos/20261202-otro/video.json").is_file()
    assert there(cloud, "project.yaml").is_file()
    for path in withheld:
        assert not there(cloud, path).exists()
    text = cloud.mcc("sync", "push", "--project", "viajes", "--human").stdout
    assert all(path in text for path in withheld)
    assert KEY not in text


def test_only_the_copies_of_this_project_are_cleaned_and_only_by_a_run(cloud: Cloud) -> None:
    first_push(cloud)
    outgoing = cloud.store / ".mcc" / "outgoing"
    mine = write(outgoing / "viajes.cut", "half")
    other = write(outgoing / "viajes-dos.cut", "half")

    pushed(cloud, execute=False)
    assert mine.exists()
    pushed(cloud)

    assert not mine.exists()
    assert other.exists()


def test_a_copy_to_upload_is_never_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "a.md", "first")
    tree = LocalTree(str(tmp_path))
    monkeypatch.setattr(local_tree, "uuid4", lambda: uuid.UUID(int=1))
    staged = tree.stage(("a.md",), "a.md", "viajes")
    write(tmp_path / "a.md", "second")

    with pytest.raises(FileExistsError):
        tree.stage(("a.md",), "a.md", "viajes")

    assert Path(staged.source).read_bytes() == b"first"


def alive(pid: int) -> bool:
    try:
        status = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return status.rpartition(")")[2].split()[0] != "Z"


def gone(pid: int) -> bool:
    deadline = time.monotonic() + 10
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    return not alive(pid)


def hung_push(cloud: Cloud, tmp_path: Path, number: int, *, helper: bool) -> tuple[int, list[int]]:
    """A push stopped by a signal while it uploads; the pids of rclone and of its helper."""
    told = tmp_path / "pids"
    hook(cloud, "copyto", "notes.md", hang=str(told), helper=helper)
    env = {
        name: value for name, value in os.environ.items() if not name.startswith(("MCC_", "XDG_"))
    }
    env |= {"HOME": str(cloud.home), "PATH": cloud.path, "MCC_CONTENT_ROOT": str(cloud.store)}
    process = subprocess.Popen(
        [MCC, "sync", "push", "--project", "viajes", "--execute"],
        cwd=cloud.home,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while not told.exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        process.send_signal(number)
        return process.wait(30), json.loads(told.read_text())
    finally:
        process.kill()


linux = pytest.mark.skipif(sys.platform != "linux", reason="reads /proc and needs prctl")


@linux
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
def test_a_signal_that_ends_mcc_stops_rclone_and_what_it_started(
    cloud: Cloud, tmp_path: Path, number: int
) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")

    code, pids = hung_push(cloud, tmp_path, number, helper=True)

    assert code == -number
    assert all(gone(pid) for pid in pids)


@linux
def test_a_killed_mcc_takes_rclone_with_it(cloud: Cloud, tmp_path: Path) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")

    code, pids = hung_push(cloud, tmp_path, signal.SIGKILL, helper=False)

    assert code == -signal.SIGKILL
    assert gone(pids[0])


@linux
def test_what_is_left_of_a_killed_push_keeps_the_next_one_out(cloud: Cloud, tmp_path: Path) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    _, pids = hung_push(cloud, tmp_path, signal.SIGKILL, helper=True)
    before = uploads(cloud)
    try:
        exit_code, document = push(cloud)

        assert document["error"]["code"] == "WRITE_LOCKED", exit_code
        assert uploads(cloud) == before
        assert push(cloud, execute=False)[0] == 0
    finally:
        for pid in pids:
            with suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)

    assert gone(pids[1])
    assert pushed(cloud)["uploaded"] == ["notes.md"]
    assert list((cloud.store / ".mcc" / "outgoing").iterdir()) == []


def test_a_paid_job_whose_number_looks_like_a_key_stays_without_stopping_the_rest(
    cloud: Cloud,
) -> None:
    """Bug 9: it keeps the number of its provider, and only it stays on this machine."""
    cloud.connect()
    number = "EA" + "A0F3B9C1D7E5A2B4C6D8"
    job = "library/generated/gen_" + "0" * 26 + "/job.json"
    cloud.local(job, json.dumps({"remote_id": number}))

    exit_code, document = push(cloud, "--new-folder")

    assert exit_code == 0, document
    assert "SYNC_FILE_WITHHELD" in codes(document)
    assert document["data"]["withheld"] == [job] and pending(document["data"]) == {}
    assert number not in json.dumps(document)
    assert not there(cloud, job).exists() and there(cloud, "project.yaml").is_file()
