"""`mcc publish draft` (story 5.3, E05-REQ-05 and INV-7, 10 and 13)."""

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.workspace.adapters.outbound.manifests import TextFolder
from tests.integration import test_approval as approvals
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree
ready = sending.ready
SECRET = approvals.SECRET


def draft(video_id: str, *extra: str, project_id: str = "uno", account: str = "insta") -> list[str]:
    args = ["publish", "draft", video_id, "--project", project_id, "--account", account]
    return [*args, *(extra if "--caption" in extra else ("--caption", "Hola #uno", *extra))]


def path(m: Machine, slug: str = "mi-video", account: str = "insta") -> Path:
    return videos.manifest(m, slug).parent / "publications" / f"{account}.json"


def refused(m: Machine, exit_code: int, code: str, args: list[str]) -> dict[str, Any]:
    return videos.refused(m, exit_code, code, *args)


def put(m: Machine, slug: str = "mi-video", **changes: Any) -> None:
    content = json.loads(path(m, slug).read_text())
    path(m, slug).write_text(json.dumps(content | changes))


SENT: dict[str, Any] = {
    "status": "published",
    "scheduled_at": "2026-12-01T10:00:00+01:00",
    "post_id": "1",
    "published_at": "2026-12-01T10:00:00+01:00",
}


def test_a_draft_is_bound_to_the_approved_file_and_labelled(machine: Machine) -> None:
    video_id, render_id = ready(machine)

    data = machine.ok(*draft(video_id, "--title", "T", "--cover-at", "1.5"))["data"]

    publication = json.loads(path(machine).read_text())
    jsonschema.validate(publication, load("publication.schema.json"))
    assert data["publication"] == publication
    assert data["changed"] is True
    assert (publication["status"], publication["render_id"]) == ("draft", render_id)
    assert publication["sha256"] == approvals.digest(approvals.CONTENT)
    assert publication["ai_label"] is True
    assert publication["attempts"] == []
    # No render passed any control in this test: it only stops sending.
    assert data["blocks"] == ["quality_not_passed"]
    event = machine.events()[-1]
    assert (event["type"], event["subject_id"]) == (
        "publication.drafted",
        publication["publication_id"],
    )


def test_repeating_it_changes_nothing_and_another_text_keeps_the_identity(
    machine: Machine,
) -> None:
    video_id, _ = ready(machine)
    first = machine.ok(*draft(video_id))["data"]["publication"]
    before = tree(machine.store)

    assert machine.ok(*draft(video_id))["data"]["changed"] is False
    assert tree(machine.store) == before
    second = machine.ok(*draft(video_id, "--caption", "Otro"))["data"]["publication"]

    assert second["publication_id"] == first["publication_id"]
    assert second["caption"] == "Otro"


def test_a_dry_run_writes_nothing(machine: Machine) -> None:
    video_id, _ = ready(machine)
    before = tree(machine.store)

    data = machine.ok(*draft(video_id, "--dry-run"))["data"]

    assert (data["changed"], data["plan"]) == (False, {"changes": True})
    assert tree(machine.store) == before


def test_a_paused_project_and_a_disabled_account_may_still_be_drafted(machine: Machine) -> None:
    video_id, _ = ready(machine)
    machine.ok("project", "pause", "uno")
    sending.account_file(machine, lambda a: a["publishing"].update(enabled=False))

    data = machine.ok(*draft(video_id))["data"]

    assert {"account_disabled", "project_paused"} <= set(data["blocks"])


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        (("--caption", SECRET), "caption"),
        (("--title", SECRET), "title"),
        (("--caption", "a\x00b"), "caption"),
        (("--caption", "a" * 10_001), "caption"),
        (("--cover-at", "-1"), "cover_at_s"),
        (("--no-ai-label",), "ai_label"),
    ],
    ids=["secret", "secret title", "control", "too long", "negative", "no label"],
)
def test_what_cannot_be_stored_is_refused_and_not_repeated(
    machine: Machine, extra: tuple[str, ...], field: str
) -> None:
    video_id, _ = ready(machine)

    document = refused(machine, 3, "PUBLICATION_INVALID", draft(video_id, *extra))

    assert document["error"]["details"]["field"] == field
    assert SECRET not in json.dumps(document)


def test_only_what_is_approved_and_unchanged_is_drafted(machine: Machine) -> None:
    video_id, _ = ready(machine)
    approvals.render_file(machine, "v001.mp4", b"one byte more")
    refused(machine, 5, "RENDER_CHANGED", draft(video_id))
    approvals.render_file(machine, "v001.mp4")
    videos.put(machine, "review")
    refused(machine, 5, "INVALID_TRANSITION", draft(video_id))


def test_a_revocation_only_in_the_history_stops_the_draft(machine: Machine) -> None:
    video_id, _ = ready(machine)
    sending.record(machine, sending.line("authorization.revoked", "insta", sending.later(30)))

    refused(machine, 5, "INVALID_TRANSITION", draft(video_id))


def test_the_account_must_be_linked_and_of_a_supported_network(machine: Machine) -> None:
    video_id, _ = ready(machine)
    refused(machine, 4, "ACCOUNT_NOT_FOUND", draft(video_id, account="otra"))
    permissions.account(machine, "otra")
    refused(machine, 4, "ACCOUNT_NOT_LINKED", draft(video_id, account="otra"))
    refused(machine, 3, "INVALID_IDENTIFIER", draft(video_id, account="../x"))
    sending.account_file(machine, lambda a: a.update(platform="youtube"))
    refused(machine, 3, "PUBLICATION_INVALID", draft(video_id))


@pytest.mark.parametrize(
    ("changes", "code", "exit_code"),
    [
        (SENT, "ALREADY_PUBLISHED", 5),
        (SENT | {"status": "measured"}, "ALREADY_PUBLISHED", 5),
        (SENT | {"status": "publishing"}, "ALREADY_PUBLISHED", 5),
        (
            {"status": "scheduled", "scheduled_at": "2027-01-01T10:00:00+01:00"},
            "INVALID_TRANSITION",
            5,
        ),
        ({"video_id": "vid_" + "0" * 26}, "MANIFEST_INVALID", 3),
        ({"surprise": 1}, "MANIFEST_INVALID", 3),
    ],
    ids=["published", "measured", "publishing", "scheduled", "other video", "unknown field"],
)
def test_what_is_scheduled_or_sent_is_not_redrafted(
    machine: Machine, changes: dict[str, Any], code: str, exit_code: int
) -> None:
    video_id, _ = ready(machine)
    machine.ok(*draft(video_id))
    put(machine, **changes)

    refused(machine, exit_code, code, draft(video_id, "--caption", "Nuevo"))


def test_a_video_the_old_system_published_is_not_drafted(machine: Machine) -> None:
    video_id, _ = ready(machine)
    videos.edit(videos.manifest(machine), legacy={"publication": "published"})

    refused(machine, 5, "ALREADY_PUBLISHED", draft(video_id))


def second_project(m: Machine) -> str:
    """The same file, approved in project `dos` for the same account."""
    videos.project(m, "dos")
    video_id = videos.new_video(m, "copia", "dos")
    approvals.render_file(m, "v001.mp4", slug="copia", project_id="dos")
    render_id = approvals.register(video_id, project_id="dos")["render"]["render_id"]
    videos.put(m, "review", "copia", "dos")
    m.ok(*approvals.approve(video_id, render_id, project_id="dos"))
    m.ok("project", "add-account", "dos", "insta")
    return video_id


def test_the_same_file_that_went_out_in_another_project_is_a_duplicate(
    machine: Machine,
) -> None:
    video_id, _ = ready(machine)
    machine.ok(*draft(video_id))
    copy = second_project(machine)
    other = tree(machine.folder("uno"))
    machine.ok(*draft(copy, project_id="dos"))
    # INV-13.4: drafting in one project leaves the other as it was.
    assert tree(machine.folder("uno")) == other

    put(machine, **SENT)

    refused(machine, 5, "DUPLICATE_CONTENT", draft(copy, "--caption", "x", project_id="dos"))
    # Another account is another matter: scheduling will ask for confirmation.
    permissions.account(machine, "otra")
    machine.ok("project", "add-account", "dos", "otra")
    machine.ok(*draft(copy, project_id="dos", account="otra"))
    # What cannot be read might be the publication that already went out.
    path(machine).write_text("{")
    refused(machine, 3, "MANIFEST_INVALID", draft(copy, project_id="dos"))


def test_a_publication_written_meanwhile_is_not_overwritten(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id, _ = ready(machine)
    write = TextFolder.write

    def late(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Any:
        path(machine).parent.mkdir(exist_ok=True)
        path(machine).write_text("from another machine")
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", late)

    exit_code, document = machine.run(*draft(video_id))

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert path(machine).read_text() == "from another machine"
