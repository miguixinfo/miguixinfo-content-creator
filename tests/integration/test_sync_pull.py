"""E06-REQ-03 and 06: `mcc sync pull`, and `--common`, end to end with a folder as the cloud."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcc.integrations.api import reserve_budget, settle_grant
from mcc.shared.api import CommandError, exit_code_for
from tests.integration.test_project import create, run, snapshot, store
from tests.integration.test_sync_push import (
    FLAGS,
    VIDEO,
    base,
    here,
    hook,
    pending,
    pushed,
    sha,
    there,
)
from tests.integration.test_sync_status import KEY, REMOTE, Cloud, cloud, codes, write

__all__ = ["cloud", "store"]


def pull(
    cloud: Cloud, *args: str, project_id: str = "viajes", execute: bool = True
) -> tuple[int, dict[str, Any]]:
    flags = ("--execute",) if execute else ()
    return cloud.run("sync", "pull", "--project", project_id, *flags, *args)


def pulled(cloud: Cloud, *args: str, **kwargs: Any) -> dict[str, Any]:
    exit_code, document = pull(cloud, *args, **kwargs)
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]
    return data


def synced(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "one")
    pushed(cloud, "--new-folder")


def versions(cloud: Cloud) -> list[bytes]:
    found = (cloud.store / "_versions").rglob("*")
    return sorted(file.read_bytes() for file in found if file.is_file())


def failed(cloud: Cloud, code: str, exit_code: int = 5, **kwargs: Any) -> dict[str, Any]:
    result, document = pull(cloud, **kwargs)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    data: dict[str, Any] = document["data"]
    return data


def second_machine(cloud: Cloud) -> Cloud:
    """An empty store of another machine, with the same cloud."""
    other = cloud.store.parent / "other"
    (other / "store").mkdir(parents=True)
    second = Cloud(other / "store")
    second.fake, second.path = cloud.fake, cloud.path
    return second


def project_files(store: Path, project_id: str = "viajes") -> dict[str, str]:
    found = snapshot(store / "projects" / project_id)
    return {path: digest for path, digest in found.items() if digest}


def test_the_plan_is_the_default_and_writes_nothing(cloud: Cloud) -> None:
    synced(cloud)
    there(cloud, "notes.md").write_bytes(b"two")
    cloud.remote("new.md", "new")
    before = snapshot(cloud.store), snapshot(cloud.fake.root), snapshot(cloud.home)

    exit_code, document = pull(cloud, execute=False)

    assert exit_code == 0
    data = document["data"]
    assert (data["changed"], document["meta"]["executed"]) == (False, False)
    assert data["plan"] == {
        "files": [
            {"path": "new.md", "action": "add", "size_bytes": 3},
            {"path": "notes.md", "action": "replace", "size_bytes": 3},
        ],
        "total_bytes": 6,
    }
    assert (snapshot(cloud.store), snapshot(cloud.fake.root), snapshot(cloud.home)) == before


def test_replaced_files_keep_their_bytes_and_a_second_run_does_nothing(cloud: Cloud) -> None:
    synced(cloud)
    cloud_side = snapshot(cloud.fake.root)
    for content in (b"two", b"three"):
        there(cloud, "notes.md").write_bytes(content)
        cloud_side = snapshot(cloud.fake.root)
        data = pulled(cloud)
        assert data["downloaded"] == ["notes.md"]
        kept = cloud.store / data["kept"]["notes.md"]
        assert kept.read_bytes() == {b"two": b"one", b"three": b"two"}[content]
        assert here(cloud, "notes.md").read_bytes() == content
        assert base(cloud)["files"]["notes.md"] == {
            "sha256": sha(content),
            "size_bytes": len(content),
        }

    assert versions(cloud) == [b"one", b"two"]
    assert snapshot(cloud.fake.root) == cloud_side
    assert list((cloud.store / ".mcc" / "incoming").iterdir()) == []
    again = pulled(cloud)
    assert (again["changed"], again["plan"]["files"]) == (False, [])
    events = "".join(f.read_text("utf-8") for f in here(cloud, "events").iterdir())
    assert events.count("project.sync_pulled") == 2


def test_the_cloud_is_only_read(cloud: Cloud) -> None:
    synced(cloud)
    there(cloud, "notes.md").write_bytes(b"two")
    start = len(cloud.fake.calls())

    pulled(cloud)

    calls = cloud.fake.calls()[start:]
    assert {call[0] for call in calls} == {"listremotes", "lsjson", "cat"}
    target = "mccdrive:contenido/projects/viajes/notes.md"
    assert ["cat", *FLAGS, "--", target] in calls


def test_a_first_pull_gives_the_same_project(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "n")
    exit_code, document = cloud.run("video", "create", "uno", "--project", "viajes")
    assert exit_code == 0, document
    cloud.local("spend/202612-h.jsonl", "{}\n")
    pushed(cloud, "--new-folder")
    other = second_machine(cloud)
    before = snapshot(other.store)

    plan = pulled(other, "--remote", REMOTE, execute=False)

    assert snapshot(other.store) == before
    assert plan["plan"]["files"][-1]["path"] == "project.yaml"
    data = pulled(other, "--remote", REMOTE)
    assert data["downloaded"][-1] == "project.yaml"
    assert data["downloaded"][0].startswith("events/")
    original, copy = project_files(cloud.store), project_files(other.store)
    assert {path: copy[path] for path in original} == original
    assert len(copy) == len(original) + 1  # what this machine noted
    identity = json.loads((other.store / "store.json").read_text("utf-8"))["store_id"]
    assert identity != json.loads((cloud.store / "store.json").read_text("utf-8"))["store_id"]
    exit_code, document = run(other.store, "project", "validate", "viajes")
    assert exit_code == 0, document
    assert pulled(other)["changed"] is False
    exit_code, document = pull(other, "--remote", REMOTE)
    assert document["error"]["code"] == "ALREADY_EXISTS"


def test_a_first_pull_leaves_other_projects_and_secrets_stay_out(cloud: Cloud) -> None:
    synced(cloud)
    cloud.remote("key.md", f"token = {KEY}")
    cloud.remote(f"{VIDEO}/notes.md", f"token = {KEY}")
    cloud.remote(f"{VIDEO}/video.json", "{}")
    other = second_machine(cloud)
    create(other.store, "cocina")
    neighbour = snapshot(other.store / "projects" / "cocina")

    exit_code, document = pull(other, "--remote", REMOTE)

    assert exit_code == 3, document
    assert KEY not in json.dumps(document)
    assert snapshot(other.store / "projects" / "cocina") == neighbour
    assert not here(other, "project.yaml").exists()
    assert not here(other, "key.md").exists()


def test_a_first_pull_of_nothing_creates_nothing(cloud: Cloud) -> None:
    synced(cloud)

    exit_code, document = pull(cloud, "--remote", REMOTE, project_id="otro")

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_REMOTE_ABSENT")
    assert not (cloud.store / "projects" / "otro").exists()


@pytest.mark.parametrize("case", ["broken", "newer", "another", "video"])
def test_an_invalid_manifest_of_the_cloud_copies_nothing(cloud: Cloud, case: str) -> None:
    synced(cloud)
    text = there(cloud, "project.yaml").read_text("utf-8")
    cloud.remote("new.md", "new")
    if case == "video":
        cloud.remote(f"{VIDEO}/video.json", "{")
    else:
        changed = {
            "broken": "[",
            "newer": text.replace("schema_version: 1", "schema_version: 9"),
            "another": text.replace("project_id: viajes", "project_id: cocina"),
        }[case]
        there(cloud, "project.yaml").write_text(changed, encoding="utf-8")
    before = snapshot(cloud.store / "projects")

    exit_code, document = pull(cloud)

    assert exit_code == 3, document
    assert document["error"]["code"] in ("MANIFEST_INVALID", "SCHEMA_TOO_NEW")
    assert snapshot(cloud.store / "projects") == before


@pytest.mark.parametrize("case", ["log", "own_log", "copy"])
def test_a_conflict_in_the_logs_copies_nothing(cloud: Cloud, case: str) -> None:
    synced(cloud)
    for number in range(3):
        cloud.remote(f"new-{number}.md", "new")
    if case == "log":
        cloud.local("spend/202612-x.jsonl", "mine\n")
        cloud.remote("spend/202612-x.jsonl", "theirs\nlonger\n")
    elif case == "own_log":
        (event,) = here(cloud, "events").iterdir()
        line = event.read_bytes()
        there(cloud, f"events/{event.name}").write_bytes(line + line)
    else:
        cloud.remote("spend/202612-x (1).jsonl", "x\n")
    before = snapshot(cloud.store)

    for execute in (False, True):
        data = failed(cloud, "SYNC_CONFLICT", execute=execute)
        assert data["downloaded"] == []
        assert data["conflicts"]

    after = snapshot(cloud.store)
    assert after == before, set(after.items()) ^ set(before.items())


@pytest.mark.parametrize("case", ["both", "deleted", "spelling"])
def test_a_conflict_outside_the_videos_stays_and_the_rest_arrives(cloud: Cloud, case: str) -> None:
    """E06-REQ-04.2, which replaces E06-REQ-03.11."""
    synced(cloud)
    cloud.remote("new.md", "new")
    if case == "both":
        cloud.local("notes.md", "mine")
        there(cloud, "notes.md").write_bytes(b"theirs")
    elif case == "deleted":
        here(cloud, "notes.md").unlink()
        there(cloud, "notes.md").write_bytes(b"theirs")
    else:
        cloud.remote("Notes.md", "one")
    before = project_files(cloud.store)

    data = failed(cloud, "SYNC_CONFLICT")

    assert data["conflicts"] and data["downloaded"] == ["new.md"]
    after = project_files(cloud.store)
    # The history gains the note of what arrived.
    assert {p: after[p] for p in before if not p.startswith("events/")} == {
        p: digest for p, digest in before.items() if not p.startswith("events/")
    }


def test_a_repeated_name_of_drive_is_a_conflict(cloud: Cloud) -> None:
    synced(cloud)
    cloud.remote("new.md", "new")
    cloud.fake.configure(twice=["notes.md"])

    failed(cloud, "SYNC_CONFLICT")

    assert not here(cloud, "new.md").exists()


def test_a_folder_that_has_gone_stops_the_pull(cloud: Cloud) -> None:
    synced(cloud)
    (cloud.fake.root / "contenido").rename(cloud.fake.root / "gone")

    for execute in (False, True):
        failed(cloud, "SYNC_REMOTE_ABSENT", execute=execute)


def test_originals_and_deletions_are_never_touched(cloud: Cloud) -> None:
    create(cloud.store, "viajes")
    args = ("project", "set-sync", "viajes", "--remote", REMOTE, "--include-raw", "--source", "m")
    assert cloud.run(*args)[0] == 0
    cloud.local("library/raw/clip.mp4", "original")
    cloud.local("gone-there.md", "kept")
    cloud.local("gone-here.md", "gone")
    pushed(cloud, "--new-folder")
    there(cloud, "library/raw/clip.mp4").write_bytes(b"edited")
    cloud.remote("library/raw/other.mp4", "another")
    there(cloud, "gone-there.md").unlink()
    here(cloud, "gone-here.md").unlink()

    exit_code, document = pull(cloud)

    assert exit_code == 0, document
    assert document["data"]["kept_originals"] == ["library/raw/clip.mp4"]
    assert "ORIGINAL_NOT_REPLACED" in codes(document)
    assert here(cloud, "library/raw/clip.mp4").read_bytes() == b"original"
    assert here(cloud, "library/raw/other.mp4").read_bytes() == b"another"
    assert here(cloud, "gone-there.md").read_bytes() == b"kept"
    assert not here(cloud, "gone-here.md").exists()


def test_a_key_in_a_changed_file_is_not_placed(cloud: Cloud) -> None:
    synced(cloud)
    cloud.both(f"{VIDEO}/script.md", "old")
    cloud.both(f"{VIDEO}/video.json", "{}")
    pushed(cloud)
    there(cloud, f"{VIDEO}/script.md").write_text(f"token = {KEY}", encoding="utf-8")

    exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_SECRET_FOUND")
    assert pending(document["data"]) == {f"{VIDEO}/script.md": "secret_content"}
    assert KEY not in json.dumps(document)
    assert here(cloud, f"{VIDEO}/script.md").read_bytes() == b"old"
    assert base(cloud)["files"][f"{VIDEO}/script.md"]["sha256"] == sha(b"old")


def test_a_byte_altered_on_the_way_and_what_depends_on_it(cloud: Cloud) -> None:
    synced(cloud)
    cloud.remote(f"{VIDEO}/render.bin", "render")
    cloud.remote("other.md", "x")
    # It changes between the listing and the download.
    hook(cloud, "cat", "render.bin", write={str(there(cloud, f"{VIDEO}/render.bin")): "rendeX"})

    exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert pending(document["data"]) == {f"{VIDEO}/render.bin": "changed_remote"}
    assert not here(cloud, f"{VIDEO}/render.bin").exists()
    assert here(cloud, "other.md").read_bytes() == b"x"
    assert f"{VIDEO}/render.bin" not in base(cloud)["files"]


@pytest.mark.parametrize("case", ["replace", "add"])
def test_a_file_that_changes_here_after_the_plan_stays(cloud: Cloud, case: str) -> None:
    synced(cloud)
    name = "notes.md" if case == "replace" else "new.md"
    cloud.remote(name, "theirs")
    hook(cloud, "cat", name, write={str(here(cloud, name)): "mine, later"})

    data = failed(cloud, "REVISION_CONFLICT")

    assert pending(data) == {name: "changed_local"}
    assert here(cloud, name).read_bytes() == b"mine, later"
    assert base(cloud)["files"].get(name, {}).get("sha256") != sha(b"theirs")


def test_an_unfinished_line_is_left_for_later(cloud: Cloud) -> None:
    synced(cloud)
    cloud.remote("spend/202612-x.jsonl", "a\nb")

    exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert pending(document["data"]) == {"spend/202612-x.jsonl": "unterminated_line"}
    assert "SYNC_LINE_PENDING" in [w["code"] for w in document["data"]["warnings"]]
    assert not here(cloud, "spend/202612-x.jsonl").exists()


@pytest.mark.parametrize("what", ["folder", "file", "twin"])
def test_a_link_or_a_twin_in_the_way_is_refused(cloud: Cloud, what: str) -> None:
    synced(cloud)
    outside = cloud.store.parent / "outside"
    outside.mkdir()
    write(outside / "a.md", "safe")
    name = "sub/a.md"
    cloud.remote(name, "theirs")
    target = here(cloud, "sub")
    if what == "folder":
        hook(cloud, "cat", name, write={str(here(cloud, "marker")): ""})
        target.symlink_to(outside)
    elif what == "file":
        target.mkdir()
        (target / "a.md").symlink_to(outside / "a.md")
    else:
        hook(cloud, "cat", name, write={str(here(cloud, "Sub/b.md")): "mine"})

    exit_code, document = pull(cloud)

    assert (outside / "a.md").read_bytes() == b"safe"
    if what == "twin":
        assert exit_code != 0, document
        assert pending(document["data"]) == {name: "name_clash"}
        assert not target.exists()
    else:
        assert document["data"]["plan"]["files"] == []


def test_killed_just_before_the_rename(cloud: Cloud) -> None:
    synced(cloud)
    there(cloud, "notes.md").write_bytes(b"two")
    code = (
        "import os, signal, sys\n"
        "from mcc.cli.wiring import main\n"
        "def die(*args, **kwargs):\n"
        "    if 'dst_dir_fd' in kwargs and args[1] == 'notes.md':\n"
        "        os.kill(os.getpid(), signal.SIGKILL)\n"
        "    return real(*args, **kwargs)\n"
        "real, os.replace = os.replace, die\n"
        "sys.argv = ['mcc', 'sync', 'pull', '--project', 'viajes', '--execute']\n"
        "main()\n"
    )
    env = os.environ | {
        "HOME": str(cloud.home),
        "PATH": cloud.path,
        "MCC_CONTENT_ROOT": str(cloud.store),
    }
    for name in ("MCC_STATE_DIR", "XDG_STATE_HOME"):
        env.pop(name, None)

    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=60)

    assert result.returncode == -9, result.stderr
    assert here(cloud, "notes.md").read_bytes() == b"one"
    assert pulled(cloud)["downloaded"] == ["notes.md"]
    assert here(cloud, "notes.md").read_bytes() == b"two"
    assert versions(cloud) == [b"one", b"one"]
    assert list((cloud.store / ".mcc" / "incoming").iterdir()) == []


@pytest.mark.parametrize("number", [0, 1, 2, 3])
def test_a_first_pull_interrupted_at_every_download_and_resumed(cloud: Cloud, number: int) -> None:
    cloud.connect()
    cloud.local("a.md", "a")
    cloud.local("b.md", "b")
    pushed(cloud, "--new-folder")
    other = second_machine(cloud)
    # The first `cat` of the manifest only reads it.
    cloud.fake.configure(
        hooks=[{"command": "cat", "match": "viajes", "kill": True, "skip": number + 1}]
    )

    result = other.mcc("sync", "pull", "--project", "viajes", "--remote", REMOTE, "--execute")
    assert result.returncode == -9
    assert not here(other, "project.yaml").exists()

    pulled(other, "--remote", REMOTE)
    original, copy = project_files(cloud.store), project_files(other.store)
    assert {path: copy[path] for path in original} == original


def test_common_travels_and_voices_are_only_added(cloud: Cloud) -> None:
    synced(cloud)
    voices = cloud.store / "shared" / "voice-cache"
    theirs = cloud.fake.root / "contenido" / "shared" / "voice-cache"
    write(voices / "both.json", "mine")
    write(voices / "mine.json", "paid")
    write(theirs / "both.json", "theirs")
    write(theirs / "new.json", "other")

    exit_code, document = pull(cloud, execute=False)
    assert "COMMON_NOT_SYNCED" in codes(document)
    assert "Faltan 1 voces" in document["warnings"][0]["message"]

    exit_code, document = cloud.run(
        "sync", "push", "--project", "viajes", "--common", "--new-folder", "--execute"
    )
    assert exit_code == 0, document
    assert document["data"]["uploaded"] == ["shared/voice-cache/mine.json"]
    data = pulled(cloud, "--common")

    assert data["downloaded"] == ["shared/voice-cache/new.json"]
    assert (voices / "both.json").read_bytes() == b"mine"
    assert (theirs / "both.json").read_bytes() == b"theirs"
    # Deleted by hand on either side: it comes back.
    (voices / "new.json").unlink()
    (theirs / "mine.json").unlink()
    assert pulled(cloud, "--common")["downloaded"] == ["shared/voice-cache/new.json"]
    exit_code, document = cloud.run("sync", "push", "--project", "viajes", "--common", "--execute")
    assert document["data"]["uploaded"] == ["shared/voice-cache/mine.json"], document
    assert versions(cloud) == []


def test_an_account_is_replaced_with_its_copy_and_checked(cloud: Cloud) -> None:
    synced(cloud)
    args = ("account", "create", "insta", "--platform", "instagram", "--handle", "@yo")
    exit_code, document = cloud.run(
        *args, "--credential-ref", "INSTAGRAM_MAIN", "--timezone", "Europe/Madrid"
    )
    assert exit_code == 0, document
    push = ("sync", "push", "--project", "viajes", "--common", "--new-folder", "--execute")
    assert cloud.run(*push)[0] == 0
    remote = cloud.fake.root / "contenido" / "accounts" / "insta" / "account.yaml"
    local = cloud.store / "accounts" / "insta" / "account.yaml"
    old = local.read_bytes()
    remote.write_bytes(old.replace(b"@yo", b"@tu"))

    data = pulled(cloud, "--common")

    assert data["downloaded"] == ["accounts/insta/account.yaml"]
    assert local.read_bytes() == remote.read_bytes()
    assert versions(cloud) == [old]
    remote.write_bytes(old.replace(b"account_id: insta", b"account_id: other"))
    exit_code, document = pull(cloud, "--common")
    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert local.read_bytes() != remote.read_bytes()


def test_usage_and_the_text_for_a_person(cloud: Cloud) -> None:
    synced(cloud)
    there(cloud, "notes.md").write_bytes(b"two")

    exit_code, document = pull(cloud, "--common", "--remote", REMOTE)
    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")
    result = cloud.mcc("sync", "pull", "--project", "viajes", "--human")
    assert "replace notes.md" in result.stdout
    create(cloud.store, "sin")
    exit_code, document = pull(cloud, project_id="sin")
    assert document["error"]["code"] == "SYNC_NOT_CONFIGURED"


def test_the_spend_of_two_machines_adds_up_against_the_cap(
    cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    cloud.connect()
    args = ("project", "set-budget", "viajes", "--provider", "elevenlabs", "--unit", "credits")
    limits = ("--daily", "1000", "--monthly", "15000", "--source", "msg-1")
    assert cloud.run(*args, *limits)[0] == 0
    pushed(cloud, "--new-folder")
    other = second_machine(cloud)
    pulled(other, "--remote", REMOTE)

    def on(machine: Cloud) -> None:
        for name in [n for n in os.environ if n.startswith(("MCC_", "XDG_"))]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(machine.home))
        monkeypatch.setenv("MCC_CONTENT_ROOT", str(machine.store))

    def spend(machine: Cloud, amount: int, request: str) -> None:
        on(machine)
        grant = reserve_budget("viajes", "elevenlabs", "credits", amount, request, request)
        settle_grant(grant, amount)

    spend(cloud, 700, "one")
    spend(other, 700, "two")
    pushed(cloud)
    pushed(other)
    pulled(cloud)

    with pytest.raises(CommandError) as refused:
        spend(cloud, 1, "three")

    assert exit_code_for(refused.value.code) == 6
    status = cloud.run("budget", "status", "--project", "viajes")[1]["data"]
    assert status["items"][0]["day"]["spent"] == 1400


def test_a_cloud_that_fails_half_way_leaves_the_whole_list(cloud: Cloud) -> None:
    synced(cloud)
    for name in ("a.md", "b.md", "c.md"):
        cloud.remote(name, "new")
    cloud.fake.configure(fail={"cat": {"match": "b.md", "code": 1}})

    exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")
    assert document["data"]["downloaded"] == ["a.md"]
    assert pending(document["data"]) == {"b.md": "not_attempted", "c.md": "not_attempted"}
    assert not here(cloud, "b.md").exists()
    assert list((cloud.store / ".mcc" / "incoming").iterdir()) == []
