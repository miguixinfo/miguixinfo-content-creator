"""`mcc publish schedule`, `unschedule` and `preflight` (story 5.3, part c)."""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from mcc.media.adapters.outbound.files import FileTools
from mcc.media.domain.video import Probe
from tests.integration import test_approval as approvals
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_draft as drafts
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.support.contracts import load
from tests.support.video_files import ffmpeg, make

Machine = state.Machine
machine = state.machine
tree = state.tree
draft = drafts.draft
path = drafts.path
put = drafts.put
refused = drafts.refused
SENT = drafts.SENT
SECRET = approvals.SECRET


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    """Small real videos, made once. A low frame rate: no limit is about it."""
    folder = tmp_path_factory.mktemp("files")
    made = {
        "good": {"frames": 20, "fps": 5},
        "long": {"frames": 475, "fps": 5},
        "short": {"frames": 10, "fps": 5},
        "wide": {"frames": 20, "fps": 5, "size": "1920x1080"},
        "mute": {"frames": 20, "fps": 5, "volume_db": None},
        "three": {"frames": 10, "fps": 5, "size": "1920x1080", "volume_db": None},
    }
    out = {name: make(folder / f"{name}.mp4", **kw).read_bytes() for name, kw in made.items()}  # type: ignore[arg-type]
    other = folder / "codec.mp4"
    ffmpeg("-i", str(folder / "good.mp4"), "-c:v", "mpeg4", "-c:a", "copy", str(other))
    out["codec"] = other.read_bytes()
    return out


def approved(m: Machine, content: bytes, slug: str = "mi-video", project_id: str = "uno") -> str:
    """A video of that file approved by Miguel; its manifest always declares 28.4 s."""
    if project_id != "uno":
        videos.project(m, project_id)
        video_id = videos.new_video(m, slug, project_id)
    else:
        videos.project(m)
        video_id = videos.new_video(m, slug)
    approvals.render_file(m, "v001.mp4", content, slug=slug, project_id=project_id)
    render_id = approvals.register(video_id, project_id=project_id)["render"]["render_id"]
    videos.put(m, "review", slug, project_id)
    m.ok(*approvals.approve(video_id, render_id, project_id=project_id))
    return video_id


def ready(m: Machine, content: bytes, caption: str = "Hola #uno") -> str:
    """Approved, with an enabled account `insta` and a draft."""
    video_id = approved(m, content)
    permissions.account(m)
    m.ok("project", "add-account", "uno", "insta")
    permissions.enable(m)
    m.ok(*draft(video_id, "--caption", caption))
    return video_id


def when(**delta: float) -> str:
    moment = datetime.now(UTC) + timedelta(**(delta or {"days": 2}))
    return moment.isoformat(timespec="seconds")


AT = when()


def order(
    name: str, video_id: str, *extra: str, project_id: str = "uno", account: str = "insta"
) -> list[str]:
    return ["publish", name, video_id, "--project", project_id, "--account", account, *extra]


def schedule(video_id: str, *extra: str, at: str = AT, **kw: str) -> list[str]:
    return order("schedule", video_id, "--at", at, *extra, **kw)


def path_in(m: Machine, project_id: str, slug: str) -> Path:
    return videos.manifest(m, slug, project_id).parent / "publications" / "insta.json"


def stored(m: Machine, slug: str = "mi-video") -> dict[str, Any]:
    content: dict[str, Any] = json.loads(path(m, slug).read_text())
    return content


def test_what_is_approved_and_fits_is_scheduled_and_recorded(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])

    data = machine.ok(*schedule(video_id))["data"]

    publication = stored(machine)
    jsonschema.validate(publication, load("publication.schema.json"))
    assert data["publication"] == publication
    assert data["changed"] is True
    assert publication["status"] == "scheduled"
    assert datetime.fromisoformat(publication["scheduled_at"]) == datetime.fromisoformat(AT)
    assert datetime.fromisoformat(data["scheduled_at_local"]) == datetime.fromisoformat(AT)
    assert data["scheduled_at_local"] != publication["scheduled_at"]
    assert data["blocks"] == ["quality_not_passed"]
    event = machine.events()[-1]
    assert (event["type"], event["from"], event["to"]) == (
        "publication.scheduled",
        "draft",
        "scheduled",
    )


def test_a_paused_project_and_a_disabled_account_may_still_be_scheduled(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok("project", "pause", "uno")
    sending.account_file(machine, lambda a: a["publishing"].update(enabled=False))

    data = machine.ok(*schedule(video_id))["data"]

    assert {"account_disabled", "project_paused"} <= set(data["blocks"])


@pytest.mark.parametrize(
    "at",
    [
        "2027-06-01T10:00:00",
        "2027-06-01",
        "mañana",
        "2027-13-01T10:00:00+01:00",
        "2027-06-01T10:00:00+99:00",
        "2027-06-01 10:00:00+01:00",
        when(minutes=-1),
        when(days=367),
        "9999-12-31T23:59:59-12:00",
        SECRET,
    ],
    ids=["no offset", "date", "word", "month", "offset", "space", "past", "far", "end", "secret"],
)
def test_a_time_without_offset_past_or_absurdly_far_is_refused(
    machine: Machine, files: dict[str, bytes], at: str
) -> None:
    video_id = ready(machine, files["good"])

    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id, at=at))

    assert document["error"]["details"]["field"] == "at"
    assert SECRET not in json.dumps(document)


def test_repeating_it_changes_nothing_and_the_hypothesis_stays_frozen(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    experiment = {"learning_id": "apr", "variable": "gancho", "format": "lista", "hook": None}
    videos.edit(videos.manifest(machine), experiment=experiment)
    machine.ok(*schedule(video_id))
    videos.edit(videos.manifest(machine), experiment=experiment | {"format": "otro"})
    before = tree(machine.store)

    data = machine.ok(*schedule(video_id))["data"]

    assert data["changed"] is False
    assert data["publication"]["experiment"] == experiment
    assert tree(machine.store) == before
    # Another time is another order: it has to be taken back first.
    refused(machine, 5, "INVALID_TRANSITION", schedule(video_id, at=when(days=3)))
    refused(machine, 5, "INVALID_TRANSITION", draft(video_id, "--caption", "Otro"))


def test_a_dry_run_writes_nothing(machine: Machine, files: dict[str, bytes]) -> None:
    video_id = ready(machine, files["good"])
    before = tree(machine.store)

    data = machine.ok(*schedule(video_id, "--dry-run"))["data"]

    assert (data["changed"], data["plan"]) == (False, {"changes": True})
    assert tree(machine.store) == before
    machine.ok(*schedule(video_id))
    before = tree(machine.store)
    machine.ok(*order("unschedule", video_id, "--dry-run"))
    assert tree(machine.store) == before


@pytest.mark.parametrize(
    ("name", "rules"),
    [
        ("long", ["duration"]),
        ("short", ["duration"]),
        ("wide", ["aspect"]),
        ("mute", ["audio"]),
        ("codec", ["video_codec"]),
        ("three", ["duration", "aspect", "audio"]),
    ],
)
def test_the_file_is_measured_and_every_limit_it_breaks_is_listed(
    machine: Machine, files: dict[str, bytes], name: str, rules: list[str]
) -> None:
    video_id = ready(machine, files[name])

    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))

    found = document["error"]["details"]["violations"]
    assert [v["rule"] for v in found] == rules
    assert all(v["limit"] and v["measured"] for v in found)
    assert stored(machine)["status"] == "draft"


def test_the_weight_the_text_and_what_is_not_a_video(
    machine: Machine, files: dict[str, bytes], tmp_path: Path
) -> None:
    heavy = tmp_path / "heavy.mp4"
    heavy.write_bytes(files["good"])
    with heavy.open("r+b") as handle:
        handle.truncate(100_000_001)
    video_id = ready(machine, heavy.read_bytes(), caption="#a " * 31)

    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))

    rules = [v["rule"] for v in document["error"]["details"]["violations"]]
    assert rules[0] == "hashtags"
    assert rules[1:] in (["size"], ["container"])


def test_an_unreadable_file_and_a_label_taken_off_by_hand_are_refused(
    machine: Machine,
) -> None:
    video_id = ready(machine, approvals.CONTENT, caption="x")
    put(machine, ai_label=False, caption="")

    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))

    rules = [v["rule"] for v in document["error"]["details"]["violations"]]
    assert rules == ["caption_empty", "container", "ai_label"]


def test_text_edited_by_hand_is_not_repeated(machine: Machine, files: dict[str, bytes]) -> None:
    video_id = ready(machine, files["good"])
    put(machine, caption=SECRET)

    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))
    code, preflight = machine.run(*order("preflight", video_id))

    assert SECRET not in json.dumps(document) + json.dumps(preflight)
    assert code != 0
    unknown: dict[str, Any] = {SECRET: 1}
    put(machine, caption="x", **unknown)
    document = refused(machine, 3, "MANIFEST_INVALID", schedule(video_id))
    assert SECRET not in json.dumps(document)
    refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id, "--source", SECRET))
    refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id, "--source", "  "))


def test_only_the_approved_bytes_of_the_publication_are_scheduled(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    approvals.render_file(machine, "v001.mp4", files["good"] + b"\0")
    refused(machine, 5, "RENDER_CHANGED", schedule(video_id))
    approvals.render_file(machine, "v001.mp4", files["good"])
    videos.put(machine, "review")
    refused(machine, 5, "INVALID_TRANSITION", schedule(video_id))
    videos.put(machine, "approved")
    put(machine, sha256="0" * 64)
    refused(machine, 5, "RENDER_CHANGED", schedule(video_id))


def test_bytes_that_change_while_being_measured_are_refused(
    machine: Machine, files: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id = ready(machine, files["good"])
    probe = FileTools.probe

    def swapped(self: FileTools, file: str) -> Probe:
        found = probe(self, file)
        Path(file).write_bytes(files["good"] + b"\0")
        return found

    monkeypatch.setattr(FileTools, "probe", swapped)

    code, document = machine.run(*schedule(video_id))

    assert (code, document["error"]["code"]) == (5, "RENDER_CHANGED")
    assert stored(machine)["status"] == "draft"


def test_without_a_draft_there_is_nothing_to_schedule(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    path(machine).unlink()

    refused(machine, 4, "PUBLICATION_NOT_FOUND", schedule(video_id))
    refused(machine, 4, "PUBLICATION_NOT_FOUND", order("unschedule", video_id))


def test_another_account_needs_a_confirmation_and_keeps_it(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    permissions.account(machine, "otra")
    machine.ok("project", "add-account", "uno", "otra")
    machine.ok(*draft(video_id, account="otra"))

    refused(machine, 5, "DUPLICATE_CONTENT", schedule(video_id, account="otra"))
    data = machine.ok(*schedule(video_id, "--source", "msg-9", account="otra"))["data"]

    assert data["publication"]["source"] == "msg-9"
    # The first one still repeats, and its preflight does not ask for anything.
    assert machine.ok(*schedule(video_id))["data"]["changed"] is False
    _, document = machine.run(*order("preflight", video_id))
    assert "source_required" not in codes(document["data"])


@pytest.mark.parametrize(
    "changes",
    [
        SENT,
        SENT | {"status": "measured"},
        SENT | {"status": "publishing"},
        {"status": "scheduled", "scheduled_at": AT},
    ],
    ids=["published", "measured", "publishing", "scheduled"],
)
def test_the_same_file_goes_once_through_an_account_in_any_project(
    machine: Machine, files: dict[str, bytes], changes: dict[str, Any]
) -> None:
    video_id = ready(machine, files["good"])
    copy = approved(machine, files["good"], "copia", "dos")
    machine.ok("project", "add-account", "dos", "insta")
    machine.ok(*draft(copy, project_id="dos"))
    put(machine, **changes)
    first = tree(machine.folder("uno"))

    refused(machine, 5, "DUPLICATE_CONTENT", schedule(copy, "--source", "m", project_id="dos"))

    assert tree(machine.folder("uno")) == first
    # The video of the other project cannot be reached through this one (INV-13).
    for name in ("schedule", "unschedule", "preflight"):
        extra = ("--at", AT) if name == "schedule" else ()
        code, document = machine.run(*order(name, video_id, *extra, project_id="dos"))
        assert (code, document["error"]["code"]) == (4, "VIDEO_NOT_FOUND"), name


def test_a_conflict_copy_on_another_account_counts_and_an_unreadable_one_refuses(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    copy = path(machine).with_name("otra (conflicted copy).json")
    other = stored(machine) | {"account_id": "otra", "publication_id": "pub_" + "0" * 26}
    copy.write_text(json.dumps(other))
    refused(machine, 5, "DUPLICATE_CONTENT", schedule(video_id))
    copy.write_text("{")
    refused(machine, 3, "MANIFEST_INVALID", schedule(video_id))


def test_unschedule_returns_to_draft_once_and_never_touches_what_was_sent(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    before = tree(machine.store)
    assert machine.ok(*order("unschedule", video_id))["data"]["changed"] is False
    assert tree(machine.store) == before
    machine.ok(*schedule(video_id))
    machine.ok("project", "pause", "uno")

    data = machine.ok(*order("unschedule", video_id))["data"]

    assert (data["changed"], data["status"]) == (True, "draft")
    publication = stored(machine)
    assert (publication["scheduled_at"], publication["experiment"]) == (None, None)
    event = machine.events()[-1]
    assert (event["type"], event["from"], event["to"]) == (
        "publication.unscheduled",
        "scheduled",
        "draft",
    )
    for status in ("publishing", "published", "measured"):
        put(machine, **SENT | {"status": status})
        refused(machine, 5, "ALREADY_PUBLISHED", order("unschedule", video_id))
    unknown = {
        "attempt_id": "a",
        "host_id": "mac",
        "started_at": AT,
        "remote_handle": None,
        "commit_started_at": AT,
        "outcome": "unknown",
        "error": None,
    }
    put(machine, status="scheduled", scheduled_at=AT, post_id=None, published_at=None,
        attempts=[unknown])  # fmt: skip
    refused(machine, 5, "ALREADY_PUBLISHED", order("unschedule", video_id))
    put(machine, status="failed", attempts=[])
    refused(machine, 5, "INVALID_TRANSITION", order("unschedule", video_id))
    refused(machine, 3, "INVALID_IDENTIFIER", order("unschedule", video_id, account="../x"))


def preflight(m: Machine, video_id: str, exit_code: int, code: str | None) -> dict[str, Any]:
    """Runs it and proves that nothing at all was written, in the store or around it."""
    before = tree(m.store.parent)
    result, document = m.run(*order("preflight", video_id))
    assert result == exit_code, document
    assert (document["error"] or {}).get("code") == code, document
    assert tree(m.store.parent) == before
    data: dict[str, Any] = document["data"]
    return data


def codes(data: dict[str, Any]) -> set[str]:
    return {i["code"] for i in data["impediments"]}


def test_preflight_of_what_may_go_out_writes_nothing(
    machine: Machine, files: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)

    data = preflight(machine, video_id, 0, None)

    assert (data["ready"], data["impediments"], data["violations"]) == (True, [], [])


def test_preflight_lists_every_impediment_and_every_broken_limit(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["three"], caption="#a " * 31)
    machine.ok("project", "pause", "uno")
    sending.account_file(machine, lambda a: a["publishing"].update(enabled=False))

    data = preflight(machine, video_id, 5, "INVALID_TRANSITION")

    assert codes(data) == {
        "project_paused",
        "account_disabled",
        "quality_not_passed",
        "not_scheduled",
    }
    assert [v["rule"] for v in data["violations"]] == ["hashtags", "duration", "aspect", "audio"]


def test_preflight_points_at_a_new_render_after_scheduling(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    approvals.render_file(machine, "v002.mp4", files["good"] + b"\0")
    approvals.register(video_id, "v002.mp4")
    assert videos.read(videos.manifest(machine))["status"] == "review"

    data = preflight(machine, video_id, 5, "INVALID_TRANSITION")

    assert {"not_approved", "publication_render_not_approved"} <= codes(data)


def test_preflight_refuses_an_authorization_revoked_only_in_the_history(
    machine: Machine, files: dict[str, bytes]
) -> None:
    videos.project(machine)
    video_id = videos.new_video(machine)
    approvals.render_file(machine, "v001.mp4", files["good"])
    render_id = approvals.register(video_id)["render"]["render_id"]
    videos.put(machine, "review")
    approvals.standing(machine)
    machine.ok(*approvals.approve(video_id, render_id, by="standing"))
    permissions.account(machine)
    machine.ok("project", "add-account", "uno", "insta")
    permissions.enable(machine)
    machine.ok(*draft(video_id))
    machine.ok(*schedule(video_id))
    project = (machine.folder() / "project.yaml").read_bytes()
    revoked = sending.line("authorization.revoked", "insta", sending.later(30))
    sending.record(machine, revoked)

    data = preflight(machine, video_id, 6, "AUTHORIZATION_REQUIRED")

    assert {"authorization_revoked", "approval_revoked"} <= codes(data)
    assert data["ready"] is False
    assert (machine.folder() / "project.yaml").read_bytes() == project
    refused(machine, 6, "AUTHORIZATION_REQUIRED", schedule(video_id))
    # Taking it back is always possible.
    machine.ok(*order("unschedule", video_id))


def test_preflight_refuses_what_it_cannot_read_or_find(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    path(machine).write_text("{")
    assert "publication_unreadable" in codes(preflight(machine, video_id, 3, "MANIFEST_INVALID"))
    path(machine).unlink()
    data = preflight(machine, video_id, 4, "PUBLICATION_NOT_FOUND")
    assert codes(data) == {"publication_not_found", "quality_not_passed"}
    machine.ok(*draft(video_id))
    (videos.manifest(machine).parent / "renders" / "v001.mp4").unlink()
    assert "publication_file" in codes(preflight(machine, video_id, 5, "INVALID_TRANSITION"))
    videos.manifest(machine).write_text("{")
    assert "video_unreadable" in codes(preflight(machine, video_id, 3, "MANIFEST_INVALID"))


def test_a_failed_one_is_scheduled_again_and_another_network_is_refused(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    put(machine, status="failed", scheduled_at=AT)
    assert machine.ok(*schedule(video_id))["data"]["publication"]["status"] == "scheduled"
    sending.account_file(machine, lambda a: a.update(platform="youtube"))

    refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))


def test_preflight_says_each_thing_wrong_with_the_publication(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    copy = path(machine).with_name("otra.json")
    other = stored(machine) | {"account_id": "otra", "publication_id": "pub_" + "0" * 26}
    copy.write_text(json.dumps(other))
    assert "source_required" in codes(preflight(machine, video_id, 5, "DUPLICATE_CONTENT"))
    copy.write_text(json.dumps(other | SENT | {"account_id": "insta"}))
    assert "duplicate_content" in codes(preflight(machine, video_id, 5, "DUPLICATE_CONTENT"))
    copy.write_text("{")
    assert "publication_unreadable" in codes(preflight(machine, video_id, 3, "MANIFEST_INVALID"))
    copy.unlink()
    put(machine, **SENT)
    assert "publication_sent" in codes(preflight(machine, video_id, 5, "ALREADY_PUBLISHED"))
    refused(machine, 5, "ALREADY_PUBLISHED", schedule(video_id))
    put(machine, status="scheduled", post_id=None, published_at=None, account_id="otra")
    assert "publication_mismatch" in codes(preflight(machine, video_id, 3, "MANIFEST_INVALID"))
    refused(machine, 3, "MANIFEST_INVALID", schedule(video_id))


@pytest.mark.parametrize(
    ("stored_size", "extra", "fits"),
    [
        ("1080x1920", ("-display_rotation", "90"), False),
        ("1080x1920", ("-aspect", "16:9"), False),
        ("1920x1080", ("-display_rotation", "90"), True),
        ("1920x1080", ("-aspect", "9:16"), True),
        ("1080x1920", ("-display_rotation", "180"), True),
    ],
    ids=["turned", "wide pixels", "turned upright", "tall pixels", "upside down"],
)
def test_the_shape_is_the_one_shown_with_rotation_and_pixel_shape(
    machine: Machine, tmp_path: Path, stored_size: str, extra: tuple[str, str], fits: bool
) -> None:
    good = str(make(tmp_path / "good.mp4", frames=20, fps=5, size=stored_size))
    out = tmp_path / "out.mp4"
    before = extra if extra[0] == "-display_rotation" else ()
    after = () if before else extra
    ffmpeg(*before, "-i", good, "-c", "copy", *after, str(out))
    video_id = ready(machine, out.read_bytes())

    if fits:
        machine.ok(*schedule(video_id))
        return
    document = refused(machine, 3, "PUBLICATION_INVALID", schedule(video_id))
    assert [v["rule"] for v in document["error"]["details"]["violations"]] == ["aspect"]


@pytest.mark.parametrize("where", ["project", "video"])
def test_another_publication_with_the_same_id_is_an_impediment(
    machine: Machine, files: dict[str, bytes], where: str
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    project_id = "dos" if where == "project" else "uno"
    other = approved(machine, files["good"] + b"\0", "otro", project_id)
    if where == "project":
        machine.ok("project", "add-account", "dos", "insta")
    machine.ok(*draft(other, project_id=project_id))
    twin = stored(machine)["publication_id"]
    content = json.loads(path_in(machine, project_id, "otro").read_text())
    path_in(machine, project_id, "otro").write_text(json.dumps(content | {"publication_id": twin}))

    document = refused(machine, 3, "MANIFEST_INVALID", schedule(other, project_id=project_id))
    assert document["error"]["details"]["publication_id"] == twin
    assert "duplicate_identity" in codes(preflight(machine, video_id, 3, "MANIFEST_INVALID"))


@pytest.mark.parametrize("manifest", [None, "{"], ids=["missing", "unreadable"])
def test_publications_of_a_video_without_manifest_still_count_and_refuse(
    machine: Machine, files: dict[str, bytes], manifest: str | None
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    copy = approved(machine, files["good"], "copia", "dos")
    machine.ok("project", "add-account", "dos", "insta")
    machine.ok(*draft(copy, project_id="dos"))
    put(machine, **SENT)
    if manifest is None:
        videos.manifest(machine).unlink()
    else:
        videos.manifest(machine).write_text(manifest)

    # What went out from that folder is still found.
    refused(machine, 5, "DUPLICATE_CONTENT", schedule(copy, project_id="dos"))
    refused(machine, 5, "DUPLICATE_CONTENT", draft(copy, project_id="dos"))
    code, document = machine.run(*order("preflight", copy, project_id="dos"))
    assert code != 0
    assert {"duplicate_content", "video_manifest_missing"} <= codes(document["data"])
    # And even one that is of another file makes the answer unsure.
    put(machine, sha256="0" * 64)
    refused(machine, 3, "MANIFEST_INVALID", schedule(copy, project_id="dos"))
    refused(machine, 3, "MANIFEST_INVALID", draft(copy, "--caption", "Otro", project_id="dos"))


@pytest.mark.parametrize(
    "changes",
    [{}, {"status": "failed", "scheduled_at": AT}, SENT],
    ids=["draft", "failed", "published"],
)
def test_preflight_is_only_ready_for_what_is_scheduled(
    machine: Machine,
    files: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, Any],
) -> None:
    video_id = ready(machine, files["good"])
    put(machine, **changes)
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)

    code = "ALREADY_PUBLISHED" if changes == SENT else "INVALID_TRANSITION"
    data = preflight(machine, video_id, 5, code)

    assert "not_scheduled" in codes(data)


@pytest.mark.parametrize(
    ("limit", "late_h", "expired"),
    [(None, 19, False), (None, 21, True), (2, 1, False), (2, 3, True)],
)
def test_preflight_refuses_a_time_older_than_the_account_allows(
    machine: Machine,
    files: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    limit: int | None,
    late_h: int,
    expired: bool,
) -> None:
    video_id = ready(machine, files["good"])
    machine.ok(*schedule(video_id))
    sending.account_file(machine, lambda a: a["publishing"].update(stale_after_h=limit))
    put(machine, scheduled_at=when(hours=-late_h))
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)

    data = preflight(
        machine, video_id, 5 if expired else 0, "INVALID_TRANSITION" if expired else None
    )

    assert codes(data) == ({"schedule_expired"} if expired else set())


def test_the_instant_of_a_time_with_another_offset_is_the_one_stored(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    zone = timezone(timedelta(hours=5, minutes=30))
    at = (datetime.now(zone) + timedelta(days=2)).replace(microsecond=0)

    machine.ok(*schedule(video_id, at=at.isoformat()))

    found = datetime.fromisoformat(stored(machine)["scheduled_at"])
    assert found.astimezone(UTC) == at.astimezone(UTC)


def test_an_old_draft_is_refused_after_a_new_render_is_approved(
    machine: Machine, files: dict[str, bytes]
) -> None:
    video_id = ready(machine, files["good"])
    approvals.render_file(machine, "v002.mp4", files["good"] + b"\0")
    render_id = approvals.register(video_id, "v002.mp4")["render"]["render_id"]
    machine.ok(*approvals.approve(video_id, render_id))

    refused(machine, 5, "RENDER_CHANGED", schedule(video_id))


def test_an_archived_project_schedules_nothing(machine: Machine, files: dict[str, bytes]) -> None:
    video_id = ready(machine, files["good"])
    machine.ok("project", "archive", "uno")

    refused(machine, 5, "INVALID_TRANSITION", schedule(video_id))
    # Without writing, the guard of the store does not come first: the rule itself answers.
    document = refused(machine, 5, "INVALID_TRANSITION", schedule(video_id, "--dry-run"))
    assert "project_archived" in document["error"]["details"]["impediments"]


def test_a_revocation_that_arrives_while_the_file_is_measured_is_obeyed(
    machine: Machine, files: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id = ready(machine, files["good"])
    probe = FileTools.probe

    def revoked_meanwhile(self: FileTools, file: str) -> Probe:
        found = probe(self, file)
        line = sending.line("authorization.revoked", "insta", sending.later(30))
        sending.record(machine, line)
        return found

    monkeypatch.setattr(FileTools, "probe", revoked_meanwhile)

    code, document = machine.run(*schedule(video_id))

    assert (code, document["error"]["code"]) == (6, "AUTHORIZATION_REQUIRED")
    assert stored(machine)["status"] == "draft"
