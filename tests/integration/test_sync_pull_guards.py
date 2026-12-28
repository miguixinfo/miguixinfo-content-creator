"""What `pull` must not let a cloud that others can write do (INV-5, INV-6, INV-12)."""

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcc.integrations.api import reserve_budget
from mcc.shared.api import CommandError
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application.book import held
from mcc.storage.application.sensitive import changed_fields
from mcc.storage.domain.compare import Base, FileState
from mcc.workspace.api import project_hold, send_permission, store_lock
from tests.integration import test_approval as approvals
from tests.integration import test_project_state as state
from tests.integration.test_project import store
from tests.integration.test_sync_pull import failed, pull, pulled, second_machine, synced
from tests.integration.test_sync_push import VIDEO, here, pending, pushed, sha, there
from tests.integration.test_sync_status import KEY, REMOTE, Cloud, cloud, write
from tests.support.clock import skip_lock_waits
from tests.unit.test_sync_pull_properties import FolderCloud, Machine, in_cloud

__all__ = ["cloud", "store"]

machine = state.machine
PERMISSIONS = "SYNC_PERMISSIONS_CHANGE"


@pytest.fixture
def folder_cloud(tmp_path: Path) -> FolderCloud:
    return FolderCloud(tmp_path / "folder-cloud")


@pytest.fixture
def one(tmp_path: Path, folder_cloud: FolderCloud) -> Machine:
    return Machine(tmp_path / "one", "one", folder_cloud)


def files_of(folder: Path) -> dict[str, bytes]:
    return {
        f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*") if f.is_file()
    }


@pytest.mark.parametrize("case", ["grows_during_pull", "no_final_newline"])
def test_a_withdrawn_approval_is_not_sendable_after_an_incomplete_pull(
    machine: state.Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    video_id, render_id = approvals.reviewed(machine)
    approvals.standing(machine)
    mine = tmp_path / "mine"
    shutil.copytree(machine.store, mine)
    # The other machine approves by standing authorization, takes it back and pushes.
    machine.ok(*approvals.approve(video_id, render_id, by="standing"))
    approvals.revoke(machine)
    drive = FolderCloud(tmp_path / "drive")
    shutil.copytree(machine.folder(), drive.root / "projects" / "uno")
    (log,) = (drive.root / "projects" / "uno" / "events").iterdir()
    if case == "no_final_newline":
        log.write_bytes(log.read_bytes()[:-1])
    else:
        deliver = drive.download

        def growing(folder: str, path: str) -> Iterator[bytes]:
            if path.startswith("events/"):
                log.write_bytes(log.read_bytes() + log.read_bytes().splitlines(True)[-1])
            return deliver(folder, path)

        drive.download = growing  # type: ignore[method-assign]
    seen = {
        path: FileState(sha(content), len(content))
        for path, content in files_of(mine / "projects" / "uno").items()
    }
    LocalTree(str(mine)).write_base("uno", Base(REMOTE, 1, seen))
    puller = Machine(mine, "m1", drive)
    monkeypatch.setattr("tests.unit.test_sync_pull_properties.UNIT", "uno")

    with pytest.raises(CommandError) as failure:
        puller.pull()

    assert failure.value.code == "REVISION_CONFLICT"
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(mine))
    answer = send_permission("uno", video_id, "insta", control=lambda folder, render: True)
    assert not answer.allowed


def cloud_edit(cloud: Cloud, path: str, old: str, new: str) -> None:
    text = there(cloud, path).read_text("utf-8")
    assert old in text
    there(cloud, path).write_text(text.replace(old, new), encoding="utf-8")


def test_a_change_of_permissions_is_said_in_the_plan_and_in_the_result(cloud: Cloud) -> None:
    synced(cloud)
    args = ("project", "set-budget", "viajes", "--provider", "elevenlabs", "--unit", "credits")
    assert cloud.run(*args, "--daily", "5", "--monthly", "50", "--source", "msg-1")[0] == 0
    pushed(cloud)
    cloud_edit(cloud, "project.yaml", "daily: 5", "daily: 9000")
    cloud_edit(cloud, "project.yaml", REMOTE, "mccdrive:otra")
    event = {"host_id": "other", "type": "video.approved", "secret": KEY[:2]}
    cloud.remote("events/20261224-other.jsonl", json.dumps(event) + "\n")
    line = {"host_id": "other", "kind": "approved"}
    cloud.remote("spend/202612-other.jsonl", json.dumps(line) + "\n")

    expected = [
        {"path": "events/20261224-other.jsonl", "fields": ["events.video.approved"]},
        {"path": "project.yaml", "fields": ["budgets", "sync.remote"]},
        {"path": "spend/202612-other.jsonl", "fields": ["spend.approved"]},
    ]
    for execute in (False, True):
        exit_code, document = pull(cloud, execute=execute)
        assert exit_code == 0, document
        assert document["data"]["permission_changes"] == expected
        assert PERMISSIONS in [w["code"] for w in document["warnings"]]
        assert "9000" not in json.dumps(document["data"]["permission_changes"])
    # The remote that arrived is the one in use now: the plan said so before.
    assert here(cloud, "project.yaml").read_text("utf-8").count("mccdrive:otra") == 1


def test_what_counts_as_a_change_of_permissions() -> None:
    def parse(path: str, content: bytes) -> object:
        return json.loads(content)

    def fields(path: str, before: object, after: object) -> list[str]:
        old = None if before is None else json.dumps(before).encode()
        return changed_fields(path, old, json.dumps(after).encode(), parse, "me")

    account = {"handle": "a", "publishing": {"enabled": False, "runner": "cloud"}}
    on = {"handle": "a", "publishing": {"enabled": True, "runner": "cloud"}}
    path = "accounts/insta/account.yaml"
    assert fields(path, account, on) == ["publishing.enabled"]
    assert fields(path, account, account | {"handle": "b"}) == ["accounts"]
    assert fields(path, None, on) == ["publishing.enabled", "accounts"]
    project = {"authorizations": [], "budgets": [], "accounts": [], "sync": {"remote": None}}
    assert fields("project.yaml", project, project | {"name": "x"}) == []
    changed = project | {"authorizations": [1], "accounts": ["insta"]}
    assert fields("project.yaml", project, changed) == ["authorizations", "accounts"]
    video = "videos/v/video.json"
    assert fields(video, {"approval": None}, {"approval": {"a": 1}}) == ["approval"]
    assert fields(video, {"approval": None, "t": 1}, {"approval": None, "t": 2}) == []
    log = "events/20261224-x.jsonl"
    mine = {"host_id": "me", "type": "authorization.granted"}
    theirs = {"host_id": "x", "type": "authorization.revoked"}
    assert changed_fields(log, None, json.dumps(mine).encode(), parse, "me") == []
    assert changed_fields(log, None, json.dumps(theirs).encode(), parse, "me") == []
    granted = json.dumps(theirs | {"type": "authorization.granted"}).encode()
    assert changed_fields(log, granted, granted, parse, "me") == []
    assert changed_fields(log, None, granted, parse, "me") == ["events.authorization.granted"]


@pytest.mark.parametrize("kind", ["released", "settled"])
@pytest.mark.parametrize("forged", ["their_name_in_my_file", "my_name_in_their_file"])
def test_the_ledger_of_another_machine_frees_nothing(
    cloud: Cloud, monkeypatch: pytest.MonkeyPatch, forged: str, kind: str
) -> None:
    cloud.connect()
    args = ("project", "set-budget", "viajes", "--provider", "elevenlabs", "--unit", "credits")
    limits = ("--daily", "1000", "--monthly", "15000", "--source", "msg-1")
    assert cloud.run(*args, *limits)[0] == 0
    monkeypatch.setenv("HOME", str(cloud.home))
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(cloud.store))
    reserve_budget("viajes", "elevenlabs", "credits", 900, "one", "one")
    (ledger,) = here(cloud, "spend").iterdir()
    reserved = json.loads(ledger.read_text("utf-8"))
    close = reserved | {
        "entry_id": "spn_" + "0" * 26,
        "kind": kind,
        "amount": 0,
        "reservation_id": reserved["entry_id"],
    }
    if forged == "their_name_in_my_file":
        ledger.write_text(
            ledger.read_text("utf-8") + json.dumps(close | {"host_id": "other"}) + "\n"
        )
    else:
        write(ledger.parent / f"{ledger.name[:6]}-other.jsonl", json.dumps(close) + "\n")

    with pytest.raises(CommandError) as refused:
        reserve_budget("viajes", "elevenlabs", "credits", 900, "two", "two")

    assert refused.value.code == "MANIFEST_INVALID"


def test_a_first_pull_without_its_manifest_is_a_failure(cloud: Cloud) -> None:
    synced(cloud)
    (log,) = there(cloud, "events").iterdir()
    log.write_bytes(log.read_bytes()[:-1])
    other = second_machine(cloud)

    exit_code, document = pull(other, "--remote", REMOTE)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert "La primera bajada no ha terminado" in document["error"]["message"]
    assert not here(other, "project.yaml").exists()
    assert other.run("project", "show", "viajes")[0] != 0
    log.write_bytes(log.read_bytes() + b"\n")
    pulled(other, "--remote", REMOTE)
    assert here(other, "project.yaml").is_file()


@pytest.mark.parametrize("what", ["video", "project"])
def test_a_video_that_is_being_worked_on_is_skipped(
    cloud: Cloud, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    synced(cloud)
    exit_code, document = cloud.run("video", "create", "uno", "--project", "viajes")
    assert exit_code == 0, document
    (manifest,) = here(cloud, "videos").glob("*/video.json")
    video = f"videos/{manifest.parent.name}"
    cloud.local(f"{video}/voice/take.wav", "old")
    pushed(cloud)
    there(cloud, f"{video}/voice/take.wav").write_bytes(b"new")
    cloud.remote(f"{video}/voice/two.wav", "two")
    cloud.remote("other.md", "x")
    monkeypatch.setenv("HOME", str(cloud.home))
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(cloud.store))
    held_lock: Any = project_hold("viajes")
    if what == "video":
        identifier = json.loads(manifest.read_text("utf-8"))["id"]
        held_lock = store_lock("viajes", f"video/{identifier}", timeout=1)

    skip_lock_waits(monkeypatch)
    with held_lock:
        if what == "video":
            data = failed(cloud, "WRITE_LOCKED")
        else:
            # The project turn is also that of the other files that are written in place.
            exit_code, document = pull(cloud)
            assert (exit_code, document["error"]["code"]) == (5, "WRITE_LOCKED")
            data = document["data"]

    assert pending(data)[f"{video}/voice/take.wav"] == "locked"
    assert pending(data)[f"{video}/voice/two.wav"] == "locked"
    assert here(cloud, f"{video}/voice/take.wav").read_bytes() == b"old"
    assert here(cloud, "other.md").read_bytes() == b"x"
    assert pulled(cloud)["downloaded"] == [f"{video}/voice/take.wav", f"{video}/voice/two.wav"]


@pytest.mark.parametrize(
    "name",
    [
        f"{VIDEO}/Video.json",
        f"{VIDEO}/Publications/insta.json",
        "Spend/202612-x.jsonl",
        "spend/notes.txt",
        "events/sub/20261224-x.jsonl",
        "Events/20261224-x.jsonl",
    ],
)
def test_a_name_that_mcc_does_not_write_is_not_placed(cloud: Cloud, name: str) -> None:
    synced(cloud)
    if name.startswith("Events/"):
        shutil.rmtree(here(cloud, "events"))
        shutil.rmtree(there(cloud, "events"))
    cloud.remote(name, "{}\n")

    data = failed(cloud, "SYNC_CONFLICT")

    assert [(c["path"], c["change"]) for c in data["conflicts"]] == [(name, "unexpected_file")]
    assert not here(cloud, name).exists()


def publication() -> dict[str, Any]:
    fields = [
        "title",
        "privacy",
        "cover_at_s",
        "scheduled_at",
        "experiment",
        "source",
        "post_id",
        "url",
        "published_at",
    ]
    return dict.fromkeys(fields) | {
        "schema_version": 1,
        "publication_id": "pub_" + "0" * 26,
        "video_id": "vid_" + "0" * 26,
        "account_id": "insta",
        "status": "draft",
        "render_id": "rnd_1",
        "sha256": "0" * 64,
        "caption": "c",
        "ai_label": True,
        "attempts": [],
        "imported": False,
    }


def test_a_publication_is_placed_only_if_it_is_valid(cloud: Cloud) -> None:
    synced(cloud)
    cloud.remote(f"{VIDEO}/publications/insta.json", json.dumps(publication()))
    broken = publication() | {"more": 1}
    cloud.remote(f"{VIDEO}/publications/otra.json", json.dumps(broken))

    exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert pending(document["data"]) == {f"{VIDEO}/publications/otra.json": "invalid_publication"}
    assert here(cloud, f"{VIDEO}/publications/insta.json").is_file()
    assert not here(cloud, f"{VIDEO}/publications/otra.json").exists()


@pytest.mark.parametrize("hashed", [True, False])
def test_a_key_in_the_cloud_has_one_outcome_with_or_without_its_hash(
    cloud: Cloud, hashed: bool
) -> None:
    synced(cloud)
    cloud.both(f"{VIDEO}/script.md", "old")
    pushed(cloud)
    there(cloud, f"{VIDEO}/script.md").write_text(f"token = {KEY}", encoding="utf-8")
    if not hashed:
        cloud.fake.configure(no_hash=[f"{VIDEO}/script.md"])

    exit_code, document = pull(cloud)

    data = document["data"]
    assert (exit_code, document["error"]["code"]) == (3, "SYNC_SECRET_FOUND")
    assert pending(data) == {f"{VIDEO}/script.md": "secret_content"}
    assert data["withheld"] == [f"{VIDEO}/script.md"]
    assert "SYNC_FILE_WITHHELD" in [w["code"] for w in data["warnings"]]
    assert here(cloud, f"{VIDEO}/script.md").read_bytes() == b"old"


def test_an_empty_voice_never_enters_the_cache(cloud: Cloud) -> None:
    synced(cloud)
    entry = cloud.fake.root / "contenido" / "shared" / "voice-cache" / "v.json"
    write(entry, "")

    exit_code, document = cloud.run("sync", "pull", "--project", "viajes", "--common", "--execute")

    assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED")
    assert not (cloud.store / "shared" / "voice-cache" / "v.json").exists()


def test_the_cloud_is_asked_again_before_placing(one: Machine, folder_cloud: FolderCloud) -> None:
    in_cloud(folder_cloud, "a.md", b"new")
    deliver = folder_cloud.download

    def changing(folder: str, path: str) -> Iterator[bytes]:
        yield from deliver(folder, path)
        in_cloud(folder_cloud, "a.md", b"newer")

    folder_cloud.download = changing  # type: ignore[method-assign]

    with pytest.raises(CommandError) as failure:
        one.pull()

    assert failure.value.code == "REVISION_CONFLICT"
    assert not one.path("a.md").exists()


def test_a_plan_does_not_write_the_base(one: Machine, folder_cloud: FolderCloud) -> None:
    one.write("a.md", b"same")
    in_cloud(folder_cloud, "a.md", b"same")
    in_cloud(folder_cloud, "events/20261224-x.jsonl", b"{}\n")

    one.pull(execute=False)

    assert not (one.store / ".mcc").exists()


@pytest.mark.parametrize(
    "path",
    [
        "project.yaml",
        "accounts/insta/account.yaml",
        "videos/v/video.json",
        "videos/v/publications/insta.json",
    ],
)
def test_no_manifest_travels_while_a_log_is_missing(path: str) -> None:
    assert held(path, {"events/20261224-x.jsonl": "changed_remote"})
    assert held(path, {"spend/202612-x.jsonl": "unterminated_line"})
    assert held(path, {}, ["events/20261224-x.jsonl"])
    assert not held("videos/v/render.mp4", {"events/20261224-x.jsonl": "changed_remote"})
    assert not held(path, {"videos/w/metrics.jsonl": "unterminated_line"}) or path == "project.yaml"
