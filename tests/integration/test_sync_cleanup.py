"""E06-REQ-10: `mcc sync cleanup` and `mcc project set-cleanup`, with a folder as the cloud.

The command runs in this process so that its clock can be fixed.
"""

import hashlib
import json
import os
import random
import shutil
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.cli.wiring import create_app, execute
from mcc.shared.api import Actor, Event
from mcc.storage import wiring as storage
from mcc.storage.application.status import look
from mcc.workspace.adapters.outbound.events import FileEventLog
from tests.integration.test_project import manifest, run, snapshot, store
from tests.integration.test_sync_status import KEY, REMOTE, Cloud, write
from tests.integration.test_video import APPROVAL
from tests.support.contracts import assert_contract

__all__ = ["store"]

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone(timedelta(hours=1)))
ACCOUNT = "canal"
READS = {"listremotes", "lsjson", "cat"}


class Machine:
    def __init__(
        self,
        cloud: Cloud,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.cloud = cloud
        self.capsys = capsys
        for name in list(os.environ):
            if name.startswith(("MCC_", "XDG_", "RCLONE_")):
                monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(cloud.home))
        monkeypatch.setenv("TMPDIR", str(cloud.home))
        monkeypatch.setenv("PATH", cloud.path)
        monkeypatch.setenv("MCC_CONTENT_ROOT", str(cloud.store))
        monkeypatch.chdir(cloud.home)
        monkeypatch.setattr(storage, "_now", lambda: NOW)
        self.monkeypatch = monkeypatch

    def order(self, *args: str) -> tuple[int, dict[str, Any]]:
        self.capsys.readouterr()
        exit_code = execute(create_app(), args)
        document: dict[str, Any] = json.loads(self.capsys.readouterr().out)
        assert_contract(document, exit_code)
        return exit_code, document

    def cleanup(self, *args: str) -> dict[str, Any]:
        exit_code, document = self.order("sync", "cleanup", "--project", "viajes", *args)
        assert exit_code == 0, document
        data: dict[str, Any] = document["data"]
        return data

    def video(
        self,
        slug: str,
        *days: float,
        renders: dict[str, str] | None = None,
        status: str = "archived",
        publication: dict[str, Any] | None = None,
    ) -> str:
        """A video with its renders, one publication per age, and the same on both sides."""
        renders = renders or {"v001.mp4": f"the render of {slug}"}
        exit_code, document = self.cloud.run(
            "video", "create", slug, "--project", "viajes", "--date", "20261101"
        )
        assert exit_code == 0, document
        folder = f"videos/20261101-{slug}"
        path = self.cloud.store / "projects" / "viajes" / folder / "video.json"
        content = json.loads(path.read_text("utf-8"))
        content["status"] = status
        content["approval"] = APPROVAL if status == "approved" else None
        content["renders"] = [
            {
                "render_id": f"rnd-{number}",
                "kind": "final",
                "version": number,
                "path": f"renders/{name}",
                "sha256": digest(text),
                "duration_s": 10.0,
            }
            for number, (name, text) in enumerate(renders.items(), 1)
        ]
        self.both(f"{folder}/video.json", json.dumps(content))
        for name, text in renders.items():
            self.both(f"{folder}/renders/{name}", text)
        first = next(iter(renders.values()))
        for number, age in enumerate(days):
            account = f"{ACCOUNT}-{number}" if number else ACCOUNT
            self.publish(folder, content["id"], account, age, first, publication or {})
        return str(content["id"])

    def publish(
        self,
        folder: str,
        video_id: str,
        account: str,
        age: float,
        text: str,
        changes: dict[str, Any],
    ) -> None:
        at = (NOW - timedelta(days=age)).isoformat()
        document = {
            "schema_version": 1,
            "publication_id": f"pub_{'0' * 26}",
            "video_id": video_id,
            "account_id": account,
            "status": "published",
            "render_id": "rnd-1",
            "sha256": digest(text),
            "caption": "Hola",
            "title": None,
            "privacy": None,
            "ai_label": True,
            "cover_at_s": None,
            "scheduled_at": at,
            "experiment": None,
            "source": None,
            "attempts": [],
            "post_id": "post-1",
            "url": None,
            "published_at": at,
            "imported": False,
        } | changes
        self.both(f"{folder}/publications/{account}.json", json.dumps(document))

    def both(self, path: str, content: str | bytes) -> None:
        self.cloud.both(path, content)

    def settle(self) -> None:
        """What was written here by the orders, manifest and history, is in the cloud too."""
        self.cloud.manifest_copied()


def digest(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


@pytest.fixture
def machine(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Machine:
    cloud = Cloud(store)
    cloud.connect()
    return Machine(cloud, monkeypatch, capsys)


def titles(data: dict[str, Any], group: str = "recommended") -> list[str]:
    return [item["title"] for item in data[group]]


def reasons(data: dict[str, Any]) -> dict[str, list[str]]:
    return {item["title"]: item["reasons"] for item in data["not_recommended"]}


def test_published_two_weeks_ago_or_more_and_identical(machine: Machine) -> None:
    machine.video("trece", 13)
    fourteen = machine.video("catorce", 14)
    machine.video("cuarenta", 40, 30, renders={"v001.mp4": "final"})
    machine.both("videos/20261101-cuarenta/renders/v001-proxy.mp4", "the proxy")
    machine.video("sin-publicar")
    machine.settle()

    data = machine.cleanup()

    assert (data["configured"], data["after_days"], data["next_cursor"]) == (True, 14, None)
    assert titles(data) == ["catorce", "cuarenta"]
    assert reasons(data) == {"trece": ["too_recent"]}
    first, second = data["recommended"]
    assert first["video_id"] == fourteen
    assert first["accounts"] == [ACCOUNT]
    assert first["published_at"] == (NOW - timedelta(days=14)).isoformat()
    assert first["files"] == [
        {"path": "videos/20261101-catorce/renders/v001.mp4", "size_bytes": 21}
    ]
    assert first["bytes"] == 21
    assert "14 días" in first["reason"]
    assert second["accounts"] == [ACCOUNT, f"{ACCOUNT}-1"]
    assert second["bytes"] == len("final") + len("the proxy")
    assert data["summary"] == {"videos": 2, "bytes": 21 + second["bytes"]}


def test_it_only_reads(machine: Machine) -> None:
    machine.video("viejo", 40)
    machine.settle()
    # A file that the cloud gives no hash for is read, and nothing more.
    machine.cloud.fake.configure(no_hash=["videos/20261101-viejo/renders/v001.mp4"])
    cloud = machine.cloud
    (cloud.home / ".local" / "state").mkdir(parents=True, exist_ok=True)
    before = snapshot(cloud.store), snapshot(cloud.fake.root)
    seen = len(cloud.fake.calls())

    assert titles(machine.cleanup()) == ["viejo"]

    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    commands = {call[0] for call in cloud.fake.calls()[seen:]}
    assert commands == READS


def test_without_a_cloud_and_with_nothing_to_recommend(machine: Machine) -> None:
    exit_code, document = machine.order("project", "create", "cocina", "--kind", "generated")
    assert exit_code == 0, document

    exit_code, document = machine.order("sync", "cleanup", "--project", "cocina")

    assert exit_code == 0
    empty = {"videos": 0, "bytes": 0}
    assert document["data"] == {
        "configured": False,
        "after_days": 14,
        "summary": empty,
        "recommended": [],
        "not_recommended": [],
        "next_cursor": None,
    }
    data = machine.cleanup()
    assert (data["configured"], data["recommended"], data["summary"]) == (True, [], empty)


def test_each_project_says_after_how_many_days(machine: Machine) -> None:
    machine.video("catorce", 14)
    machine.video("cuarenta", 40)

    exit_code, document = machine.order("project", "set-cleanup", "viajes", "--after-days", "30")
    assert (exit_code, document["data"]["changed"]) == (0, True), document
    machine.settle()

    data = machine.cleanup()
    assert (data["after_days"], titles(data)) == (30, ["cuarenta"])
    content = yaml.safe_load(manifest(machine.cloud.store, "viajes").read_text("utf-8"))
    assert (content["schema_version"], content["sync"]["cleanup_after_days"]) == (1, 30)

    again = machine.order("project", "set-cleanup", "viajes", "--after-days", "30")[1]
    assert again["data"]["changed"] is False
    assert run(machine.cloud.store, "project", "set-sync", "viajes", "--off")[0] == 0
    kept = run(machine.cloud.store, "project", "set-sync", "viajes", "--remote", REMOTE)[1]
    assert kept["data"]["project"]["sync"]["cleanup_after_days"] == 30


@pytest.mark.parametrize("value", ["0", "-3", "catorce", "1.5", "", "9999999"])
def test_days_that_are_not_one_or_more_are_refused(machine: Machine, value: str) -> None:
    before = snapshot(machine.cloud.store)

    exit_code, document = machine.order("project", "set-cleanup", "viajes", "--after-days", value)

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert document["error"]["details"]["field"] == "sync.cleanup_after_days"
    assert snapshot(machine.cloud.store) == before


def test_set_cleanup_plans_and_respects_an_archived_project(machine: Machine) -> None:
    order = ("project", "set-cleanup", "viajes", "--after-days", "7")
    before = snapshot(machine.cloud.store)

    exit_code, document = machine.order(*order, "--dry-run")

    assert (exit_code, document["data"]["plan"]) == (0, {"changes": True, "from": "14", "to": "7"})
    assert snapshot(machine.cloud.store) == before
    assert machine.order("project", "archive", "viajes")[0] == 0
    assert machine.order(*order)[0] == 5


def test_a_video_that_is_not_recommended_says_every_reason(machine: Machine) -> None:
    machine.video("dos-motivos", 5, status="review")
    machine.settle()

    data = machine.cleanup()

    assert reasons(data) == {"dos-motivos": ["too_recent", "not_approved"]}
    assert data["summary"] == {"videos": 0, "bytes": 0}


def test_a_copy_that_differs_and_a_render_only_in_the_cloud(machine: Machine) -> None:
    machine.video("distinto", 40)
    machine.video("solo-nube", 40)
    machine.video("bien", 40)
    machine.settle()
    machine.cloud.remote("videos/20261101-distinto/renders/v001.mp4", "the render of distintO")
    (machine.cloud.store / "projects/viajes/videos/20261101-solo-nube/renders/v001.mp4").unlink()

    data = machine.cleanup()

    assert titles(data) == ["bien"]
    found = reasons(data)
    assert "not_identical" in found["distinto"]
    assert "cloud_only" in found["solo-nube"]


def conflicting_manifest(m: Machine) -> None:
    m.cloud.remote("videos/20261101-uno/video.json", "{}")


def note_to_upload(m: Machine) -> None:
    m.cloud.local("videos/20261101-uno/nota.md", "nueva")


def conflicting_project(m: Machine) -> None:
    m.cloud.remote("project.yaml", "otro: 1\n")


def conflicting_history(m: Machine) -> None:
    m.cloud.remote("events/2026-12-otra.jsonl", "a\n")
    m.cloud.local("events/2026-12-otra.jsonl", "b\n")


def copy_of_the_spend(m: Machine) -> None:
    m.cloud.remote("spend/2026-12-host (1).jsonl", "a\n")


@pytest.mark.parametrize(
    ("change", "out", "reason"),
    [
        (conflicting_manifest, ["uno"], "conflict"),
        (note_to_upload, ["uno"], "pending_sync"),
        (conflicting_project, ["dos", "uno"], "project_conflict"),
        (conflicting_history, ["dos", "uno"], "project_conflict"),
        (copy_of_the_spend, ["dos", "uno"], "project_conflict"),
    ],
)
def test_nothing_half_done(
    machine: Machine, change: Callable[[Machine], None], out: list[str], reason: str
) -> None:
    machine.video("uno", 40)
    machine.video("dos", 40)
    machine.settle()
    assert titles(machine.cleanup()) == ["dos", "uno"]

    change(machine)
    data = machine.cleanup()

    assert titles(data, "not_recommended") == out
    assert all(reason in found for found in reasons(data).values())
    assert titles(data) == [t for t in ("dos", "uno") if t not in out]


def test_history_that_is_only_here_does_not_hold_a_video(machine: Machine) -> None:
    machine.video("uno", 40)
    machine.settle()
    machine.cloud.local("events/2026-12-otra.jsonl", "a\n")

    assert titles(machine.cleanup()) == ["uno"]


def test_a_name_repeated_in_the_cloud_stops_every_recommendation(machine: Machine) -> None:
    machine.video("uno", 40)
    machine.video("dos", 40)
    machine.settle()
    root = machine.cloud.fake.root / "contenido" / "projects" / "viajes"
    listing = [
        {
            "Path": file.relative_to(root).as_posix(),
            "Size": file.stat().st_size,
            "IsDir": False,
            "Hashes": {"sha256": hashlib.sha256(file.read_bytes()).hexdigest()},
        }
        for file in sorted(root.rglob("*"))
        if file.is_file()
    ]
    repeated = next(e for e in listing if e["Path"] == "videos/20261101-dos/renders/v001.mp4")
    machine.cloud.fake.configure(output=json.dumps([*listing, repeated]))

    data = machine.cleanup()

    assert data["recommended"] == []
    assert all("cloud_duplicate" in found for found in reasons(data).values())
    assert list(reasons(data)) == ["dos", "uno"]


@pytest.mark.parametrize(
    "publication",
    [
        # Not imported: the contract itself refuses it, and it proves nothing.
        {"post_id": None},
        {"sha256": None, "imported": True},
        {"sha256": "0" * 64},
        {"video_id": "vid_de_otro"},
    ],
)
def test_without_proof_of_publication(machine: Machine, publication: dict[str, Any]) -> None:
    machine.video("uno", 40, publication=publication)
    machine.settle()

    data = machine.cleanup()

    assert data["recommended"] == []
    assert "no_evidence" in reasons(data)["uno"]


def test_an_imported_one_without_date(machine: Machine) -> None:
    machine.video("uno", 40, publication={"published_at": None, "imported": True})
    machine.settle()

    assert reasons(machine.cleanup()) == {"uno": ["no_date"]}


def test_a_manifest_that_cannot_be_read_is_told(machine: Machine) -> None:
    machine.video("uno", 40)
    machine.video("roto", 40)
    machine.both("videos/20261101-roto/video.json", "{")
    machine.settle()

    exit_code, document = machine.order("sync", "cleanup", "--project", "viajes")

    assert exit_code == 0
    assert titles(document["data"]) == ["uno"]
    assert "MANIFEST_INVALID" in [w["code"] for w in document["warnings"]]


def test_originals_and_everything_else_never_get_in(machine: Machine) -> None:
    machine.video("uno", 40)
    path = manifest(machine.cloud.store, "viajes")
    path.write_text(path.read_text("utf-8").replace("include_raw: false", "include_raw: true"))
    machine.settle()
    pick = random.Random(6)
    folders = ["library/raw", "library/raw/b1", "shared", "videos/20261101-uno", "metrics"]
    folders += ["videos/20261101-uno/script", "videos/20261101-uno/renders/sub", "renders"]
    for number in range(40):
        name = f"{pick.choice(folders)}/f{number}{pick.choice(['.mp4', '.mov', '.json'])}"
        machine.both(name, f"content {number}")

    data = machine.cleanup()

    assert titles(data) == ["uno"]
    assert [f["path"] for f in data["recommended"][0]["files"]] == [
        "videos/20261101-uno/renders/v001.mp4"
    ]


def test_pages_hold_both_lists_and_the_total_is_of_all(machine: Machine) -> None:
    machine.video("a-reciente", 1)
    machine.video("b", 40)
    machine.video("c", 40)
    machine.settle()

    first = machine.cleanup("--limit", "2")
    second = machine.cleanup("--limit", "2", "--cursor", first["next_cursor"])

    assert (titles(first), titles(first, "not_recommended")) == (["b", "c"], [])
    assert (titles(second), titles(second, "not_recommended")) == ([], ["a-reciente"])
    assert first["summary"] == second["summary"]
    assert second["next_cursor"] is None
    exit_code, document = machine.order("sync", "cleanup", "--project", "viajes", "--cursor", "x")
    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")


def test_there_is_nothing_that_executes(machine: Machine) -> None:
    before = snapshot(machine.cloud.store), snapshot(machine.cloud.fake.root)

    for option in ("--execute", "--video", "--plan"):
        exit_code, document = machine.order("sync", "cleanup", "--project", "viajes", option)
        assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")

    assert (snapshot(machine.cloud.store), snapshot(machine.cloud.fake.root)) == before


def test_the_same_output_for_a_person(machine: Machine) -> None:
    machine.video("viejo", 40)
    machine.video("nuevo", 1)
    machine.settle()

    result = machine.cloud.mcc("sync", "cleanup", "--project", "viajes", "--human")

    assert result.returncode == 0
    assert "viejo" in result.stdout and "too_recent" not in result.stdout.split("viejo")[0]


def test_another_project_is_left_alone_and_the_token_is_not_told(machine: Machine) -> None:
    assert machine.order("project", "create", "cocina", "--kind", "generated")[0] == 0
    other = machine.cloud.store / "projects" / "cocina"
    write(machine.cloud.fake.root / "contenido/projects/cocina/x.txt", "x")
    before = snapshot(other), snapshot(machine.cloud.fake.root / "contenido/projects/cocina")
    machine.cleanup()
    token = KEY
    machine.monkeypatch.setenv("RCLONE_CONFIG_MCCDRIVE_TYPE", "drive")
    machine.monkeypatch.setenv("RCLONE_CONFIG_MCCDRIVE_TOKEN", token)
    machine.cloud.fake.configure(fail={"lsjson": {"code": 1}}, leak=True)

    exit_code, document = machine.order("sync", "cleanup", "--project", "viajes")

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")
    assert token not in json.dumps(document)
    after = snapshot(other), snapshot(machine.cloud.fake.root / "contenido/projects/cocina")
    assert after == before


# Below, what a review found: each case was recommended, or had no test.

UNO = "videos/20261101-uno"
SCHEDULED = {"status": "scheduled", "post_id": None, "published_at": None}


def stored(m: Machine, path: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(
        (m.cloud.store / "projects/viajes" / path).read_text("utf-8")
    )
    return document


def other_publication(m: Machine, **changes: Any) -> str:
    """The publication of another account, on its way out."""
    document = stored(m, f"{UNO}/publications/{ACCOUNT}.json")
    return json.dumps(document | {"account_id": "otra"} | SCHEDULED | changes)


def warned(document: dict[str, Any]) -> list[str]:
    return [warning["code"] for warning in document["warnings"]]


def look_at(m: Machine) -> dict[str, Any]:
    exit_code, document = m.order("sync", "cleanup", "--project", "viajes")
    assert exit_code == 0, document
    return document


def one(m: Machine, **publication: Any) -> None:
    m.video("uno", 40, publication=publication)
    m.settle()


def refused(m: Machine) -> list[str]:
    """The reasons of `uno`, which is not recommended."""
    data = m.cleanup()
    assert data["recommended"] == []
    found: list[str] = reasons(data)["uno"]
    return found


def arrives_between_reading_and_comparing(m: Machine, path: str, content: str) -> None:

    def late(*args: Any, **kwargs: Any) -> Any:
        m.both(path, content)
        return look(*args, **kwargs)

    m.monkeypatch.setattr(storage, "look", late)


def test_a_publication_that_arrives_while_it_is_looked_at(machine: Machine) -> None:
    one(machine)
    content = other_publication(machine)
    arrives_between_reading_and_comparing(machine, f"{UNO}/publications/otra.json", content)

    # It is a file of `publications/` that was not read.
    assert refused(machine) == ["no_evidence"]


@pytest.mark.parametrize("path", [f"{UNO}/video.json", f"{UNO}/publications/{ACCOUNT}.json"])
def test_a_manifest_that_changes_while_it_is_looked_at(machine: Machine, path: str) -> None:
    one(machine)
    content = json.dumps(stored(machine, path), indent=4)
    arrives_between_reading_and_comparing(machine, path, content)

    assert refused(machine) == ["pending_sync"]


def test_a_manifest_with_a_key_and_its_title(machine: Machine) -> None:
    one(machine)
    content = stored(machine, f"{UNO}/video.json") | {"title": KEY}
    machine.cloud.local(f"{UNO}/video.json", json.dumps(content))

    document = look_at(machine)
    human = machine.cloud.mcc("sync", "cleanup", "--project", "viajes", "--human")

    assert reasons(document["data"]) == {"[oculto]": ["pending_sync"]}
    assert KEY not in json.dumps(document) + human.stdout


def local_publication_with_a_key(m: Machine) -> None:
    m.cloud.local(f"{UNO}/publications/otra.json", other_publication(m, caption=KEY))


def cloud_publication_with_a_key_and_no_hash(m: Machine) -> None:
    path = f"{UNO}/publications/otra.json"
    m.cloud.remote(path, other_publication(m, caption=KEY))
    m.cloud.fake.configure(no_hash=[path])


def note_with_a_key_on_both_sides(m: Machine) -> None:
    m.both(f"{UNO}/nota.md", KEY)


def hidden_file(m: Machine) -> None:
    m.cloud.local(f"{UNO}/renders/.DS_Store", "x")


def partial_file(m: Machine) -> None:
    m.cloud.local(f"{UNO}/renders/v002.mp4.partial", "x")


@pytest.mark.parametrize(
    "change",
    [
        local_publication_with_a_key,
        cloud_publication_with_a_key_and_no_hash,
        note_with_a_key_on_both_sides,
        hidden_file,
        partial_file,
    ],
)
def test_what_is_left_out_of_a_video_holds_it(
    machine: Machine, change: Callable[[Machine], None]
) -> None:
    one(machine)

    change(machine)

    assert "pending_sync" in refused(machine)


def test_a_key_in_a_name_that_cannot_be_placed_holds_every_video(machine: Machine) -> None:
    machine.video("uno", 40)
    machine.video("dos", 40)
    machine.settle()
    machine.cloud.local(f"library/{KEY}.md", "x")

    data = machine.cleanup()

    assert reasons(data) == {"dos": ["pending_sync"], "uno": ["pending_sync"]}


@pytest.mark.parametrize("name", ["otra.JSON", "sub/otra.json", "otra.json.bak"])
def test_anything_else_in_publications_holds_the_video(machine: Machine, name: str) -> None:
    one(machine)
    machine.both(f"{UNO}/publications/{name}", other_publication(machine))

    assert refused(machine) == ["no_evidence"]


def linked(path: Path) -> None:
    path.symlink_to(path.parent / f"{ACCOUNT}.json")


def too_big(path: Path) -> None:
    path.write_bytes(b"{" + b" " * 20_000_000)


@pytest.mark.parametrize("make", [linked, too_big, Path.mkdir])
def test_a_publication_that_cannot_be_read_does_not_hide_the_video(
    machine: Machine, make: Callable[[Path], None]
) -> None:
    one(machine)
    make(machine.cloud.store / "projects/viajes" / UNO / "publications/otra.json")

    document = look_at(machine)

    assert "no_evidence" in reasons(document["data"])["uno"]
    assert document["warnings"]


def test_renders_that_the_manifest_does_not_know(machine: Machine) -> None:
    machine.video("uno", 40)
    machine.video("dos", 40)
    machine.both(f"{UNO}/renders/v002.mp4", "another final")
    machine.both("videos/20261101-dos/renders/clip.mov", "raw")
    machine.settle()

    data = machine.cleanup()

    assert data["recommended"] == []
    assert reasons(data) == {"dos": ["pending_sync"], "uno": ["newer_render"]}


def test_an_empty_post_id(machine: Machine) -> None:
    one(machine, post_id="  ")

    assert refused(machine) == ["no_evidence"]


def test_two_folders_with_the_same_identifier(machine: Machine) -> None:
    machine.video("uno", 40)
    store = machine.cloud.store / "projects/viajes/videos"
    cloud = machine.cloud.fake.root / "contenido/projects/viajes/videos"
    for side in (store, cloud):
        shutil.copytree(side / "20261101-uno", side / "20261102-uno")
    copied = "videos/20261102-uno/publications/canal.json"
    machine.both(copied, json.dumps(stored(machine, copied) | SCHEDULED))
    machine.settle()

    document = look_at(machine)

    data = document["data"]
    assert data["recommended"] == []
    assert [item["reasons"][-1] for item in data["not_recommended"]] == ["no_evidence"]
    assert warned(document).count("MANIFEST_INVALID") >= 2


@pytest.mark.parametrize("side", ["local", "remote"])
def test_a_project_manifest_that_is_not_the_same_on_both_sides(machine: Machine, side: str) -> None:
    one(machine)
    text = manifest(machine.cloud.store, "viajes").read_text("utf-8")
    changed = text.replace("include_raw: false", "include_raw: false\n  cleanup_after_days: 30")
    # One that `push` or `pull` would carry, not a conflict.
    assert machine.order("sync", "push", "--project", "viajes", "--execute")[0] == 0
    getattr(machine.cloud, side)("project.yaml", changed)

    assert refused(machine) == ["project_conflict"]


def test_a_folder_that_is_only_in_the_cloud_is_told(machine: Machine) -> None:
    one(machine)
    machine.cloud.remote("videos/20261101-lejos/renders/v001.mp4", "far")

    document = look_at(machine)

    assert titles(document["data"]) == ["uno"]
    assert "VIDEO_ONLY_IN_CLOUD" in warned(document)


def test_a_note_that_is_only_in_the_cloud(machine: Machine) -> None:
    one(machine)
    machine.cloud.remote(f"{UNO}/nota.md", "nueva")

    assert refused(machine) == ["pending_sync"]


@pytest.mark.parametrize("side", ["store", "cloud"])
def test_a_note_deleted_on_one_side(machine: Machine, side: str) -> None:
    machine.video("uno", 40)
    machine.both(f"{UNO}/nota.md", "nota")
    machine.settle()
    assert machine.order("sync", "push", "--project", "viajes", "--execute")[0] == 0
    assert titles(machine.cleanup()) == ["uno"]
    root = machine.cloud.store if side == "store" else machine.cloud.fake.root / "contenido"

    (root / "projects/viajes" / UNO / "nota.md").unlink()

    assert refused(machine) == ["pending_sync"]


def test_the_publication_of_another_account(machine: Machine) -> None:
    one(machine, account_id="otra")

    assert refused(machine) == ["no_evidence"]


def test_only_the_day_of_the_publication_is_known(machine: Machine) -> None:
    machine.video("uno", 14, publication={"time_unknown": True, "imported": True})
    machine.settle()

    assert refused(machine) == ["too_recent"]


def test_a_publication_dated_in_the_future(machine: Machine) -> None:
    machine.video("uno", -3)
    machine.settle()

    assert refused(machine) == ["too_recent"]


def test_a_file_in_the_cloud_where_a_video_has_its_folder(machine: Machine) -> None:
    one(machine)
    root = machine.cloud.fake.root / "contenido/projects/viajes"
    clash = {"Path": UNO, "Name": "20261101-uno", "Size": 1, "IsDir": False}
    machine.cloud.fake.configure(extra=[clash | {"Hashes": {"sha256": digest("x")}}])
    assert root.is_dir()

    assert refused(machine) == ["conflict"]


def test_a_log_that_is_misspelled_in_the_cloud(machine: Machine) -> None:
    one(machine)
    machine.cloud.remote("events/raro.jsonl", "a\n")

    assert refused(machine) == ["project_conflict"]


def test_the_log_of_this_machine_with_more_in_the_cloud(machine: Machine) -> None:
    one(machine)
    (log,) = (machine.cloud.store / "projects/viajes/events").glob("*.jsonl")
    machine.cloud.remote(f"events/{log.name}", log.read_bytes() + b"{}\n")

    assert refused(machine) == ["project_conflict"]


def test_the_warnings_come_with_the_answer(machine: Machine) -> None:
    one(machine)
    machine.both(f"{UNO}/publications/otra.json", "{")
    machine.cloud.remote("spend/2026-12-host (1).jsonl", "a\n")
    machine.monkeypatch.setenv("RCLONE_CONFIG_MCCDRIVE_ROOT_FOLDER_ID", "x")

    found = warned(look_at(machine))

    assert "CONFLICT_COPY" in found
    assert "RCLONE_VARIABLES_IGNORED" in found
    assert "MANIFEST_INVALID" in found


def removed(machine: Machine, slug: str, name: str, text: str) -> str:
    """A render taken out of the cloud, with its mark: no order does it yet."""
    path = f"videos/20261101-{slug}/renders/{name}"
    FileEventLog(str(machine.cloud.store / "projects" / "viajes")).append(
        Event(
            f"evt_{'0' * 26}",
            NOW.isoformat(),
            "mac-a",
            Actor.OWNER,
            "sync.cloud_cleaned",
            path,
            "vid",
            digest(text),
            "req",
            remote=REMOTE,
        )
    )
    (machine.cloud.fake.root / "contenido" / "projects" / "viajes" / path).unlink()
    return path


def test_what_was_already_taken_out_is_not_recommended_again(machine: Machine) -> None:
    machine.video("quitado", 40)
    machine.video("a-medias", 40, renders={"v001.mp4": "published render"})
    machine.both("videos/20261101-a-medias/renders/v001-proxy.mp4", "the proxy")
    machine.settle()
    removed(machine, "quitado", "v001.mp4", "the render of quitado")
    # Also with no copy here: it is still out of the cloud.
    machine.video("sin-copia", 40)
    machine.settle()
    gone = removed(machine, "sin-copia", "v001.mp4", "the render of sin-copia")
    (machine.cloud.store / "projects" / "viajes" / gone).unlink()
    # A cut cleanup: the published render left, its proxy is still there.
    removed(machine, "a-medias", "v001.mp4", "published render")

    data = machine.cleanup()

    assert reasons(data) == {"quitado": ["cloud_cleaned"], "sin-copia": ["cloud_cleaned"]}
    [rest] = data["recommended"]
    assert rest["files"] == [
        {"path": "videos/20261101-a-medias/renders/v001-proxy.mp4", "size_bytes": 9}
    ]
    assert data["summary"] == {"videos": 1, "bytes": 9}
