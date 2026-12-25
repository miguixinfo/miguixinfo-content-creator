"""INV-6 and E06-REQ-04: a permission that was taken back does not come back through a
synchronization that leaves a video in conflict. Three machines and the real `send_permission`."""

import os
from typing import Any

import pytest

from mcc.workspace.api import Impediment
from tests.integration import test_project_state as state
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.support.rclone import FakeRclone

Machine = state.Machine
machine = state.machine

REMOTE = "mccdrive:contenido"


class Fleet:
    """Machines that share a cloud; every order runs as the one that `use` chose."""

    def __init__(self, first: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
        self.first, self.monkeypatch = first, monkeypatch
        base = first.store.parent
        fake = FakeRclone(base / "bin", base / "drive")
        monkeypatch.setenv("PATH", f"{fake.folder}{os.pathsep}{os.environ['PATH']}")

    def use(self, name: str) -> Machine:
        base = self.first.store.parent
        one = name == "nube"
        store = self.first.store if one else base / name / "store"
        store.mkdir(parents=True, exist_ok=True)
        folder = self.first.state if one else base / name / "state"
        self.monkeypatch.setenv("MCC_CONTENT_ROOT", str(store))
        self.monkeypatch.setenv("MCC_STATE_DIR", str(folder))
        self.monkeypatch.setenv("MCC_HOST_ID", name)
        return Machine(store, folder, dict(os.environ), self.first.capsys)


def sync(m: Machine, direction: str, *extra: str, code: int = 0) -> dict[str, Any]:
    exit_code, document = m.run("sync", direction, "--project", "uno", *extra)
    assert exit_code == code, document
    return document


def shared_video(fleet: Fleet) -> str:
    """Video A, approved, in a project that the three machines have; `nube` is machine one."""
    one = fleet.use("nube")
    video_id, _ = sending.ready(one)
    one.ok("project", "set-sync", "uno", "--remote", REMOTE)
    sync(one, "push", "--new-folder", "--execute")
    sync(one, "push", "--common", "--new-folder", "--execute")
    for name in ("dos", "tres"):
        other = fleet.use(name)
        sync(other, "pull", "--remote", REMOTE, "--execute")
        sync(other, "pull", "--common", "--execute")
        assert sending.ask(video_id).allowed
    return video_id


def edit_video(m: Machine) -> None:
    videos.edit(videos.manifest(m), updated_at=sending.later(60))


def assert_blocked_everywhere(fleet: Fleet, video_id: str) -> None:
    for name in ("nube", "dos", "tres"):
        fleet.use(name)
        assert not sending.ask(video_id).allowed, name


def assert_the_manifest_waited(document: dict[str, Any]) -> None:
    data = document["data"]
    assert data["set_aside"] == []
    assert {"path": "project.yaml", "reason": "held"} in data["pending"]
    assert "SYNC_MANIFEST_HELD" in [w["code"] for w in document["warnings"] + data["warnings"]]


@pytest.mark.parametrize("execute", [(), ("--execute",)])
def test_push_holds_the_project_while_a_video_is_in_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, execute: tuple[str, ...]
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    one = fleet.use("nube")
    one.ok("project", "pause", "uno")
    sync(one, "push", "--execute")
    for name in ("dos", "tres"):
        sync(fleet.use(name), "pull", "--execute")
    two = fleet.use("dos")
    edit_video(two)
    sync(two, "push", "--execute")
    one = fleet.use("nube")
    one.ok("video", "archive", video_id, "--project", "uno")
    one.ok("project", "resume", "uno")

    document = sync(one, "push", *execute, code=5)

    assert document["error"]["code"] == "SYNC_CONFLICT"
    assert_the_manifest_waited(document)
    if execute:
        for name in ("dos", "tres"):
            sync(fleet.use(name), "pull", "--execute")
            assert sending.ask(video_id).codes == {Impediment.PROJECT_PAUSED}
        assert_blocked_everywhere(fleet, video_id)


@pytest.mark.parametrize("execute", [(), ("--execute",)])
def test_pull_holds_the_project_while_a_video_is_in_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, execute: tuple[str, ...]
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    two = fleet.use("dos")
    two.ok("project", "pause", "uno")
    sync(two, "push", "--execute")
    for name in ("nube", "tres"):
        sync(fleet.use(name), "pull", "--execute")
    two = fleet.use("dos")
    two.ok("video", "archive", video_id, "--project", "uno")
    two.ok("project", "resume", "uno")
    sync(two, "push", "--execute")
    one = fleet.use("nube")
    edit_video(one)

    document = sync(one, "pull", *execute, code=5)

    assert document["error"]["code"] == "SYNC_CONFLICT"
    assert_the_manifest_waited(document)
    if execute:
        assert sending.ask(video_id).codes == {Impediment.PROJECT_PAUSED}
        sync(fleet.use("tres"), "pull", "--execute")
        # `tres` has no conflict: it receives the archived video together with the resume.
        assert_blocked_everywhere(fleet, video_id)
