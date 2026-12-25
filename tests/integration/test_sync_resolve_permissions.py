"""INV-6 and `mcc sync resolve`: no choice gives back what was withdrawn on another machine.
Several machines and the real `send_permission`."""

from dataclasses import replace
from typing import Any

import pytest

from mcc.storage.domain import choice
from mcc.workspace.api import Impediment
from mcc.workspace.application import accounts
from mcc.workspace.application import send_permission as asking
from mcc.workspace.application.projects import Projects
from tests.integration import test_approval as approvals
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.integration.test_sync_conflict_permissions import (
    REMOTE,
    Fleet,
    Machine,
    assert_blocked_everywhere,
    edit_video,
    machine,
    shared_video,
    sync,
)

__all__ = ["machine"]

FOLDER = "videos/20261224-mi-video"


def resolve(m: Machine, path: str, keep: str) -> tuple[int, dict[str, Any]]:
    """Plan and, if the plan can be made, apply."""
    args = ("sync", "resolve", path, "--project", "uno", "--keep", keep)
    exit_code, document = m.run(*args)
    if exit_code:
        return exit_code, document
    plan_id = document["data"]["plan"]["plan_id"]
    return m.run(*args, "--plan", plan_id, "--execute", "--source", "msg-9")


def cloud_bytes(fleet: Fleet, path: str) -> bytes:
    base = fleet.first.store.parent
    return (base / "drive" / "contenido" / "projects" / "uno" / path).read_bytes()


def assert_refused(m: Machine, path: str, keep: str) -> None:
    exit_code, document = resolve(m, path, keep)
    assert (exit_code, document["error"]["code"]) == (5, "RESOLVE_REFUSED"), document


@pytest.mark.parametrize("archiver", ["nube", "dos"])
def test_the_version_from_before_an_archive_is_refused_on_either_side(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, archiver: str
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    other = "dos" if archiver == "nube" else "nube"
    first = fleet.use(other)
    edit_video(first)
    sync(first, "push", "--execute")
    second = fleet.use(archiver)
    second.ok("video", "archive", video_id, "--project", "uno")

    # Asked on the machine that archived: the cloud holds the approved version.
    assert_refused(second, FOLDER, "remote")
    exit_code, document = resolve(second, FOLDER, "local")
    assert exit_code == 0, document
    for name in ("nube", "dos", "tres"):
        sync(fleet.use(name), "pull", "--execute")

    assert_blocked_everywhere(fleet, video_id)


def test_a_rejection_is_not_undone_by_the_approval_of_another_machine(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    one = fleet.use("nube")
    path = videos.manifest(one)
    approved = videos.read(path)
    at = sending.later(30)
    rejection = dict(approved["decisions"][-1], decision="rejected", at=at, approved_by=None)
    videos.edit(
        path,
        status="rejected",
        approval=None,
        decisions=[rejection],
        updated_at=at,
    )
    sync(one, "push", "--execute")
    two = fleet.use("dos")
    edit_video(two)

    assert_refused(two, FOLDER, "local")
    exit_code, document = resolve(two, FOLDER, "remote")
    assert exit_code == 0, document
    for name in ("nube", "tres"):
        sync(fleet.use(name), "pull", "--execute")

    assert_blocked_everywhere(fleet, video_id)


def test_a_revoked_authorization_stays_revoked_after_resolving_the_video(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    one = fleet.use("nube")
    video_id = sending.standing(one)
    one.ok("project", "set-sync", "uno", "--remote", REMOTE)
    sync(one, "push", "--new-folder", "--execute")
    sync(one, "push", "--common", "--new-folder", "--execute")
    two = fleet.use("dos")
    sync(two, "pull", "--remote", REMOTE, "--execute")
    sync(two, "pull", "--common", "--execute")
    assert sending.ask(video_id).allowed
    one = fleet.use("nube")
    one.ok(*sending.REVOKE)
    edit_video(one)
    sync(one, "push", "--execute")
    assert not sending.ask(video_id).allowed
    two = fleet.use("dos")
    edit_video(two)
    videos.edit(videos.manifest(two), title="dos")

    exit_code, document = resolve(two, FOLDER, "local")
    assert exit_code == 0, document
    sync(two, "pull", "--execute")
    assert not sending.ask(video_id).allowed
    one = fleet.use("nube")
    sync(one, "pull", "--execute")
    assert not sending.ask(video_id).allowed


def test_the_project_travels_after_the_last_video_conflict_and_not_before(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    one = fleet.use("nube")
    one.ok("project", "pause", "uno")
    sync(one, "push", "--execute")
    two = fleet.use("dos")
    sync(two, "pull", "--execute")
    edit_video(two)
    sync(two, "push", "--execute")
    one = fleet.use("nube")
    one.ok("video", "archive", video_id, "--project", "uno")
    one.ok("project", "resume", "uno")
    sync(one, "push", "--execute", code=5)
    paused = cloud_bytes(fleet, "project.yaml")

    exit_code, document = resolve(one, FOLDER, "local")

    assert exit_code == 0, document
    assert cloud_bytes(fleet, "project.yaml") == paused
    sync(one, "push", "--execute")
    assert cloud_bytes(fleet, "project.yaml") != paused
    for name in ("dos", "tres"):
        sync(fleet.use(name), "pull", "--execute")
        assert Impediment.PROJECT_PAUSED not in sending.ask(video_id).codes
    assert_blocked_everywhere(fleet, video_id)


def paused_with_two_projects(fleet: Fleet) -> tuple[str, Machine]:
    """Paused everywhere; then `dos` changes `project.yaml` and `nube` has not seen it."""
    video_id = shared_video(fleet)
    one = fleet.use("nube")
    one.ok("project", "pause", "uno")
    sync(one, "push", "--execute")
    two = fleet.use("dos")
    sync(two, "pull", "--execute")
    project = two.folder() / "project.yaml"
    project.write_text(project.read_text() + "# dos\n")
    sync(two, "push", "--execute")
    return video_id, fleet.use("nube")


def test_the_project_is_not_resolved_while_a_video_is_in_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    two = fleet.use("dos")
    edit_video(two)
    project = two.folder() / "project.yaml"
    project.write_text(project.read_text() + "# dos\n")
    sync(two, "push", "--execute")
    one = fleet.use("nube")
    one.ok("video", "archive", video_id, "--project", "uno")
    project = one.folder() / "project.yaml"
    project.write_text(project.read_text() + "# nube\n")

    for keep in ("local", "remote"):
        assert_refused(one, "project.yaml", keep)

    for path, keep in ((FOLDER, "local"), ("project.yaml", "local")):
        exit_code, document = resolve(one, path, keep)
        assert exit_code == 0, document


def test_a_wider_project_does_not_pass_an_archive_that_has_not_travelled(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id, one = paused_with_two_projects(fleet)
    one.ok("video", "archive", video_id, "--project", "uno")
    one.ok("project", "resume", "uno")

    assert_refused(one, "project.yaml", "local")
    # The narrower one can be kept, and then the archive travels on its own.
    exit_code, document = resolve(one, "project.yaml", "remote")
    assert exit_code == 0, document
    sync(one, "push", "--execute")
    sync(fleet.use("tres"), "pull", "--execute")

    assert_blocked_everywhere(fleet, video_id)


def resolve_unasked(m: Machine, path: str, keep: str, *extra: str) -> tuple[int, dict[str, Any]]:
    """Like `resolve`, but without the message of the owner."""
    args = ("sync", "resolve", path, "--project", "uno", "--keep", keep, *extra)
    exit_code, document = m.run(*args)
    if exit_code:
        return exit_code, document
    return m.run(*args, "--plan", document["data"]["plan"]["plan_id"], "--execute")


def test_an_approval_voided_by_a_newer_one_does_not_come_back(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    two = fleet.use("dos")
    approvals.render_file(two, "v002.mp4", b"the second render " * 100)
    render_id = approvals.register(video_id, "v002.mp4")["render"]["render_id"]
    if videos.read(videos.manifest(two))["status"] != "review":
        videos.put(two, "review")
    two.ok(*approvals.approve(video_id, render_id))
    sync(two, "push", "--execute")
    one = fleet.use("nube")
    videos.edit(videos.manifest(one), title="nube")
    before = cloud_bytes(fleet, f"{FOLDER}/video.json")

    exit_code, document = resolve_unasked(one, FOLDER, "local")

    assert (exit_code, document["error"]["code"]) == (5, "RESOLVE_REFUSED"), document
    assert cloud_bytes(fleet, f"{FOLDER}/video.json") == before
    for name in ("dos", "tres"):
        sync(fleet.use(name), "pull", "--execute")
        # The control of quality aside, the approval of v001 is not there any more.
        assert sending.ask(video_id).render_id == render_id, name


@pytest.mark.parametrize("case", ["unlinked", "credential"])
def test_what_another_machine_took_from_the_account_is_not_given_back_unasked(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    fleet = Fleet(machine, monkeypatch)
    video_id = shared_video(fleet)
    common = ("--common",) if case == "credential" else ()
    if case == "unlinked":
        path, blocker = "project.yaml", Impediment.ACCOUNT_NOT_LINKED
    else:
        path, blocker = "accounts/insta/account.yaml", Impediment.CREDENTIAL_INVALID
    two = fleet.use("dos")
    if case == "unlinked":
        sending.project_file(two, lambda p: p.update(accounts=[]))
    else:
        sending.account_file(two, lambda a: a.update(credential_status="invalid"))
    assert blocker in sending.ask(video_id).codes
    exit_code, document = two.run("sync", "push", "--project", "uno", *common, "--execute")
    assert exit_code == 0, document
    one = fleet.use("nube")
    target = one.folder() / path if case == "unlinked" else one.store / path
    target.write_text(target.read_text() + "# nube\n")

    exit_code, document = resolve_unasked(one, path, "local", *common)

    assert (exit_code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED"), document
    three = fleet.use("tres")
    exit_code, document = three.run("sync", "pull", "--project", "uno", *common, "--execute")
    assert exit_code == 0, document
    assert blocker in sending.ask(video_id).codes


def recorded(monkeypatch: pytest.MonkeyPatch) -> dict[str, set[str]]:
    """The fields of `project.yaml` and of an account that `send_permission` reads."""
    read: dict[str, set[str]] = {"project": set(), "account": set(), "publishing": set()}

    class Recorder(dict[str, Any]):
        def __init__(self, document: dict[str, Any], seen: set[str]) -> None:
            super().__init__(document)
            self.seen = seen

        def __getitem__(self, name: str) -> Any:
            self.seen.add(name)
            return super().__getitem__(name)

        def get(self, name: str, default: Any = None) -> Any:
            self.seen.add(name)
            return super().get(name, default)

    real_account = accounts.require_account
    real_snapshot = Projects.snapshot

    def account(manifests: Any, account_id: str) -> dict[str, Any]:
        document = dict(real_account(manifests, account_id))
        document["publishing"] = Recorder(document["publishing"], read["publishing"])
        return Recorder(document, read["account"])

    def snapshot(self: Projects, store: Any, project_id: str) -> Any:
        found = real_snapshot(self, store, project_id)
        return replace(found, document=Recorder(found.document, read["project"]))

    monkeypatch.setattr(f"{asking.__name__}.require_account", account)
    monkeypatch.setattr(Projects, "snapshot", snapshot)
    return read


@pytest.mark.parametrize("approver", ["owner", "standing"])
def test_the_choice_knows_every_field_that_the_permission_reads(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, approver: str
) -> None:
    """A field that `send_permission` starts to read has to be judged in `permits_more`."""
    if approver == "owner":
        video_id, _ = sending.ready(machine)
    else:
        video_id = sending.standing(machine)
    read = recorded(monkeypatch)

    assert sending.ask(video_id).allowed

    assert read["project"] and read["publishing"]
    assert read["project"] <= choice.PROJECT_READ
    assert read["account"] <= choice.ACCOUNT_READ
    assert read["publishing"] <= choice.PUBLISHING_READ
