"""E05-REQ-06 and INV-6.4 to 6.6: may this video go out through this account? (story 5.3)."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.workspace.adapters.outbound import renders as render_files
from mcc.workspace.api import Impediment as I
from mcc.workspace.api import SendPermission, send_permission, video_approval
from tests.integration import test_approval as approvals
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_video as videos

Machine = state.Machine
machine = state.machine
tree = state.tree

EVENT = "evt_" + "0" * 26


def ready(m: Machine, slug: str = "mi-video") -> tuple[str, str]:
    """A video approved by Miguel, in a project with an enabled account `insta`."""
    video_id, render_id = approvals.approved(m, slug)
    permissions.account(m)
    m.ok("project", "add-account", "uno", "insta")
    permissions.enable(m)
    return video_id, render_id


def standing(m: Machine) -> str:
    """A video approved by a standing authorization of `insta`."""
    video_id, render_id = approvals.reviewed(m)
    approvals.standing(m)
    m.ok(*approvals.approve(video_id, render_id, by="standing"))
    return video_id


def ask(
    video_id: str, account_id: str = "insta", project_id: str = "uno", **options: Any
) -> SendPermission:
    options.setdefault("control", lambda folder, render: True)
    return send_permission(project_id, video_id, account_id, **options)


def later(seconds: float = 0, base: str | None = None) -> str:
    start = datetime.now(UTC) if base is None else datetime.fromisoformat(base)
    return (start + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def line(type_: str, subject: str, at: str, to: str = "none", host: str = "mac") -> str:
    event = {"schema_version": 1, "event_id": EVENT, "at": at, "host_id": host, "actor": "owner"}
    event |= {"type": type_, "subject_id": subject, "from": "x", "to": to, "request_id": "r"}
    return json.dumps(event | {"reason": None}) + "\n"


def record(m: Machine, *lines: str, name: str = "20260101-mac.jsonl") -> Path:
    """What another machine wrote; `project.yaml` does not know about it."""
    path = m.folder() / "events" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(lines))
    return path


def approved_at(m: Machine) -> str:
    return str(videos.read(videos.manifest(m))["approval"]["approved_at"])


def granted_at(m: Machine) -> str:
    project = yaml.safe_load((m.folder() / "project.yaml").read_text())
    return str(project["authorizations"][-1]["granted_at"])


def edit_yaml(path: Path, change: Callable[[dict[str, Any]], object]) -> None:
    content = yaml.safe_load(path.read_text())
    change(content)
    path.write_text(yaml.safe_dump(content))


def project_file(m: Machine, change: Callable[[dict[str, Any]], object]) -> None:
    edit_yaml(m.folder() / "project.yaml", change)


def account_file(m: Machine, change: Callable[[dict[str, Any]], object]) -> None:
    edit_yaml(m.store / "accounts" / "insta" / "account.yaml", change)


def test_an_owner_approval_of_an_enabled_account_may_go_out(machine: Machine) -> None:
    video_id, render_id = ready(machine)
    before = tree(machine.store)

    answer = ask(video_id)

    assert answer.allowed
    assert (answer.approved_by, answer.render_id) == ("owner", render_id)
    assert answer.sha256 == approvals.digest(approvals.CONTENT)
    assert answer.path is not None and answer.path.endswith("renders/v001.mp4")
    assert answer.ai_generated is True
    assert tree(machine.store) == before


def test_a_standing_authorization_covers_only_its_own_account(machine: Machine) -> None:
    video_id = standing(machine)
    permissions.account(machine, "otra")
    machine.ok("project", "add-account", "uno", "otra")
    permissions.enable(machine, "otra")

    assert ask(video_id).approved_by == "standing"
    assert ask(video_id).allowed
    assert ask(video_id, "otra").codes == {I.NO_STANDING_AUTHORIZATION}


def test_every_impediment_is_listed_and_not_only_the_first(machine: Machine) -> None:
    video_id, _ = ready(machine)
    machine.ok("project", "pause", "uno")
    (machine.store / "PAUSE").write_text("")
    account_file(machine, lambda a: a["publishing"].update(enabled=False))
    account_file(machine, lambda a: a.update(credential_status="invalid", timezone="Nowhere"))
    approvals.render_file(machine, "v001.mp4", b"other bytes")

    answer = ask(video_id, control=None)

    assert answer.codes >= {
        I.STORE_PAUSED,
        I.PROJECT_PAUSED,
        I.ACCOUNT_DISABLED,
        I.CREDENTIAL_INVALID,
        I.TIMEZONE_INVALID,
        I.RENDER_CHANGED,
        I.QUALITY_NOT_PASSED,
    }
    assert (answer.path, answer.render_id, answer.sha256) == (None, None, None)


def _remove_account(m: Machine) -> None:
    (m.store / "accounts" / "insta" / "account.yaml").unlink()


def _duplicate_key(m: Machine) -> None:
    path = m.folder() / "project.yaml"
    path.write_text(path.read_text() + "status: active\n")


def _video(change: Callable[[dict[str, Any]], object]) -> Callable[[Machine], None]:
    def apply(m: Machine) -> None:
        path = videos.manifest(m)
        video = videos.read(path)
        change(video)
        path.write_text(json.dumps(video))

    return apply


def _history_is_a_file(m: Machine) -> None:
    (m.folder() / "events").rename(m.folder() / "old")
    (m.folder() / "events").write_text("")


DAMAGE: dict[str, tuple[Callable[[Machine], object], I]] = {
    "no account": (_remove_account, I.ACCOUNT_NOT_FOUND),
    "broken account": (
        lambda m: account_file(m, lambda a: a.update(platform="x")),
        I.ACCOUNT_UNREADABLE,
    ),
    "youtube": (
        lambda m: account_file(m, lambda a: a.update(platform="youtube")),
        I.PLATFORM_UNSUPPORTED,
    ),
    "unlinked": (
        lambda m: project_file(m, lambda p: p.update(accounts=[])),
        I.ACCOUNT_NOT_LINKED,
    ),
    "repeated key": (_duplicate_key, I.PROJECT_UNREADABLE),
    "in review": (_video(lambda v: v.update(status="review")), I.NOT_APPROVED),
    "no approval": (
        _video(lambda v: v.update(approval=None, status="review")),
        I.APPROVAL_MISSING,
    ),
    "another hash": (
        _video(lambda v: v["approval"].update(sha256="0" * 64)),
        I.APPROVAL_MISMATCH,
    ),
    "approved by hand": (_video(lambda v: v.update(decisions=[])), I.APPROVAL_MISMATCH),
    "someone else": (
        _video(lambda v: v["approval"].update(approved_by="agent")),
        I.VIDEO_UNREADABLE,
    ),
    "legacy unknown": (
        _video(lambda v: v.update(legacy={"publication": "unknown"})),
        I.ALREADY_PUBLISHED,
    ),
    "no render": (
        lambda m: (videos.manifest(m).parent / "renders" / "v001.mp4").unlink(),
        I.RENDER_MISSING,
    ),
    "archived in history": (
        lambda m: record(
            m,
            line("project.archived", "uno", later(-60)),
            line("project.resumed", "uno", later(-30)),
        ),
        I.PROJECT_ARCHIVED,
    ),
    "paused in history": (
        lambda m: record(m, line("project.paused", "uno", later())),
        I.PROJECT_PAUSED,
    ),
    "pause and resume at once": (
        lambda m: record(
            m,
            line("project.paused", "uno", later(-5)),
            line("project.resumed", "uno", later(-5)),
        ),
        I.PROJECT_PAUSED,
    ),
    "from the future": (
        lambda m: record(m, line("project.resumed", "uno", later(3600))),
        I.HISTORY_FROM_THE_FUTURE,
    ),
    "history is a file": (_history_is_a_file, I.HISTORY_UNREADABLE),
}


@pytest.mark.parametrize("case", DAMAGE)
def test_any_doubt_is_an_impediment(machine: Machine, case: str) -> None:
    video_id, _ = ready(machine)
    damage, expected = DAMAGE[case]

    damage(machine)
    answer = ask(video_id)

    assert expected in answer.codes
    assert answer.path is None


GOOD = line("project.resumed", "uno", "2026-01-01T00:00:00+00:00")


@pytest.mark.parametrize(
    "content",
    [
        GOOD + GOOD[:40],
        GOOD.removesuffix("\n"),
        "",
        "{}\n",
        GOOD.replace('"reason": null', '"reason": null, "reason": null'),
        GOOD.replace("+00:00", ""),
        GOOD + "\n",
    ],
    ids=["cut", "no newline", "empty", "no fields", "repeated key", "no offset", "blank"],
)
def test_a_history_that_cannot_be_read_whole_refuses(machine: Machine, content: str) -> None:
    video_id, _ = ready(machine)
    record(machine, content, name="20260101-mac (conflicted copy).jsonl")

    answer = ask(video_id)

    assert answer.codes == {I.HISTORY_UNREADABLE}
    (blocker,) = answer.impediments
    assert blocker.detail == "events/20260101-mac (conflicted copy).jsonl"


def test_a_resume_after_the_pause_lets_it_go(machine: Machine) -> None:
    video_id, _ = ready(machine)
    record(
        machine,
        line("project.resumed", "uno", later(-10)),
        line("project.paused", "uno", later(-20)),
    )

    assert ask(video_id).allowed


@pytest.mark.parametrize("seconds", [0, 30], ids=["same instant", "later"])
def test_a_revocation_lost_by_the_manifest_voids_the_owner_approval(
    machine: Machine, seconds: int
) -> None:
    video_id, _ = ready(machine)
    record(machine, line("authorization.revoked", "insta", later(seconds, approved_at(machine))))

    assert ask(video_id).codes == {I.APPROVAL_REVOKED}
    # Must not change: the approval of story 2.7 answers the same.
    assert video_approval("uno", video_id).allowed


def test_a_revocation_before_the_approval_or_of_another_account_voids_nothing(
    machine: Machine,
) -> None:
    video_id, _ = ready(machine)
    record(
        machine,
        line("authorization.revoked", "insta", later(-1, approved_at(machine))),
        line("authorization.revoked", "otra", later(30)),
    )

    assert ask(video_id).allowed


def test_a_revocation_in_the_manifest_voids_and_a_replacement_does_not(machine: Machine) -> None:
    video_id, _ = ready(machine)
    authorize = ("project", "authorize", "uno", "insta")
    machine.ok(*authorize, "--mode", "per_video", "--source", "a")
    machine.ok(*authorize, "--mode", "standing", "--source", "b")
    (machine.folder() / "events").rename(machine.folder() / "lost")
    assert ask(video_id).allowed

    machine.ok(*authorize, "--revoke", "--source", "c")
    (machine.folder() / "events").rename(machine.folder() / "lost-too")

    assert ask(video_id).codes == {I.APPROVAL_REVOKED}


def test_miguel_can_approve_again_after_a_revocation(machine: Machine) -> None:
    video_id, render_id = ready(machine)
    again = approvals.approve(video_id, render_id, "--source", "msg-9")
    videos.refused(machine, 5, "INVALID_TRANSITION", *again)
    revoked = line("authorization.revoked", "insta", later(-3600))
    record(machine, revoked)
    edit = videos.read(videos.manifest(machine))
    for entry in (edit["approval"], edit["decisions"][-1]):
        entry["approved_at" if "approved_at" in entry else "at"] = later(-7200)
    videos.manifest(machine).write_text(json.dumps(edit))
    assert ask(video_id).codes == {I.APPROVAL_REVOKED}

    machine.ok(*again)

    assert ask(video_id).allowed


@pytest.mark.parametrize("seconds", [0, 30], ids=["same instant", "later"])
def test_a_revocation_only_in_the_history_beats_the_standing_grant(
    machine: Machine, seconds: int
) -> None:
    video_id = standing(machine)
    at = later(seconds, granted_at(machine))
    record(machine, line("authorization.revoked", "insta", at))

    assert ask(video_id).codes >= {I.AUTHORIZATION_REVOKED}


def test_a_narrower_grant_lost_by_the_manifest_refuses(machine: Machine) -> None:
    video_id = standing(machine)
    at = later(30, granted_at(machine))
    record(machine, line("authorization.granted", "insta", at, "per_video:*"))

    assert ask(video_id).codes == {I.AUTHORIZATION_SUPERSEDED}


def test_an_entry_that_expires_is_not_understood_and_refuses(machine: Machine) -> None:
    """No authorization expires today: a field that says so must not be ignored."""
    video_id = standing(machine)
    project_file(machine, lambda p: p["authorizations"][-1].update(expires_at=later(-60)))

    assert ask(video_id).codes == {I.PROJECT_UNREADABLE}


def test_the_account_of_another_project_covers_nothing(machine: Machine) -> None:
    video_id, _ = ready(machine)
    permissions.account(machine, "ajena")
    machine.create("dos")
    machine.ok("project", "add-account", "dos", "ajena")
    permissions.enable(machine, "ajena")
    authorize = ("project", "authorize", "dos", "ajena", "--mode", "standing", "--source", "m")
    machine.ok(*authorize)
    before = tree(machine.store)

    assert ask(video_id, "ajena").codes == {I.ACCOUNT_NOT_LINKED}
    assert ask(video_id, project_id="dos", account_id="ajena").codes >= {I.VIDEO_UNREADABLE}
    assert tree(machine.store) == before


@pytest.mark.parametrize("control", [None, lambda folder, render: False])
def test_quality_that_nothing_proves_did_not_pass(
    machine: Machine, control: Callable[..., bool] | None
) -> None:
    video_id, _ = ready(machine)

    assert ask(video_id, control=control).codes == {I.QUALITY_NOT_PASSED}


def test_the_clock_that_judges_the_history_is_the_one_given(machine: Machine) -> None:
    video_id, _ = ready(machine)
    past = datetime.now(UTC) - timedelta(days=1)
    record(machine, line("project.resumed", "uno", later()))

    assert ask(video_id, now=lambda: past).codes == {I.HISTORY_FROM_THE_FUTURE}


def test_a_pause_while_the_file_is_hashed_is_not_missed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, _ = ready(machine)
    digest = render_files.FileRenders.digest

    def late(self: render_files.FileRenders, folder: str, path: str) -> Any:
        (machine.store / "PAUSE").write_text("")
        return digest(self, folder, path)

    monkeypatch.setattr(render_files.FileRenders, "digest", late)

    assert ask(video_id).codes >= {I.STATE_CHANGED, I.STORE_PAUSED}
