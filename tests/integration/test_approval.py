"""E02-REQ-05.6 to 05.10, 06.3, INV-6.2, 6.3 and 13.3: an approval is of what was seen."""

import hashlib
import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound import renders as render_files
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.adapters.outbound.manifests import ManifestFolder
from mcc.workspace.api import register_render, video_approval
from mcc.workspace.domain.approval import HashedRender
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_video as videos
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree
project, new_video, manifest, read, edit, put, refused = (
    videos.project,
    videos.new_video,
    videos.manifest,
    videos.read,
    videos.edit,
    videos.put,
    videos.refused,
)

CONTENT = b"the first render " * 100
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4
UNKNOWN_RENDER = "rnd_" + "0" * 26


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def render_file(
    m: Machine, name: str, content: bytes = CONTENT, slug: str = "mi-video", project_id: str = "uno"
) -> Path:
    path = manifest(m, slug, project_id).parent / "renders" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)
    return path


def register(
    video_id: str,
    name: str = "v001.mp4",
    kind: str = "final",
    project_id: str = "uno",
    **options: Any,
) -> dict[str, Any]:
    result = register_render(
        project_id, video_id, f"renders/{name}", kind, 28.4, request_id="req-r", **options
    )
    return dict(result.data or {})


def reviewed(m: Machine, slug: str = "mi-video") -> tuple[str, str]:
    """A video in review with one final render: its identifier and the render's."""
    if not m.folder().exists():
        project(m)
    video_id = new_video(m, slug)
    render_file(m, "v001.mp4", slug=slug)
    render_id = register(video_id)["render"]["render_id"]
    put(m, "review", slug)
    return video_id, render_id


def approve(
    video_id: str,
    render_id: str,
    *extra: str,
    by: str = "owner",
    project_id: str = "uno",
) -> tuple[str, ...]:
    args = ("video", "approve", video_id, "--project", project_id, "--render", render_id)
    source = () if by != "owner" or "--source" in extra else ("--source", "msg-7")
    return (*args, "--by", by, *source, *extra)


def reject(video_id: str, *extra: str) -> tuple[str, ...]:
    return ("video", "reject", video_id, "--project", "uno", *extra)


def approved(m: Machine, slug: str = "mi-video") -> tuple[str, str]:
    video_id, render_id = reviewed(m, slug)
    m.ok(*approve(video_id, render_id))
    return video_id, render_id


# Approve.


@pytest.mark.parametrize("status", videos.STATES)
def test_only_a_video_in_review_is_approved(machine: Machine, status: str) -> None:
    video_id, render_id = reviewed(machine)
    put(machine, status)

    if status == "review":
        assert machine.ok(*approve(video_id, render_id))["data"]["video"]["status"] == "approved"
        return
    document = refused(machine, 5, "INVALID_TRANSITION", *approve(video_id, render_id))
    details = document["error"]["details"]
    assert details["from"] == status and details["to"] == "approved"
    assert all(to in document["error"]["message"] for to in details["allowed"])
    refused(machine, 5, "INVALID_TRANSITION", *reject(video_id, "--reason", "no"))


def test_the_approval_holds_what_was_seen_who_when_and_from_where(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    target = manifest(machine).parent / "renders" / "v001.mp4"
    before = (target.read_bytes(), target.stat().st_mtime_ns, target.stat().st_mode)
    revision = read(manifest(machine))["revision"]

    answer = machine.ok(*approve(video_id, render_id, "--actor", "owner"))

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert answer["data"] == {"changed": True, "video": content}
    approval = content["approval"]
    assert approval == {
        "render_id": render_id,
        "sha256": digest(CONTENT),
        "approved_by": "owner",
        "approved_at": approval["approved_at"],
        "source": "msg-7",
    }
    assert content["status"] == "approved" and content["revision"] == revision + 1
    assert [(d["decision"], d["render_id"], d["actor"]) for d in content["decisions"]] == [
        ("approved", render_id, "owner")
    ]
    event = machine.events()[-1]
    jsonschema.validate(event, load("event.schema.json"))
    assert (event["type"], event["from"], event["to"], event["actor"], event["source"]) == (
        "video.approved",
        "review",
        "approved",
        "owner",
        "msg-7",
    )
    assert (target.read_bytes(), target.stat().st_mtime_ns, target.stat().st_mode) == before
    shown = machine.ok("video", "show", video_id, "--project", "uno")["data"]["video"]
    assert shown["status"] == "approved"


def test_one_changed_byte_refuses_the_approval(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    render_file(machine, "v001.mp4", b"T" + CONTENT[1:])

    refused(machine, 5, "RENDER_CHANGED", *approve(video_id, render_id))

    assert read(manifest(machine))["status"] == "review"


def while_hashing(monkeypatch: pytest.MonkeyPatch, act: Callable[[], object]) -> list[str]:
    """Runs `act` once, after the first piece of the file that is hashed has been read."""
    real = getattr(render_files, "_chunks", None)
    ran: list[str] = []
    monkeypatch.setattr(render_files, "_CHUNK", 64, raising=False)

    def chunks(handle: int) -> Iterator[bytes]:
        assert real is not None
        for piece in real(handle):
            yield piece
            if not ran:
                ran.append("ran")
                act()

    monkeypatch.setattr(render_files, "_chunks", chunks, raising=False)
    return ran


def _renamed_over(target: Path) -> None:
    other = target.with_name("other.mp4")
    other.write_bytes(b"never seen")
    other.replace(target)


def _edited_in_place(target: Path) -> None:
    before = target.stat()
    time.sleep(0.05)  # so that the change time of the file system moves
    with target.open("r+b") as file:
        file.write(b"never seen")
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))


def _folder_swapped(target: Path) -> None:
    """The file that is open is not touched at all: only its path names another."""
    target.parent.rename(target.parent.with_name("renders.old"))
    target.parent.mkdir()
    target.write_bytes(b"never seen")


SWAPS = [_renamed_over, _edited_in_place, _folder_swapped]


@pytest.mark.parametrize("swap", SWAPS)
def test_a_file_swapped_while_it_is_hashed_does_not_count_as_approved(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, swap: Callable[[Path], None]
) -> None:
    video_id, _ = approved(machine)
    target = manifest(machine).parent / "renders" / "v001.mp4"
    ran = while_hashing(monkeypatch, lambda: swap(target))

    answer = video_approval("uno", video_id)

    assert ran
    assert (answer.allowed, answer.reason, answer.path) == (False, "render_changed", None)


@pytest.mark.parametrize("swap", SWAPS)
def test_a_file_swapped_while_it_is_hashed_is_not_approved(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, swap: Callable[[Path], None]
) -> None:
    video_id, render_id = reviewed(machine)
    target = manifest(machine).parent / "renders" / "v001.mp4"
    ran = while_hashing(monkeypatch, lambda: swap(target))

    result, document = machine.run(*approve(video_id, render_id))

    assert ran
    assert (result, document["error"]["code"]) == (5, "RENDER_CHANGED")
    assert read(manifest(machine))["status"] == "review"


MEANWHILE = [
    ("new_final_render", "not_approved"),
    ("pause", "project_paused"),
    ("archive", "project_archived"),
    ("store", "store_paused"),
    ("status", "not_approved"),
    ("revision", "state_changed"),
    ("project", "state_changed"),
]


@pytest.mark.parametrize(("change", "reason"), MEANWHILE)
def test_what_changes_while_the_file_is_hashed_is_not_missed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, change: str, reason: str
) -> None:
    video_id, _ = approved(machine)

    def act() -> None:
        if change == "new_final_render":
            render_file(machine, "v002.mp4", b"two")
            register(video_id, "v002.mp4")
        elif change in ("pause", "archive"):
            machine.ok("project", change, "uno")
        elif change == "store":
            (machine.store / "PAUSE").touch()
        elif change == "status":
            edit(manifest(machine), status="review")
        elif change == "revision":
            edit(manifest(machine), title="Otro")
        else:
            path = machine.folder() / "project.yaml"
            path.write_text(yaml.safe_dump(yaml.safe_load(path.read_text()) | {"name": "Otro"}))

    ran = while_hashing(monkeypatch, act)

    answer = video_approval("uno", video_id)

    assert ran
    assert (answer.allowed, answer.reason, answer.path) == (False, reason, None)


def _missing(target: Path, outside: Path) -> None:
    target.unlink()


def _linked(target: Path, outside: Path) -> None:
    outside.write_bytes(CONTENT)
    target.unlink()
    target.symlink_to(outside)


def _linked_inside(target: Path, outside: Path) -> None:
    other = target.with_name("other.mp4")
    target.rename(other)
    target.symlink_to(other)


def _linked_folder(target: Path, outside: Path) -> None:
    target.parent.rename(outside)
    target.parent.symlink_to(outside)


def _pipe(target: Path, outside: Path) -> None:
    target.unlink()
    os.mkfifo(target)


BROKEN = [
    (_missing, 4, "RENDER_NOT_FOUND", "render_missing"),
    (_linked, 3, "PATH_OUTSIDE_PROJECT", "render_outside"),
    (_linked_inside, 3, "PATH_OUTSIDE_PROJECT", "render_outside"),
    (_linked_folder, 3, "PATH_OUTSIDE_PROJECT", "render_outside"),
    (_pipe, 3, "RENDER_UNREADABLE", "render_unreadable"),
]


@pytest.mark.parametrize(("damage", "exit_code", "code", "reason"), BROKEN)
def test_a_render_that_is_not_a_plain_file_inside_is_never_approved(
    machine: Machine,
    tmp_path: Path,
    damage: Any,
    exit_code: int,
    code: str,
    reason: str,
) -> None:
    video_id, render_id = reviewed(machine)
    damage(manifest(machine).parent / "renders" / "v001.mp4", tmp_path / "outside")

    refused(machine, exit_code, code, *approve(video_id, render_id))
    refused(machine, exit_code, code, "asset", "resolve", render_id, "--project", "uno")


@pytest.mark.parametrize(("damage", "exit_code", "code", "reason"), BROKEN)
def test_an_approval_stops_holding_when_its_file_is_broken(
    machine: Machine,
    tmp_path: Path,
    damage: Any,
    exit_code: int,
    code: str,
    reason: str,
) -> None:
    video_id, _ = approved(machine)
    damage(manifest(machine).parent / "renders" / "v001.mp4", tmp_path / "outside")

    answer = video_approval("uno", video_id)

    assert (answer.allowed, answer.reason, answer.path) == (False, reason, None)


def test_the_render_seen_must_be_the_current_final_one(machine: Machine) -> None:
    video_id, first = reviewed(machine)
    render_file(machine, "p002.mp4", b"preview")
    preview = register(video_id, "p002.mp4", "preview")["render"]["render_id"]
    _, foreign = reviewed(machine, "otro")

    refused(machine, 5, "RENDER_SUPERSEDED", *approve(video_id, preview))
    refused(machine, 4, "RENDER_NOT_FOUND", *approve(video_id, foreign))
    refused(machine, 4, "RENDER_NOT_FOUND", *approve(video_id, UNKNOWN_RENDER))

    render_file(machine, "v003.mp4", b"second final")
    second = register(video_id, "v003.mp4")["render"]["render_id"]

    refused(machine, 5, "RENDER_SUPERSEDED", *approve(video_id, first))
    machine.ok(*approve(video_id, second))
    assert read(manifest(machine))["approval"]["sha256"] == digest(b"second final")


def test_without_a_final_render_there_is_nothing_to_approve(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    render_file(machine, "p001.mp4")
    preview = register(video_id, "p001.mp4", "preview")["render"]["render_id"]
    put(machine, "review")

    refused(machine, 5, "RENDER_SUPERSEDED", *approve(video_id, preview))


@pytest.mark.parametrize(
    "extra",
    [("--by", "owner"), ("--by", "owner", "--source", "  "), ()],
)
def test_an_owner_approval_says_where_it_comes_from(
    machine: Machine, extra: tuple[str, ...]
) -> None:
    video_id, render_id = reviewed(machine)

    refused(
        machine,
        2,
        "USAGE_ERROR",
        *("video", "approve", video_id, "--project", "uno", "--render", render_id, *extra),
    )


def test_bad_values_are_refused_and_never_repeated(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    base = ("video", "approve", video_id, "--project", "uno")

    for code, exit_code, args in (
        ("INVALID_IDENTIFIER", 3, approve(video_id, SECRET)),
        ("INVALID_IDENTIFIER", 3, approve(SECRET, render_id)),
        ("USAGE_ERROR", 2, (*base, "--render", render_id, "--by", SECRET)),
        ("USAGE_ERROR", 2, (*base, "--by", "owner", "--source", "msg-1")),
        ("USAGE_ERROR", 2, approve(video_id, render_id, "--source", SECRET, by="standing")),
        ("INVALID_IDENTIFIER", 3, ("asset", "resolve", SECRET, "--project", "uno")),
    ):
        document = refused(machine, exit_code, code, *args)
        assert SECRET not in json.dumps(document)


def test_a_dry_run_of_a_decision_writes_nothing(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    before = tree(machine.store)

    data = machine.ok(*approve(video_id, render_id, "--dry-run"))["data"]
    other = machine.ok(*reject(video_id, "--reason", "no", "--dry-run"))["data"]

    assert data["plan"] == {
        "from": "review",
        "to": "approved",
        "render_id": render_id,
        "sha256": digest(CONTENT),
    }
    assert other["plan"] == {"from": "review", "to": "rejected"}
    assert (data["changed"], other["changed"]) == (False, False)
    assert tree(machine.store) == before
    render_file(machine, "v001.mp4", b"changed")
    refused(machine, 5, "RENDER_CHANGED", *approve(video_id, render_id, "--dry-run"))


def test_an_archived_project_takes_no_decision(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    machine.ok("project", "archive", "uno")

    for by in ("owner", "standing"):
        refused(machine, 5, "INVALID_TRANSITION", *approve(video_id, render_id, by=by))
    refused(machine, 5, "INVALID_TRANSITION", *reject(video_id, "--reason", "no"))


def test_a_write_from_another_machine_while_approving_is_a_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, render_id = reviewed(machine)
    real = render_files.FileRenders.digest

    def meanwhile(files: render_files.FileRenders, folder: str, path: str) -> HashedRender:
        edit(manifest(machine), title="Otra máquina")
        return real(files, folder, path)

    monkeypatch.setattr(render_files.FileRenders, "digest", meanwhile)

    result, document = machine.run(*approve(video_id, render_id))

    assert (result, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    content = read(manifest(machine))
    assert (content["status"], content["title"]) == ("review", "Otra máquina")
    assert [e for e in machine.events() if e["type"] == "video.approved"] == []


# Standing authorizations.


def standing(m: Machine, *extra: str, enabled: bool = True) -> None:
    permissions.account(m)
    if enabled:
        permissions.enable(m)
    m.ok("project", "add-account", "uno", "insta")
    m.ok(
        "project",
        "authorize",
        "uno",
        "insta",
        "--mode",
        "standing",
        "--source",
        "msg-standing",
        *extra,
    )


def revoke(m: Machine) -> None:
    m.ok("project", "authorize", "uno", "insta", "--revoke", "--source", "msg-stop")


def test_standing_needs_an_authorization_in_force(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    order = approve(video_id, render_id, by="standing")

    refused(machine, 6, "AUTHORIZATION_REQUIRED", *order)
    standing(machine)
    revoke(machine)
    refused(machine, 6, "AUTHORIZATION_REQUIRED", *order)
    standing(machine)
    machine.ok(*order)

    approval = read(manifest(machine))["approval"]
    assert (approval["approved_by"], approval["source"]) == ("standing", "msg-standing")
    assert machine.events()[-1]["source"] == "msg-standing"
    assert video_approval("uno", video_id).allowed
    revoke(machine)
    answer = video_approval("uno", video_id)
    assert (answer.allowed, answer.reason) == (False, "no_standing_authorization")


@pytest.mark.parametrize("source", ["msg-standing", "msg-again"])
def test_a_revoked_authorization_does_not_revive_its_approvals(
    machine: Machine, source: str
) -> None:
    video_id, render_id = reviewed(machine)
    standing(machine)
    machine.ok(*approve(video_id, render_id, by="standing"))
    revoke(machine)

    machine.ok(*("project", "authorize", "uno", "insta", "--mode", "standing", "--source", source))

    answer = video_approval("uno", video_id)
    assert (answer.allowed, answer.reason) == (False, "no_standing_authorization")
    render_file(machine, "v002.mp4", b"two")
    second = register(video_id, "v002.mp4")["render"]["render_id"]
    machine.ok(*approve(video_id, second, by="standing"))
    assert video_approval("uno", video_id).allowed


def test_an_authorization_revoked_while_the_file_is_hashed_is_not_missed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, render_id = reviewed(machine)
    standing(machine)
    machine.ok(*approve(video_id, render_id, by="standing"))
    ran = while_hashing(monkeypatch, lambda: revoke(machine))

    answer = video_approval("uno", video_id)

    assert ran
    assert (answer.allowed, answer.reason) == (False, "no_standing_authorization")


@pytest.mark.parametrize("case", ["disabled", "format", "per_video", "paused", "store"])
def test_standing_fails_closed(machine: Machine, case: str) -> None:
    video_id, render_id = reviewed(machine)
    if case == "format":
        standing(machine, "--format", "reel")
    else:
        standing(machine, enabled=case != "disabled")
    if case == "per_video":
        machine.ok(
            *("project", "authorize", "uno", "insta", "--mode", "per_video", "--source", "m")
        )
    if case == "paused":
        machine.ok("project", "pause", "uno")
    if case == "store":
        (machine.store / "PAUSE").touch()

    refused(machine, 6, "AUTHORIZATION_REQUIRED", *approve(video_id, render_id, by="standing"))


def test_a_scoped_authorization_covers_the_format_of_the_video(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    edit(
        manifest(machine),
        experiment={"learning_id": "a", "variable": "hook", "format": "reel", "hook": None},
    )
    standing(machine, "--format", "reel")

    machine.ok(*approve(video_id, render_id, by="standing"))


def test_an_authorization_of_another_project_covers_nothing(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    project(machine, "dos")
    permissions.account(machine)
    permissions.enable(machine)
    machine.ok("project", "add-account", "dos", "insta")
    machine.ok(*("project", "authorize", "dos", "insta", "--mode", "standing", "--source", "m"))
    machine.ok("project", "add-account", "uno", "insta")

    refused(machine, 6, "AUTHORIZATION_REQUIRED", *approve(video_id, render_id, by="standing"))


# Reject.


@pytest.mark.parametrize("extra", [(), ("--reason", ""), ("--reason", "   ")])
def test_rejecting_needs_a_reason(machine: Machine, extra: tuple[str, ...]) -> None:
    video_id, _ = reviewed(machine)

    refused(machine, 2, "USAGE_ERROR", *reject(video_id, *extra))


def test_a_reason_with_a_credential_is_refused_without_repeating_it(machine: Machine) -> None:
    video_id, _ = reviewed(machine)
    secret = "sk-" + "a1B2" * 10

    error = refused(machine, 2, "USAGE_ERROR", *reject(video_id, "--reason", f"Mira {secret}"))

    assert secret not in str(error)


def test_a_rejection_keeps_its_reason(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)

    data = machine.ok(*reject(video_id, "--reason", "El ritmo", "--actor", "owner"))["data"]

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert data == {"changed": True, "video": content}
    assert (content["status"], content["approval"]) == ("rejected", None)
    assert [
        (d["decision"], d["reason"], d["render_id"], d["actor"]) for d in content["decisions"]
    ] == [("rejected", "El ritmo", render_id, "owner")]
    event = machine.events()[-1]
    assert (event["type"], event["from"], event["to"], event["reason"], event["actor"]) == (
        "video.rejected",
        "review",
        "rejected",
        "El ritmo",
        "owner",
    )
    assert not video_approval("uno", video_id).allowed


def test_every_decision_is_kept(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    machine.ok(*reject(video_id, "--reason", "uno"))
    put(machine, "review")
    machine.ok(*approve(video_id, render_id))
    render_file(machine, "v002.mp4", b"two")
    second = register(video_id, "v002.mp4")["render"]["render_id"]
    machine.ok(*approve(video_id, second))

    decisions = read(manifest(machine))["decisions"]

    assert [(d["decision"], d["render_id"], d["sha256"]) for d in decisions] == [
        ("rejected", render_id, digest(CONTENT)),
        ("approved", render_id, digest(CONTENT)),
        ("approved", second, digest(b"two")),
    ]


# Renders.


def test_a_new_final_render_sends_an_approved_video_back_to_review(machine: Machine) -> None:
    video_id, first = approved(machine)
    earlier = read(manifest(machine))["approval"]
    render_file(machine, "v002.mp4", b"two")

    data = register(video_id, "v002.mp4")

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert data["changed"] is True and data["video"] == content
    assert (content["status"], content["approval"]) == ("review", None)
    assert [(r["version"], r["sha256"]) for r in content["renders"]] == [
        (1, digest(CONTENT)),
        (2, digest(b"two")),
    ]
    assert content["renders"][1] == data["render"]
    assert data["render"]["render_id"] != first
    assert content["decisions"][0]["sha256"] == earlier["sha256"]
    history = [(e["type"], e["from"], e["to"]) for e in machine.events()]
    assert history == [
        ("video.render_registered", "idea", "idea"),
        ("video.approved", "review", "approved"),
        ("video.review_requested", "approved", "review"),
    ]
    answer = video_approval("uno", video_id)
    assert (answer.allowed, answer.reason) == (False, "not_approved")


def test_an_approval_written_without_history_is_not_lost(machine: Machine) -> None:
    video_id, _ = reviewed(machine)
    put(machine, "approved")
    render_file(machine, "v002.mp4", b"two")

    register(video_id, "v002.mp4")

    decisions = read(manifest(machine))["decisions"]
    assert [(d["decision"], d["render_id"], d["source"]) for d in decisions] == [
        ("approved", "rnd_1", "msg-1")
    ]


def test_a_preview_keeps_the_state_and_the_approval(machine: Machine) -> None:
    video_id, _ = approved(machine)
    before = read(manifest(machine))
    render_file(machine, "p002.mp4", b"preview")

    register(video_id, "p002.mp4", "preview")

    after = read(manifest(machine))
    assert (after["status"], after["approval"]) == ("approved", before["approval"])
    assert after["renders"][-1]["kind"] == "preview"
    assert machine.events()[-1]["type"] == "video.render_registered"
    assert video_approval("uno", video_id).allowed


@pytest.mark.parametrize("status", ["idea", "production", "render", "review", "rejected"])
def test_a_final_render_moves_only_an_approved_video(machine: Machine, status: str) -> None:
    project(machine)
    video_id = new_video(machine)
    put(machine, status)
    render_file(machine, "v001.mp4")

    register(video_id)

    assert read(manifest(machine))["status"] == status


def test_a_registered_render_never_changes(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    before = tree(machine.store)

    again = register(video_id)

    assert again["changed"] is False and again["render"]["render_id"] == render_id
    assert tree(machine.store) == before
    for kind, content in (("preview", CONTENT), ("final", b"other bytes")):
        render_file(machine, "v001.mp4", content)
        with pytest.raises(CommandError) as error:
            register(video_id, "v001.mp4", kind)
        assert error.value.code == "ALREADY_EXISTS"
    assert read(manifest(machine))["renders"][0]["sha256"] == digest(CONTENT)


@pytest.mark.parametrize(
    ("path", "kind", "duration", "code"),
    [
        ("renders/../../x.mp4", "final", 1.0, "PATH_OUTSIDE_PROJECT"),
        ("/etc/hostname", "final", 1.0, "PATH_OUTSIDE_PROJECT"),
        ("video.json", "final", 1.0, "PATH_OUTSIDE_PROJECT"),
        ("renders", "final", 1.0, "PATH_OUTSIDE_PROJECT"),
        ("renders/a\0b", "final", 1.0, "PATH_OUTSIDE_PROJECT"),
        ("renders/nada.mp4", "final", 1.0, "RENDER_NOT_FOUND"),
        ("renders/v001.mp4", "draft", 1.0, "MANIFEST_INVALID"),
        ("renders/v001.mp4", "final", -1.0, "MANIFEST_INVALID"),
        ("renders/v001.mp4", "final", float("nan"), "MANIFEST_INVALID"),
    ],
)
def test_a_render_that_makes_no_sense_is_not_registered(
    machine: Machine, path: str, kind: str, duration: float, code: str
) -> None:
    project(machine)
    video_id = new_video(machine)
    render_file(machine, "v001.mp4")
    before = tree(machine.store)

    with pytest.raises(CommandError) as error:
        register_render("uno", video_id, path, kind, duration, request_id="r")

    assert error.value.code == code
    assert tree(machine.store) == before


def test_no_render_for_an_archived_video_or_project_and_none_on_a_dry_run(
    machine: Machine,
) -> None:
    project(machine)
    video_id = new_video(machine)
    render_file(machine, "v001.mp4")
    before = tree(machine.store)

    assert register(video_id, dry_run=True)["changed"] is False
    assert tree(machine.store) == before
    put(machine, "archived")
    with pytest.raises(CommandError) as error:
        register(video_id)
    assert error.value.code == "INVALID_TRANSITION"
    put(machine, "idea")
    machine.ok("project", "archive", "uno")
    with pytest.raises(CommandError) as error:
        register(video_id)
    assert error.value.code == "INVALID_TRANSITION"
    assert read(manifest(machine))["renders"] == []


# Is it approved?


def test_an_approved_video_answers_with_the_file_that_was_seen(machine: Machine) -> None:
    video_id, render_id = approved(machine)

    answer = video_approval("uno", video_id)

    assert (answer.allowed, answer.reason) == (True, None)
    assert (answer.render_id, answer.sha256) == (render_id, digest(CONTENT))
    assert answer.path == str(manifest(machine).parent / "renders" / "v001.mp4")


def test_the_answer_is_about_that_video_and_that_project(machine: Machine) -> None:
    approved(machine)
    other, _ = reviewed(machine, "otro")
    project(machine, "dos")

    assert video_approval("uno", other).reason == "not_approved"
    with pytest.raises(CommandError) as error:
        video_approval("dos", other)
    assert error.value.code == "VIDEO_NOT_FOUND"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("file", "render_changed"),
        ("approval_sha", "approval_mismatch"),
        ("approval_render", "approval_mismatch"),
        ("render_sha", "approval_mismatch"),
        ("both_sha", "render_changed"),
        ("newer_render", "approval_mismatch"),
        ("preview_only", "approval_mismatch"),
        ("path", "render_outside"),
        ("standing", "no_standing_authorization"),
        ("paused", "project_paused"),
        ("archived", "project_archived"),
        ("store", "store_paused"),
    ],
)
def test_any_mismatch_means_not_approved(machine: Machine, change: str, reason: str) -> None:
    video_id, _ = approved(machine)
    path = manifest(machine)
    content = read(path)
    render, approval = content["renders"][0], content["approval"]
    other = "f" * 64
    if change == "file":
        render_file(machine, "v001.mp4", b"other")
    elif change == "approval_sha":
        edit(path, approval=approval | {"sha256": other})
    elif change == "approval_render":
        edit(path, approval=approval | {"render_id": UNKNOWN_RENDER})
    elif change == "render_sha":
        edit(path, renders=[render | {"sha256": other}])
    elif change == "both_sha":
        edit(
            path,
            renders=[render | {"sha256": other}],
            approval=approval | {"sha256": other},
            decisions=[content["decisions"][0] | {"sha256": other}],
        )
    elif change == "newer_render":
        newer = render | {"render_id": UNKNOWN_RENDER, "version": 2}
        edit(path, renders=[render, newer])
    elif change == "preview_only":
        edit(path, renders=[render | {"kind": "preview"}])
    elif change == "path":
        edit(path, renders=[render | {"path": "renders/../../../../x"}])
    elif change == "standing":
        edit(
            path,
            approval=approval | {"approved_by": "standing"},
            decisions=[content["decisions"][0] | {"approved_by": "standing"}],
        )
    elif change == "paused":
        machine.ok("project", "pause", "uno")
    elif change == "archived":
        machine.ok("project", "archive", "uno")
    else:
        (machine.store / "PAUSE").touch()

    answer = video_approval("uno", video_id)

    assert (answer.allowed, answer.reason, answer.path) == (False, reason, None)


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "  "},
        {"approved_by": ""},
        {"approved_by": "agent"},
        {"approved_at": "2999-01-01T00:00:00Z"},
        {"approved_at": "2026-02-30T00:00:00Z"},
        {"extra": True},
    ],
)
def test_a_hand_edited_approval_that_is_impossible_is_an_error(
    machine: Machine, changes: dict[str, object]
) -> None:
    video_id, _ = approved(machine)
    path = manifest(machine)
    edit(path, approval=read(path)["approval"] | changes)

    with pytest.raises(CommandError) as error:
        video_approval("uno", video_id)

    assert error.value.code == "MANIFEST_INVALID"


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "msg-other"},
        {"approved_by": "standing"},
        {"approved_at": "2026-01-01T00:00:00Z"},
        {
            "authorization": {
                "account_id": "insta",
                "granted_at": "2026-01-01T00:00:00Z",
                "number": 1,
            }
        },
    ],
)
def test_an_approval_without_its_decision_does_not_count(
    machine: Machine, changes: dict[str, object]
) -> None:
    video_id, _ = approved(machine)
    path = manifest(machine)
    edit(path, approval=read(path)["approval"] | changes)

    answer = video_approval("uno", video_id)

    assert (answer.allowed, answer.reason) == (False, "approval_mismatch")


def test_an_approval_copied_back_by_hand_does_not_count(machine: Machine) -> None:
    video_id, _ = approved(machine)
    path = manifest(machine)
    earlier = read(path)
    edit(path, decisions=[])
    assert video_approval("uno", video_id).reason == "approval_mismatch"
    edit(path, status="review", approval=None, decisions=earlier["decisions"])
    machine.ok(*reject(video_id, "--reason", "no"))

    edit(path, status="approved", approval=earlier["approval"])

    assert video_approval("uno", video_id).reason == "approval_mismatch"


def test_a_repeated_key_or_render_identifier_is_an_error(machine: Machine) -> None:
    video_id, _ = approved(machine)
    path = manifest(machine)
    original = path.read_text()
    render = read(path)["renders"][0]

    for text in (
        original.replace('"status": "approved"', '"status": "review", "status": "approved"'),
        json.dumps(read(path) | {"renders": [render, render | {"version": 2}]}),
        json.dumps(read(path) | {"renders": [render, render | {"render_id": UNKNOWN_RENDER}]}),
    ):
        path.write_text(text)
        with pytest.raises(CommandError) as error:
            video_approval("uno", video_id)
        assert error.value.code == "MANIFEST_INVALID"


# `asset resolve`.


def test_resolving_a_render_gives_its_file(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    _, other = reviewed(machine, "otro")

    data = machine.ok("asset", "resolve", render_id, "--project", "uno")["data"]

    assert data == {
        "render_id": render_id,
        "video_id": video_id,
        "kind": "final",
        "version": 1,
        "sha256": digest(CONTENT),
        "path": str(manifest(machine).parent / "renders" / "v001.mp4"),
        # A render registered from a file has no provenance.
        "created_at": None,
        "frame_rate": None,
        "parent_render_id": None,
    }
    second = machine.ok("asset", "resolve", other, "--project", "uno")["data"]
    assert second["path"] == str(manifest(machine, "otro").parent / "renders" / "v001.mp4")


def test_a_render_is_resolved_only_in_its_project(machine: Machine) -> None:
    _, render_id = reviewed(machine)
    project(machine, "dos")

    refused(machine, 4, "RENDER_NOT_FOUND", "asset", "resolve", render_id, "--project", "dos")
    refused(machine, 4, "RENDER_NOT_FOUND", "asset", "resolve", UNKNOWN_RENDER, "--project", "uno")


@pytest.mark.parametrize(
    "path", ["renders/../../../../../etc/hostname", "../x.mp4", "/etc/hostname"]
)
def test_a_path_that_leaves_the_video_is_not_resolved(machine: Machine, path: str) -> None:
    _, render_id = reviewed(machine)
    render = read(manifest(machine))["renders"][0]
    edit(manifest(machine), renders=[render | {"path": path}])

    refused(machine, 3, "PATH_OUTSIDE_PROJECT", "asset", "resolve", render_id, "--project", "uno")


def test_one_identifier_in_two_videos_is_not_resolved(machine: Machine) -> None:
    _, render_id = reviewed(machine)
    reviewed(machine, "otro")
    render = read(manifest(machine, "otro"))["renders"][0]
    edit(manifest(machine, "otro"), renders=[render | {"render_id": render_id}])

    document = refused(
        machine, 3, "MANIFEST_INVALID", "asset", "resolve", render_id, "--project", "uno"
    )

    assert document["error"]["details"]["field"] == "renders"


# The lock of the project.


def test_every_decision_and_render_takes_the_turn_of_the_project(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, render_id = reviewed(machine)
    held: list[str] = []
    seen: list[tuple[str, bool]] = []
    real_hold = FileLocks.hold

    @contextmanager
    def hold(locks: FileLocks, key: str) -> Iterator[None]:
        with real_hold(locks, key):
            held.append(key)
            try:
                yield
            finally:
                held.remove(key)

    def watched(name: str) -> None:
        real = getattr(ManifestFolder, name)

        def spy(folder: ManifestFolder, file: str, *args: Any) -> Any:
            if file == "video.json":
                seen.append((name, str(machine.folder() / "project.yaml") in held))
            return real(folder, file, *args)

        monkeypatch.setattr(ManifestFolder, name, spy)

    monkeypatch.setattr(FileLocks, "hold", hold)
    for name in ("load", "replace"):
        watched(name)

    machine.ok(*reject(video_id, "--reason", "no"))
    put(machine, "review")
    machine.ok(*approve(video_id, render_id))
    render_file(machine, "v002.mp4", b"two")
    register(video_id, "v002.mp4")

    assert [name for name, _ in seen].count("replace") == 3
    assert all(locked for _, locked in seen)


def test_the_manifest_of_an_account_is_not_needed_by_the_owner(machine: Machine) -> None:
    video_id, render_id = reviewed(machine)
    standing(machine)
    account = machine.store / "accounts" / "insta" / "account.yaml"
    account.write_text(yaml.safe_dump({"schema_version": 1}))

    refused(machine, 3, "MANIFEST_INVALID", *approve(video_id, render_id, by="standing"))
    machine.ok(*approve(video_id, render_id))
