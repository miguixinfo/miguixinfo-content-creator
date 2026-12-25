"""E06-REQ-03 and 06: `mcc sync push` end to end, with a folder as the cloud."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from tests.integration.test_project import create, snapshot, store
from tests.integration.test_sync_status import KEY, Cloud, cloud, codes, write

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
    files = {item["path"]: (item["action"], item["size_bytes"]) for item in data["files"]}
    assert files["notes.md"] == ("add", 5)
    assert data["total_bytes"] == sum(size for _, size in files.values())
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

    assert (again["changed"], again["files"]) == (False, [])
    assert uploads(cloud) == order
    assert base(cloud)["revision"] == revision


def test_a_replaced_file_stays_in_versions_every_time(cloud: Cloud) -> None:
    first_push(cloud)
    project = snapshot(cloud.store / "projects")

    for content in ("two", "three"):
        cloud.local("notes.md", content)
        data = pushed(cloud)
        assert [(f["path"], f["action"]) for f in data["files"]] == [("notes.md", "replace")]
        assert re.fullmatch(r"_versions/\d{8}T\d{6}Z-[0-9a-f]{32}", data["versions"])
        kept = cloud.fake.root / BASE / data["versions"] / "projects" / "viajes" / "notes.md"
        assert kept.is_file()

    assert versions(cloud) == [b"one", b"two"]
    assert there(cloud, "notes.md").read_bytes() == b"three"
    assert snapshot(cloud.store / "projects") != project  # the test wrote it, `push` did not


def test_the_upload_commands(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("notes.md", "two")
    data = pushed(cloud)

    copies = [call for call in cloud.fake.calls() if call[0] == "copyto"]
    staged = str(cloud.store / ".mcc" / "outgoing" / "viajes")
    target = "mccdrive:contenido/projects/viajes/notes.md"
    add = next(call for call in copies if call[-1] == target)
    assert add == ["copyto", *FLAGS, "--immutable", "--", staged, target]
    backup = f"--backup-dir=mccdrive:contenido/{data['versions']}/projects/viajes"
    assert copies[-1] == ["copyto", *FLAGS, "--ignore-times", backup, "--", staged, target]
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


@pytest.mark.parametrize(
    "case", ["changed_both", "log", "deleted_changed", "spelling", "duplicate"]
)
def test_any_conflict_copies_nothing_at_all(cloud: Cloud, case: str) -> None:
    first_push(cloud)
    for number in range(10):
        cloud.local(f"new-{number}.md", "n")
    if case == "changed_both":
        cloud.local("notes.md", "mine")
        cloud.remote("notes.md", "theirs")
    elif case == "log":
        cloud.local("spend/202612-h.jsonl", "mine\n")
        cloud.remote("spend/202612-h.jsonl", "theirs, longer\n")
    elif case == "deleted_changed":
        there(cloud, "notes.md").unlink()
        cloud.local("notes.md", "mine")
    elif case == "spelling":
        cloud.remote("Extra.md", "x")
        cloud.local("extra.md", "y")
    else:
        cloud.fake.configure(twice=["notes.md"])
    before = snapshot(cloud.fake.root), base(cloud)

    for execute in (False, True):
        exit_code, document = push(cloud, execute=execute)

        assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
        assert document["data"]["conflicts"]
        assert len(pending(document["data"])) >= 9

    assert (snapshot(cloud.fake.root), base(cloud)) == before


def test_a_log_is_only_replaced_by_its_continuation(cloud: Cloud) -> None:
    first_push(cloud)
    cloud.local("spend/202612-h.jsonl", "1\n")
    pushed(cloud)
    cloud.local("spend/202612-h.jsonl", "1\n2\n")

    pushed(cloud)

    assert there(cloud, "spend/202612-h.jsonl").read_bytes() == b"1\n2\n"
    cloud.local("spend/202612-h.jsonl", "1\n")  # shorter: the other side continues it
    data = pushed(cloud)
    assert data["files"] == []
    assert there(cloud, "spend/202612-h.jsonl").read_bytes() == b"1\n2\n"


def test_an_unfinished_line_waits_and_holds_the_manifest(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("spend/202612-h.jsonl", "1\n2")
    cloud.local(f"{VIDEO}/metrics.jsonl", "{")
    cloud.local(f"{VIDEO}/video.json", "{}")
    cloud.local("notes.md", "n")

    exit_code, document = push(cloud, "--new-folder")

    assert exit_code == 0
    assert "SYNC_LINE_PENDING" in codes(document)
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
    assert pushed(cloud)["files"][0]["action"] == "replace"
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

    assert (data["changed"], data["files"]) == (False, [])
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
    assert pending(document["data"]) == {"notes.md": "not_attempted"}
    assert not there(cloud, "notes.md").exists()
    assert versions(cloud) == [b"one"]
    cloud.fake.configure(fail={})

    data = pushed(cloud)

    assert [(f["path"], f["action"]) for f in data["files"]] == [("notes.md", "add")]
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
