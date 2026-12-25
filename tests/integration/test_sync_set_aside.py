"""E06-REQ-04.1 to 04.5: conflicts are named, their videos wait and the rest is copied."""

import pytest

from mcc.storage.application.book import video_key, waiting_manifests
from tests.integration.test_project import snapshot, store
from tests.integration.test_sync_pull import failed, pull, pulled, synced
from tests.integration.test_sync_push import (
    VIDEO,
    base,
    here,
    hook,
    push,
    pushed,
    sha,
    there,
)
from tests.integration.test_sync_status import KEY, Cloud, cloud

__all__ = ["cloud", "store"]

OTHER = "videos/20261202-otro"
NEW = "videos/20261203-nuevo"


def conflicted(cloud: Cloud) -> None:
    """Two new videos here, and one in conflict with a new render."""
    synced(cloud)
    cloud.local(f"{VIDEO}/video.json", "{}")
    pushed(cloud)
    cloud.local(f"{VIDEO}/video.json", '{"a": 1}')
    cloud.remote(f"{VIDEO}/video.json", '{"a": 2}')
    cloud.local(f"{VIDEO}/renders/v002.mp4", "render")
    cloud.local(f"{OTHER}/video.json", "{}")
    cloud.local(f"{NEW}/video.json", "{}")


@pytest.mark.parametrize("execute", [False, True])
def test_push_names_the_conflict_and_copies_the_other_videos(cloud: Cloud, execute: bool) -> None:
    conflicted(cloud)
    before = snapshot(cloud.fake.root), snapshot(cloud.store)

    exit_code, document = push(cloud, execute=execute)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    data = document["data"]
    assert [c["path"] for c in data["conflicts"]] == [f"{VIDEO}/video.json"]
    assert data["set_aside"] == [f"{VIDEO}/renders/v002.mp4"]
    assert there(cloud, f"{VIDEO}/video.json").read_text() == '{"a": 2}'
    assert here(cloud, f"{VIDEO}/video.json").read_text() == '{"a": 1}'
    assert not there(cloud, f"{VIDEO}/renders/v002.mp4").exists()
    assert there(cloud, f"{OTHER}/video.json").exists() is execute
    assert there(cloud, f"{NEW}/video.json").exists() is execute
    # What waits is not remembered as synchronized.
    known = base(cloud)["files"]
    assert f"{VIDEO}/renders/v002.mp4" not in known
    assert known[f"{VIDEO}/video.json"]["sha256"] == sha(b"{}")
    if not execute:
        assert (snapshot(cloud.fake.root), snapshot(cloud.store)) == before


def test_pull_names_the_conflict_and_copies_the_other_videos(cloud: Cloud) -> None:
    conflicted(cloud)
    for name in (OTHER, NEW):
        for side in ("renders/v001.mp4", "notes.md"):
            cloud.remote(f"{name}-nube/{side}", "cloud")
    cloud.remote(f"{VIDEO}/renders/v003.mp4", "cloud")

    for execute in (False, True):
        data = failed(cloud, "SYNC_CONFLICT", execute=execute)

    assert data["set_aside"] == [f"{VIDEO}/renders/v003.mp4"]
    assert not here(cloud, f"{VIDEO}/renders/v003.mp4").exists()
    assert here(cloud, f"{OTHER}-nube/renders/v001.mp4").exists()
    assert here(cloud, f"{VIDEO}/video.json").read_text() == '{"a": 1}'


@pytest.mark.parametrize("name", ["project.yaml", "events/202612-x.jsonl", "spend/202612-x.jsonl"])
def test_a_conflict_in_what_rules_the_project_freezes_everything(cloud: Cloud, name: str) -> None:
    conflicted(cloud)
    if name == "project.yaml":
        text = here(cloud, name).read_bytes()
        cloud.local(name, text + b"# mine\n")
        cloud.remote(name, text + b"# theirs\n")
    else:
        cloud.local(name, "mine\n")
        cloud.remote(name, "theirs, and longer\n")
    before = snapshot(cloud.fake.root), snapshot(cloud.store)

    exit_code, document = push(cloud)
    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    assert document["data"]["uploaded"] == []
    assert failed(cloud, "SYNC_CONFLICT")["downloaded"] == []

    assert (snapshot(cloud.fake.root), snapshot(cloud.store)) == before


def test_no_manifest_of_another_video_travels_while_a_log_is_incomplete(cloud: Cloud) -> None:
    conflicted(cloud)
    cloud.local("events/202612-x.jsonl", "cut")

    exit_code, document = push(cloud)

    assert exit_code == 5, document
    assert not there(cloud, f"{OTHER}/video.json").exists()
    assert not there(cloud, f"{NEW}/video.json").exists()


def test_the_same_change_on_both_sides_is_no_conflict(cloud: Cloud) -> None:
    synced(cloud)
    cloud.local("notes.md", "same")
    cloud.remote("notes.md", "same")

    assert pulled(cloud)["changed"] is False

    assert base(cloud)["files"]["notes.md"] == {"sha256": sha(b"same"), "size_bytes": 4}


def test_two_different_projects_without_a_base_copy_nothing(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("notes.md", "one")
    cloud.remote("project.yaml", "schema_version: 1\n")
    cloud.remote("other.md", "x")

    exit_code, document = push(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT")
    assert failed(cloud, "SYNC_CONFLICT")["downloaded"] == []
    assert not there(cloud, "notes.md").exists()
    assert not here(cloud, "other.md").exists()


@pytest.mark.parametrize("direction", ["push", "pull"])
def test_a_conflict_decides_the_code_also_with_a_key_in_another_file(
    cloud: Cloud, direction: str
) -> None:
    """E06-REQ-04.1: the key is still told, with its own code."""
    synced(cloud)
    cloud.local("other.md", "mine")
    cloud.remote("other.md", "theirs")
    if direction == "push":
        # The key appears after the listing: only the copy that is staged holds it.
        cloud.local("new.md", "n")
        hook(cloud, "lsjson", "projects/viajes", write={str(here(cloud, "new.md")): KEY})
        exit_code, document = push(cloud)
    else:
        cloud.remote("new.md", KEY)
        exit_code, document = pull(cloud)

    assert (exit_code, document["error"]["code"]) == (5, "SYNC_CONFLICT"), document
    assert {"path": "new.md", "reason": "secret_content"} in document["data"]["pending"]
    assert "SYNC_SECRET_FOUND" in [w["code"] for w in document["data"]["warnings"]]


def test_the_folder_of_a_video_is_the_same_in_any_case() -> None:
    """As a Mac tells folders apart: a conflict in one spelling holds the other."""
    other = "videos/20261201-Viaje/renders/v002.mp4"

    assert video_key(other) == video_key(f"{VIDEO}/video.json") == VIDEO
    assert waiting_manifests(["project.yaml"], [other]) == {"project.yaml": "held"}
