"""E06-REQ-04.6 to 04.14: `mcc sync resolve` end to end, with a folder as the cloud."""

import json
import random
from pathlib import Path
from typing import Any

import pytest

from mcc.workspace.api import store_lock
from tests.integration.test_project import create, snapshot, store
from tests.integration.test_sync_pull import versions as local_versions
from tests.integration.test_sync_push import (
    VIDEO,
    base,
    here,
    hook,
    push,
    pushed,
    sha,
    there,
    versions,
)
from tests.integration.test_sync_status import KEY, Cloud, cloud, codes
from tests.support.clock import skip_lock_waits

__all__ = ["cloud", "store"]

NOTES = "notes.md"


def resolve(
    cloud: Cloud, path: str, *args: str, project_id: str = "viajes"
) -> tuple[int, dict[str, Any]]:
    return cloud.run("sync", "resolve", path, "--project", project_id, *args)


def plan(cloud: Cloud, path: str, *args: str) -> dict[str, Any]:
    exit_code, document = resolve(cloud, path, *args)
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]
    return data


def apply(cloud: Cloud, path: str, keep: str, *args: str) -> tuple[int, dict[str, Any]]:
    plan_id = plan(cloud, path)["plan"]["plan_id"]
    return resolve(cloud, path, "--keep", keep, "--plan", plan_id, "--execute", *args)


def applied(cloud: Cloud, path: str, keep: str, *args: str) -> dict[str, Any]:
    exit_code, document = apply(cloud, path, keep, *args)
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]
    return data


def refused(cloud: Cloud, path: str, keep: str, code: str, exit_code: int = 5) -> dict[str, Any]:
    """Both with `--keep` alone and confirmed: nothing of the store or the cloud changes."""
    before = snapshot(cloud.store), snapshot(cloud.fake.root)
    result, document = resolve(cloud, path, "--keep", keep)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    result, document = resolve(cloud, path, "--keep", keep, "--plan", "plan_x", "--execute")
    assert result in (exit_code, 5), document
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    return document


def differs(cloud: Cloud, path: str, mine: str, theirs: str) -> None:
    cloud.local(path, mine)
    cloud.remote(path, theirs)


def conflict(cloud: Cloud, path: str = NOTES, mine: str = "mine", theirs: str = "theirs") -> None:
    cloud.connect()
    cloud.local(path, "one")
    pushed(cloud, "--new-folder")
    differs(cloud, path, mine, theirs)


def events(cloud: Cloud) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for file in sorted(here(cloud, "events").iterdir())
        for line in file.read_text("utf-8").splitlines()
    ]


def scratch(cloud: Cloud) -> list[Path]:
    return [p for p in cloud.home.rglob("*") if p.is_file() and "sync" in p.parts]


def test_the_two_versions_can_be_opened_and_nothing_changes(cloud: Cloud) -> None:
    conflict(cloud)
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    data = plan(cloud, NOTES)

    (item,) = data["plan"]["files"]
    assert (item["local"]["sha256"], item["remote"]["sha256"]) == (sha(b"mine"), sha(b"theirs"))
    assert (item["local"]["size_bytes"], item["remote"]["size_bytes"]) == (4, 6)
    assert Path(item["local"]["path"]).read_bytes() == b"mine"
    opened = Path(item["remote"]["path"])
    assert opened.read_bytes() == b"theirs"
    assert "sync" in opened.parts and not opened.is_relative_to(cloud.store)
    assert data["changed"] is False
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    # Deterministic, and naming a side still writes nothing.
    assert plan(cloud, NOTES, "--keep", "local")["plan"] == data["plan"]
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before


def test_without_a_choice_and_a_plan_nothing_is_done(cloud: Cloud) -> None:
    conflict(cloud)
    plan_id = plan(cloud, NOTES)["plan"]["plan_id"]
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    for args in (
        ("--execute",),
        ("--keep", "local", "--execute"),
        ("--plan", plan_id, "--execute"),
        ("--keep", "newest"),
    ):
        exit_code, document = resolve(cloud, NOTES, *args)
        assert exit_code == 2, document

    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before


@pytest.mark.parametrize("side", ["local", "remote"])
def test_a_side_that_changed_after_the_plan_stops_everything(cloud: Cloud, side: str) -> None:
    conflict(cloud)
    plan_id = plan(cloud, NOTES)["plan"]["plan_id"]
    (here if side == "local" else there)(cloud, NOTES).write_bytes(b"later")
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    exit_code, document = resolve(cloud, NOTES, "--keep", "local", "--plan", plan_id, "--execute")

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_a_side_that_changes_between_the_look_and_the_copy(cloud: Cloud, keep: str) -> None:
    conflict(cloud)
    plan_id = plan(cloud, NOTES)["plan"]["plan_id"]
    # The cloud is asked about the folder again just before anything is replaced.
    changed = there(cloud, NOTES) if keep == "local" else here(cloud, NOTES)
    command = "lsjson" if keep == "local" else "cat"
    skip = 1 if keep == "local" else 0
    hook(cloud, command, "projects/viajes", write={str(changed): "later"}, skip=skip)

    exit_code, document = resolve(cloud, NOTES, "--keep", keep, "--plan", plan_id, "--execute")

    assert exit_code == 5, document
    assert changed.read_bytes() == b"later"
    assert versions(cloud) == [] and set(local_versions(cloud)) <= {b"later"}


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_the_chosen_version_ends_on_both_sides_and_the_other_is_kept(
    cloud: Cloud, keep: str
) -> None:
    conflict(cloud)
    winner, loser = (b"mine", b"theirs") if keep == "local" else (b"theirs", b"mine")

    data = applied(cloud, NOTES, keep)

    assert here(cloud, NOTES).read_bytes() == there(cloud, NOTES).read_bytes() == winner
    where = data["kept"][NOTES]
    root = cloud.fake.root / "contenido" if keep == "local" else cloud.store
    assert (root / where).read_bytes() == loser
    assert where.startswith("_versions/")
    assert base(cloud)["files"][NOTES]["sha256"] == sha(winner)
    assert data["resolved"] == [NOTES]
    assert scratch(cloud) == []
    exit_code, status = cloud.status()
    assert "notes.md" not in json.dumps(status["data"]["differs"])
    (event,) = [e for e in events(cloud) if e["type"] == "sync.conflict_resolved"]
    assert event["subject_id"] == NOTES and event["to"] == keep
    assert event["from"] == f"local:{sha(b'mine')} remote:{sha(b'theirs')}"
    assert event["actor"] == "agent"
    exit_code, document = resolve(cloud, NOTES)
    assert (exit_code, document["error"]["code"]) == (5, "RESOLVE_REFUSED")


def video(cloud: Cloud, **documents: str) -> None:
    """A video with a render, synchronized, and then changed on both sides."""
    cloud.connect()
    exit_code, document = cloud.run("video", "create", "uno", "--project", "viajes")
    assert exit_code == 0, document
    (folder,) = here(cloud, "videos").iterdir()
    cloud.local(f"videos/{folder.name}/renders/v002.mp4", "base render")
    pushed(cloud, "--new-folder")


def folder_of(cloud: Cloud) -> str:
    (folder,) = here(cloud, "videos").iterdir()
    return f"videos/{folder.name}"


def both_changed(cloud: Cloud) -> str:
    video(cloud)
    folder = folder_of(cloud)
    text = here(cloud, f"{folder}/video.json").read_text("utf-8")
    for side, title in ((cloud.local, "mine"), (cloud.remote, "theirs")):
        changed = json.loads(text) | {"title": title}
        side(f"{folder}/video.json", json.dumps(changed))
        side(f"{folder}/renders/v002.mp4", f"{title} render")
    return folder


def test_video_json_and_renders_go_with_their_whole_folder(cloud: Cloud) -> None:
    folder = both_changed(cloud)
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    for path in (f"{folder}/video.json", f"{folder}/renders/v002.mp4"):
        exit_code, document = resolve(cloud, path)
        assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR"), document
    data = plan(cloud, folder)
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    fields = {f["path"]: f.get("fields") for f in data["plan"]["files"]}
    assert fields[f"{folder}/video.json"] == ["title"]

    applied(cloud, f"{folder}/", "remote")

    for name in ("video.json", "renders/v002.mp4"):
        assert (
            here(cloud, f"{folder}/{name}").read_bytes()
            == there(cloud, f"{folder}/{name}").read_bytes()
        )
    assert here(cloud, f"{folder}/renders/v002.mp4").read_bytes() == b"theirs render"
    assert b"mine render" in local_versions(cloud)
    assert cloud.run("project", "validate", "viajes")[0] == 0
    assert pushed(cloud)["conflicts"] == []


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_the_history_arrives_before_the_manifest(cloud: Cloud, keep: str) -> None:
    """Also with `project.yaml` in conflict, when neither `push` nor `pull` copies a thing."""
    cloud.connect()
    pushed(cloud, "--new-folder")
    text = here(cloud, "project.yaml").read_text("utf-8")
    differs(cloud, "project.yaml", text + "# mine\n", text + "# theirs\n")
    line = json.dumps({"type": "authorization.revoked"}) + "\n"
    name = "events/20261224-other.jsonl"
    cloud.local(name, line) if keep == "local" else cloud.remote(name, line)
    target = there(cloud, name) if keep == "local" else here(cloud, name)
    assert push(cloud)[0] == 5 and not target.exists()

    data = applied(cloud, "project.yaml", keep)

    assert data["history"] and target.read_text("utf-8") == line
    assert here(cloud, "project.yaml").read_bytes() == there(cloud, "project.yaml").read_bytes()


@pytest.mark.parametrize("broken", ["diverged", "cut", "own"])
def test_a_manifest_does_not_pass_a_history_that_cannot_be_completed(
    cloud: Cloud, broken: str
) -> None:
    folder = both_changed(cloud)
    (own,) = here(cloud, "events").iterdir()
    name = "events/20261224-other.jsonl"
    keep = "local"
    if broken == "diverged":
        differs(cloud, name, "a\n", "b\n")
    elif broken == "cut":
        cloud.local(name, "half")
    else:
        keep = "remote"
        cloud.remote(f"events/{own.name}", own.read_bytes() + b"more\n")

    refused(cloud, folder, keep, "RESOLVE_REFUSED")


def publication(cloud: Cloud, folder: str, **fields: Any) -> str:
    document = {
        "schema_version": 1,
        "publication_id": "pub_" + "0" * 26,
        "video_id": "v",
        "account_id": "cuenta",
        "status": "draft",
        "render_id": "r",
        "sha256": "0" * 64,
        "caption": "",
        "title": None,
        "privacy": None,
        "ai_label": False,
        "cover_at_s": None,
        "scheduled_at": "2026-12-30T10:00:00+01:00",
        "experiment": None,
        "source": None,
        "attempts": [],
        "post_id": None,
        "url": None,
        "published_at": None,
        "imported": False,
    }
    return json.dumps(document | fields)


ATTEMPT = {
    "attempt_id": "a",
    "host_id": "h",
    "started_at": "2026-12-20T10:00:00Z",
    "remote_handle": None,
    "commit_started_at": "2026-12-20T10:00:01Z",
    "outcome": "unknown",
    "error": None,
}


@pytest.mark.parametrize(
    ("sent", "unsent"),
    [
        (
            {"status": "published", "post_id": "9", "published_at": "2026-12-20T10:00:05Z"},
            {"status": "scheduled"},
        ),
        ({"attempts": [ATTEMPT]}, {}),
        ({"status": "publishing"}, {}),
    ],
)
@pytest.mark.parametrize("sent_side", ["local", "remote"])
def test_a_choice_that_forgets_a_send_is_refused(
    cloud: Cloud, sent: dict[str, Any], unsent: dict[str, Any], sent_side: str
) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    path = f"{VIDEO}/publications/cuenta.json"
    mine, theirs = (sent, unsent) if sent_side == "local" else (unsent, sent)
    differs(cloud, path, publication(cloud, VIDEO, **mine), publication(cloud, VIDEO, **theirs))
    losing = "remote" if sent_side == "local" else "local"

    refused(cloud, path, losing, "RESOLVE_REFUSED")

    applied(cloud, path, sent_side)


def test_the_old_record_of_a_send_counts(cloud: Cloud) -> None:
    video(cloud)
    folder = folder_of(cloud)
    text = json.loads(here(cloud, f"{folder}/video.json").read_text("utf-8"))
    differs(
        cloud,
        f"{folder}/video.json",
        json.dumps(text | {"legacy": {"publication": "sent_unknown"}}),
        json.dumps(text | {"title": "other"}),
    )

    refused(cloud, folder, "remote", "RESOLVE_REFUSED")


def grant(text: str) -> str:
    entry = (
        "authorizations:\n- account_id: cuenta\n  mode: standing\n  scope: [publish]\n"
        "  granted_by: owner\n  granted_at: '2026-01-01T00:00:00Z'\n  source: m\n"
        "  revoked_at: null\n"
    )
    return text.replace("authorizations: []\n", entry)


def budget(text: str, daily: int) -> str:
    entry = (
        f"budgets:\n- provider: elevenlabs\n  unit: credits\n  daily: {daily}\n  monthly: 50\n"
        "  authorized_by: owner\n  authorized_at: '2026-01-01T00:00:00Z'\n  source: m\n"
    )
    return text.replace("budgets: []\n", entry)


@pytest.mark.parametrize("case", ["revoked", "cap", "paused"])
def test_a_choice_that_permits_more_needs_the_message_of_the_owner(cloud: Cloud, case: str) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    text = here(cloud, "project.yaml").read_text("utf-8")
    if case == "revoked":
        more, less = grant(text), text + "# withdrawn\n"
    elif case == "cap":
        more, less = budget(text, 9), budget(text, 1)
    else:
        more, less = text + "# on\n", text.replace("status: active", "status: paused")
    assert more != less
    differs(cloud, "project.yaml", more, less)
    plan_id = plan(cloud, "project.yaml", "--keep", "local")["plan"]["plan_id"]
    before = snapshot(cloud.store), snapshot(cloud.fake.root)
    args = ("project.yaml", "--keep", "local", "--plan", plan_id, "--execute")

    exit_code, document = resolve(cloud, *args)

    assert (exit_code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED"), document
    assert "9" not in json.dumps(document["data"]["needs_source"])
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    assert resolve(cloud, *args, "--source", "msg-7")[0] == 0
    (event,) = [e for e in events(cloud) if e["type"] == "sync.conflict_resolved"]
    assert (event["actor"], event["source"]) == ("owner", "msg-7")


def test_the_narrower_version_needs_no_message(cloud: Cloud) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    text = here(cloud, "project.yaml").read_text("utf-8")
    differs(cloud, "project.yaml", budget(text, 9), budget(text, 1))

    data = applied(cloud, "project.yaml", "remote")

    assert data["needs_source"] == []
    assert data["plan"]["files"][0]["fields"] == ["budgets"]


@pytest.mark.parametrize("name", ["spend/202612-h.jsonl", "events/202612-h.jsonl"])
def test_a_log_is_never_chosen(cloud: Cloud, name: str) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    differs(cloud, name, '{"n": 1}\n{"n": 2}\n', '{"n": 1}\n{"n": 3}\n')

    for keep in ("local", "remote"):
        document = refused(cloud, name, keep, "RESOLVE_REFUSED")
    _, document = resolve(cloud, name, "--keep", "local")

    (lines,) = document["data"]["lines"]
    assert (lines["missing_local"], lines["missing_remote"]) == (['{"n": 3}'], ['{"n": 2}'])


@pytest.mark.parametrize("path", ["library/raw/a/clip.mp4", "shared/voice-cache/ab/x.json"])
def test_an_original_and_a_voice_are_never_replaced(cloud: Cloud, path: str) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    args = ("--common",) if path.startswith("shared/") else ()
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    exit_code, document = resolve(cloud, path, "--keep", "local", *args)

    assert (exit_code, document["error"]["code"]) == (5, "RESOLVE_REFUSED"), document
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before


def test_no_path_leads_to_another_project(cloud: Cloud) -> None:
    conflict(cloud)
    create(cloud.store, "cocina")
    other = cloud.store / "projects" / "cocina"
    cloud.local("x.md", "cocina", "cocina")
    here(cloud, "link").symlink_to(other)
    before = snapshot(cloud.store), snapshot(cloud.fake.root)

    for path in ("../cocina/x.md", str(other / "x.md"), "link/x.md", "link", "a//b"):
        exit_code, document = resolve(cloud, path)
        assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT"), path

    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before


def test_what_is_not_in_conflict_is_not_resolved(cloud: Cloud) -> None:
    conflict(cloud)
    cloud.local("new.md", "n")

    for path in ("new.md", "nothing.md", "videos"):
        refused(cloud, path, "local", "RESOLVE_REFUSED")


def test_the_side_where_it_was_deleted_cannot_be_chosen(cloud: Cloud) -> None:
    conflict(cloud)
    there(cloud, NOTES).unlink()

    refused(cloud, NOTES, "remote", "RESOLVE_REFUSED")

    applied(cloud, NOTES, "local")
    assert there(cloud, NOTES).read_bytes() == b"mine"


def test_a_key_in_the_cloud_is_neither_opened_nor_brought(cloud: Cloud) -> None:
    conflict(cloud, theirs=f"token = {KEY}")

    data = plan(cloud, NOTES)

    (item,) = data["plan"]["files"]
    assert item["remote"]["path"] is None
    assert scratch(cloud) == []
    assert KEY not in json.dumps(data)
    refused(cloud, NOTES, "remote", "SYNC_SECRET_FOUND", 3)


def test_the_scratch_of_an_earlier_plan_is_removed(cloud: Cloud) -> None:
    conflict(cloud)
    cloud.local("b.md", "x")
    cloud.remote("b.md", "y")
    plan(cloud, NOTES)

    plan(cloud, "b.md")

    assert [file.name for file in scratch(cloud)] == ["b.md"]


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_interrupted_half_way_and_resumed(cloud: Cloud, keep: str) -> None:
    folder = both_changed(cloud)
    plan_id = plan(cloud, folder)["plan"]["plan_id"]
    command = "copyto" if keep == "local" else "cat"
    hook(cloud, command, f"{folder}/video.json", kill=True)
    args = ("--project", "viajes", "--keep", keep, "--plan", plan_id, "--execute")
    assert cloud.mcc("sync", "resolve", folder, *args).returncode != 0

    applied(cloud, folder, keep)

    for name in ("video.json", "renders/v002.mp4"):
        path = f"{folder}/{name}"
        assert here(cloud, path).read_bytes() == there(cloud, path).read_bytes()
    assert push(cloud, execute=False)[1]["data"]["conflicts"] == []


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_a_cloud_that_does_not_keep_or_take_is_never_a_success(cloud: Cloud, keep: str) -> None:
    conflict(cloud)
    cloud.fake.configure(no_backup=True) if keep == "local" else cloud.fake.configure(
        fail={"cat": {"code": 1, "match": NOTES}}
    )
    plan_id = "plan_x" if keep == "remote" else plan(cloud, NOTES)["plan"]["plan_id"]

    exit_code, document = resolve(cloud, NOTES, "--keep", keep, "--plan", plan_id, "--execute")

    assert exit_code in (5, 8), document
    assert here(cloud, NOTES).read_bytes() == b"mine"
    assert base(cloud)["files"][NOTES]["sha256"] == sha(b"one")


def test_an_account_of_what_is_common(cloud: Cloud) -> None:
    cloud.connect()
    args = ("account", "create", "cuenta", "--platform", "instagram", "--handle", "@x")
    exit_code, document = cloud.run(
        *args, "--timezone", "Europe/Madrid", "--credential-ref", "IG_TOKEN"
    )
    assert exit_code == 0, document
    exit_code, document = cloud.run(
        "sync", "push", "--project", "viajes", "--common", "--execute", "--new-folder"
    )
    assert exit_code == 0, document
    account = cloud.store / "accounts" / "cuenta" / "account.yaml"
    remote = cloud.fake.root / "contenido" / "accounts" / "cuenta" / "account.yaml"
    text = account.read_text("utf-8")
    account.write_text(text.replace("enabled: false", "enabled: true"), encoding="utf-8")
    remote.write_text(text + "# off\n", encoding="utf-8")
    path = "accounts/cuenta/account.yaml"
    plan_id = plan(cloud, path, "--common")["plan"]["plan_id"]
    args = (path, "--common", "--keep", "local", "--plan", plan_id, "--execute")

    exit_code, document = resolve(cloud, *args)

    assert (exit_code, document["data"]["needs_source"]) == (6, ["publishing.enabled"])
    assert resolve(cloud, *args, "--source", "m")[0] == 0
    assert remote.read_bytes() == account.read_bytes()


def test_the_same_for_a_person(cloud: Cloud) -> None:
    conflict(cloud)

    shown = cloud.mcc("--human", "sync", "resolve", NOTES, "--project", "viajes").stdout

    assert "aquí" in shown and "nube" in shown and sha(b"theirs") in shown


def test_no_resolution_ever_loses_a_version(cloud: Cloud) -> None:
    """A random sequence of conflicts and choices, with a fixed seed (INV-12)."""
    chance = random.Random(20261225)
    names = ["a.md", "b.md", "c.md"]
    cloud.connect()
    for name in names:
        cloud.local(name, f"{name} 0")
    pushed(cloud, "--new-folder")
    written = {f"{name} 0".encode() for name in names}

    for step in range(8):
        name = chance.choice(names)
        mine, theirs = f"{name} {step} here", f"{name} {step} there"
        differs(cloud, name, mine, theirs)
        written |= {mine.encode(), theirs.encode()}
        lost = {here(cloud, name).read_bytes(), there(cloud, name).read_bytes()}
        applied(cloud, name, chance.choice(["local", "remote"]))
        everywhere = {here(cloud, n).read_bytes() for n in names}
        everywhere |= {there(cloud, n).read_bytes() for n in names}
        everywhere |= set(versions(cloud)) | set(local_versions(cloud))
        assert lost <= everywhere

    # Overwritten by the test itself between steps, never by a resolution.
    assert codes(cloud.run("sync", "status", "--project", "viajes")[1]) == []


def test_the_upload_keeps_what_it_replaces(cloud: Cloud) -> None:
    conflict(cloud)
    start = len(cloud.fake.calls())

    applied(cloud, NOTES, "local")

    calls = cloud.fake.calls()[start:]
    assert {call[0] for call in calls} == {"listremotes", "lsjson", "cat", "copyto"}
    (upload,) = [call for call in calls if call[0] == "copyto"]
    assert "--ignore-times" in upload
    (keep,) = [arg for arg in upload if arg.startswith("--backup-dir=")]
    assert keep.startswith("--backup-dir=mccdrive:contenido/_versions/")
    assert keep.endswith("/projects/viajes")


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_a_video_that_is_being_worked_on_is_left(
    cloud: Cloud, keep: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = both_changed(cloud)
    plan_id = plan(cloud, folder)["plan"]["plan_id"]
    identifier = json.loads(here(cloud, f"{folder}/video.json").read_text("utf-8"))["id"]
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(cloud.store))
    monkeypatch.setenv("HOME", str(cloud.home))
    before = snapshot(cloud.store / "projects"), snapshot(cloud.fake.root)

    skip_lock_waits(monkeypatch)
    with store_lock("viajes", f"video/{identifier}", timeout=1):
        exit_code, document = resolve(cloud, folder, "--keep", keep, "--plan", plan_id, "--execute")

    assert (exit_code, document["error"]["code"]) == (5, "WRITE_LOCKED"), document
    assert (snapshot(cloud.store / "projects"), snapshot(cloud.fake.root)) == before


def test_a_failure_half_way_says_what_was_copied(cloud: Cloud) -> None:
    folder = both_changed(cloud)
    cloud.fake.configure(fail={"upload": {"match": "video.json"}})
    plan_id = plan(cloud, folder)["plan"]["plan_id"]

    exit_code, document = resolve(cloud, folder, "--keep", "local", "--plan", plan_id, "--execute")

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE"), document
    assert document["data"]["resolved"] == [f"{folder}/renders/v002.mp4"]
    assert b"theirs render" in versions(cloud)
    (event,) = [e for e in events(cloud) if e["type"] == "sync.conflict_resolved"]
    assert "renders/v002.mp4" in event["reason"]


@pytest.mark.parametrize(
    ("chosen", "other"),
    [
        # `dos` took it off while `nube` moved it.
        ({"status": "scheduled"}, {"status": "draft", "scheduled_at": None}),
        ({"status": "scheduled"}, {"status": "failed"}),
        (
            {"status": "scheduled", "scheduled_at": "2026-12-28T10:00:00+01:00"},
            {"status": "scheduled"},
        ),
    ],
)
@pytest.mark.parametrize("side", ["local", "remote"])
def test_a_publication_is_not_brought_closer_to_going_out_unasked(
    cloud: Cloud, side: str, chosen: dict[str, Any], other: dict[str, Any]
) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    path = f"{VIDEO}/publications/cuenta.json"
    mine, theirs = (chosen, other) if side == "local" else (other, chosen)
    differs(cloud, path, publication(cloud, VIDEO, **mine), publication(cloud, VIDEO, **theirs))
    plan_id = plan(cloud, path)["plan"]["plan_id"]
    before = snapshot(cloud.store), snapshot(cloud.fake.root)
    args = (path, "--keep", side, "--plan", plan_id, "--execute")

    exit_code, document = resolve(cloud, *args)

    assert (exit_code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED"), document
    assert (snapshot(cloud.store), snapshot(cloud.fake.root)) == before
    assert resolve(cloud, *args, "--source", "msg-7")[0] == 0


def test_taking_a_publication_off_needs_no_message(cloud: Cloud) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    path = f"{VIDEO}/publications/cuenta.json"
    differs(
        cloud,
        path,
        publication(cloud, VIDEO, status="scheduled"),
        publication(cloud, VIDEO, status="draft", scheduled_at=None),
    )

    applied(cloud, path, "remote")


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_the_whole_folder_ends_as_the_chosen_side(cloud: Cloud, keep: str) -> None:
    """Files in conflict, and files that changed or appeared on one side only."""
    video(cloud)
    folder = folder_of(cloud)
    names = [f"{folder}/{name}" for name in ("both.md", "mine.md", "theirs.md", "new.md")]
    both, mine, theirs, new = names
    for name in (both, mine, theirs):
        cloud.local(name, "one")
    pushed(cloud)
    differs(cloud, both, "both here", "both there")
    cloud.local(mine, "changed here")
    cloud.remote(theirs, "changed there")
    (cloud.local if keep == "local" else cloud.remote)(new, "added")
    side = here if keep == "local" else there
    wanted = {name: side(cloud, name).read_bytes() for name in names}
    lost = (here, there)[keep == "local"]
    losing = {lost(cloud, name).read_bytes() for name in names if lost(cloud, name).exists()}

    applied(cloud, folder, keep)

    for name, content in wanted.items():
        assert here(cloud, name).read_bytes() == there(cloud, name).read_bytes() == content
    kept = set(versions(cloud) if keep == "local" else local_versions(cloud))
    assert losing - set(wanted.values()) <= kept


def cut_short(cloud: Cloud, keep: str) -> tuple[str, str]:
    """A resolution of a video folder that stops at `video.json`."""
    folder = both_changed(cloud)
    plan_id = plan(cloud, folder)["plan"]["plan_id"]
    # The cloud is read twice to judge the manifest before it is brought.
    command, skip = ("copyto", 0) if keep == "local" else ("cat", 2)
    hook(cloud, command, f"{folder}/video.json", kill=True, skip=skip)
    args = ("--project", "viajes", "--keep", keep, "--plan", plan_id, "--execute")
    assert cloud.mcc("sync", "resolve", folder, *args).returncode != 0
    render = f"{folder}/renders/v002.mp4"
    assert here(cloud, render).read_bytes() == there(cloud, render).read_bytes()
    return folder, "remote" if keep == "local" else "local"


@pytest.mark.parametrize("keep", ["local", "remote"])
def test_a_resolution_cut_short_is_not_finished_with_the_other_side(
    cloud: Cloud, keep: str
) -> None:
    folder, opposite = cut_short(cloud, keep)

    refused(cloud, folder, opposite, "RESOLVE_REFUSED")

    _, document = resolve(cloud, folder, "--keep", opposite)
    assert f"--keep {keep}" in document["error"]["hint"]
    applied(cloud, folder, keep)
    for name in ("video.json", "renders/v002.mp4"):
        path = f"{folder}/{name}"
        assert here(cloud, path).read_bytes() == there(cloud, path).read_bytes()
    # Finished: a later conflict of the same folder is chosen freely.
    differs(cloud, f"{folder}/renders/v002.mp4", "again here", "again there")
    applied(cloud, folder, opposite)


def test_nor_one_file_of_the_folder_cut_short(cloud: Cloud) -> None:
    folder, opposite = cut_short(cloud, "local")
    differs(cloud, f"{folder}/notes.md", "here", "there")

    refused(cloud, f"{folder}/notes.md", opposite, "RESOLVE_REFUSED")


def test_a_cut_resolution_is_forgotten_once_the_sides_agree(cloud: Cloud) -> None:
    folder, opposite = cut_short(cloud, "local")
    path = f"{folder}/video.json"
    there(cloud, path).write_bytes(here(cloud, path).read_bytes())
    pushed(cloud)
    differs(cloud, f"{folder}/renders/v002.mp4", "again here", "again there")

    applied(cloud, folder, opposite)


@pytest.mark.parametrize(
    "name", ["events/x.JSONL", "events/x.txt", "spend/x.JSONL", "spend/202612-h.txt"]
)
def test_nothing_of_history_or_spend_is_chosen(cloud: Cloud, name: str) -> None:
    cloud.connect()
    pushed(cloud, "--new-folder")
    differs(cloud, name, "revoked\n", "other\n")

    for keep in ("local", "remote"):
        refused(cloud, name, keep, "RESOLVE_REFUSED")


def test_a_failed_upload_says_where_the_old_copy_went(cloud: Cloud) -> None:
    conflict(cloud)
    cloud.fake.configure(fail={"upload": {"match": NOTES}})
    plan_id = plan(cloud, NOTES)["plan"]["plan_id"]

    exit_code, document = resolve(cloud, NOTES, "--keep", "local", "--plan", plan_id, "--execute")

    assert exit_code == 8, document
    where = document["data"]["kept"][NOTES]
    assert (cloud.fake.root / "contenido" / where).read_bytes() == b"theirs"


def test_what_arrives_damaged_is_never_a_success(cloud: Cloud) -> None:
    conflict(cloud)
    cloud.fake.configure(corrupt=NOTES)
    plan_id = plan(cloud, NOTES)["plan"]["plan_id"]

    exit_code, document = resolve(cloud, NOTES, "--keep", "local", "--plan", plan_id, "--execute")

    assert (exit_code, document["error"]["code"]) == (8, "SYNC_VERIFY_FAILED"), document
    assert document["data"]["resolved"] == []
    assert base(cloud)["files"][NOTES]["sha256"] == sha(b"one")


@pytest.mark.parametrize(
    "source",
    # Keys in two pieces, for the guard: one cut in two lines, one short until it is escaped.
    ["clave:\n" + "abcdef" + "123456789", "clave:" + "abcdef" + "12345" + '"', "msg\t7"],
)
def test_a_source_that_the_history_cannot_hold_is_refused(cloud: Cloud, source: str) -> None:
    conflict(cloud)
    identifier = plan(cloud, NOTES)["plan"]["plan_id"]
    before = snapshot(cloud.fake.root), snapshot(cloud.store / "projects")

    result = cloud.mcc(
        *("sync", "resolve", NOTES, "--project", "viajes", "--keep", "local"),
        *("--plan", identifier, "--execute", "--source", source),
    )

    document = json.loads(result.stdout)
    assert (result.returncode, document["error"]["code"]) == (2, "USAGE_ERROR"), document
    assert "abcdef" not in result.stdout + result.stderr and "msg" not in result.stdout
    assert "sync.conflict_resolved" not in [e["type"] for e in events(cloud)]
    assert (snapshot(cloud.fake.root), snapshot(cloud.store / "projects")) == before
