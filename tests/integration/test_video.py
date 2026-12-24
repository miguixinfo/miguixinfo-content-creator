"""E02-REQ-05, 06, 08, INV-9 and INV-13: the videos of a project and their states.

The expected table is written here on purpose, not imported from the code under test.
"""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.shared.api import CommandError
from mcc.workspace import wiring
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.adapters.outbound.manifests import FileManifests, ManifestFolder
from tests.integration import test_project_state as state
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree

STATES = ("idea", "script", "production", "render", "review", "approved", "rejected", "archived")
# (from, to) -> what has to be proven; None for a free step.
STEPS: dict[tuple[str, str], str | None] = {
    ("idea", "script"): "hypothesis",
    ("idea", "production"): None,  # footage only
    ("script", "production"): "valid_script",
    ("production", "render"): "reviewed_frames",
    ("render", "review"): "quality_passed",
    ("render", "production"): "quality_failed",
    ("review", "approved"): None,  # only through `approve`
    ("review", "rejected"): None,  # only through `reject`
    ("review", "production"): None,
    ("rejected", "production"): None,
    ("rejected", "archived"): None,
    ("approved", "review"): "new_final_render",
    ("approved", "archived"): None,
}
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4
APPROVAL = {
    "render_id": "rnd_1",
    "sha256": "0" * 64,
    "approved_by": "owner",
    "approved_at": "2026-01-01T10:00:00+00:00",
    "source": "msg-1",
}


def steps_of(kind: str) -> dict[tuple[str, str], str | None]:
    steps = dict(STEPS)
    if kind != "footage":
        del steps[("idea", "production")]
    else:
        steps[("production", "render")] = "valid_edl"
    return steps


class _Proven:
    """Every condition holds, as the epics that own them will one day say."""

    def proven(self, evidence: str, video: object, sheet: object) -> bool:
        return True


@pytest.fixture
def proven(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wiring, "_evidence", lambda valid_script, reviewed_frames: _Proven())


def project(m: Machine, project_id: str = "uno", kind: str = "generated") -> Path:
    m.ok("project", "create", project_id, "--kind", kind)
    return m.folder(project_id)


def new_video(m: Machine, slug: str = "mi-video", project_id: str = "uno", *extra: str) -> str:
    args = ["video", "create", slug, "--project", project_id, "--date", "20261224"]
    video_id: str = m.ok(*args, *extra)["data"]["video"]["id"]
    return video_id


def manifest(m: Machine, slug: str = "mi-video", project_id: str = "uno") -> Path:
    return m.folder(project_id) / "videos" / f"20261224-{slug}" / "video.json"


def read(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def edit(path: Path, **changes: object) -> None:
    path.write_text(json.dumps(read(path) | changes), encoding="utf-8")


def put(m: Machine, status: str, slug: str = "mi-video", project_id: str = "uno") -> None:
    """Sets a state by hand, as if the orders that lead there had run."""
    approval = APPROVAL if status == "approved" else None
    edit(manifest(m, slug, project_id), status=status, approval=approval)


def move(video_id: str, to: str, project_id: str = "uno") -> tuple[str, ...]:
    return ("video", "transition", video_id, to, "--project", project_id)


def refused(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    """An order that fails and leaves the whole store as it was, folders included."""
    before = tree(m.store)
    result, document = m.run(*args)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    assert tree(m.store) == before
    return document


# Create and show.


def test_a_new_video_has_its_folder_and_a_valid_manifest(machine: Machine) -> None:
    project(machine)

    data = machine.ok(
        "video", "create", "mi-video", "--project", "uno", "--date", "20261224", "--title", "Uno"
    )["data"]

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert data["changed"] is True and data["video"] == content
    assert content["id"].startswith("vid_") and len(content["id"]) == 30
    assert content | {"id": None} == {
        "schema_version": 1,
        "id": None,
        "revision": 1,
        "project_id": "uno",
        "slug": "mi-video",
        "title": "Uno",
        "kind": "generated",
        "status": "idea",
        "length_class": "short",
        "aspect": "9:16",
        "rationale": [],
        "experiment": None,
        "facts": [],
        "renders": [],
        "approval": None,
        "reserve": False,
        "ai_generated": True,
    }
    assert machine.events() == []


def test_footage_and_long_videos_get_their_own_defaults(machine: Machine) -> None:
    project(machine, kind="footage")

    new_video(machine, "mi-video", "uno", "--length-class", "largo")

    content = read(manifest(machine))
    assert (content["kind"], content["aspect"], content["ai_generated"], content["title"]) == (
        "footage",
        "16:9",
        False,
        "mi-video",
    )


def test_show_answers_the_video_asked_for_and_no_other(machine: Machine) -> None:
    project(machine)
    first = new_video(machine, "uno-a")
    second = new_video(machine, "uno-b")

    for video_id, slug in ((first, "uno-a"), (second, "uno-b")):
        data = machine.ok("video", "show", video_id, "--project", "uno")["data"]
        assert data["video"]["id"] == video_id
        assert data["video"]["slug"] == slug
        assert Path(data["path"]) == manifest(machine, slug).parent


def test_without_a_date_the_folder_takes_the_day_in_madrid(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)

    class _Late(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "_Late":
            return cls(2026, 3, 1, 23, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(wiring, "datetime", _Late)

    machine.ok("video", "create", "tarde", "--project", "uno")

    assert (machine.folder() / "videos" / "20260302-tarde" / "video.json").is_file()


def test_the_same_date_and_slug_are_the_same_video(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    before = tree(machine.store)

    again = machine.ok("video", "create", "mi-video", "--project", "uno", "--date", "20261224")

    assert again["data"]["changed"] is False
    assert again["data"]["video"]["id"] == video_id
    assert tree(machine.store) == before
    refusal = refused(
        machine,
        5,
        "ALREADY_EXISTS",
        *("video", "create", "mi-video", "--project", "uno", "--date", "20261224"),
        *("--title", "Otro"),
    )
    assert refusal["error"]["details"]["fields"] == ["title"]


def test_creating_never_overwrites_what_another_machine_wrote(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    real = ManifestFolder.load

    def not_yet(folder: ManifestFolder, name: str) -> Any:
        if name != "video.json":
            return real(folder, name)
        monkeypatch.setattr(ManifestFolder, "load", real)
        target = Path(folder.path(name))
        target.parent.mkdir(parents=True)
        target.write_text('{"other": true}')
        return None

    monkeypatch.setattr(ManifestFolder, "load", not_yet)

    result, document = machine.run(
        "video", "create", "mi-video", "--project", "uno", "--date", "20261224"
    )

    assert (result, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert manifest(machine).read_text() == '{"other": true}'


@pytest.mark.parametrize(
    ("kind", "extra", "field"),
    [
        ("generated", ("--kind", "footage"), "kind"),
        ("footage", ("--kind", "generated"), "kind"),
        ("mixed", (), "kind"),
        ("generated", ("--title", "  "), "title"),
        ("generated", ("--date", "20261301"), "date"),
        ("generated", ("--date", "2026-12-24"), "date"),
        ("generated", ("--learning-id", "a-b"), "variable"),
        ("generated", ("--variable", "hook"), "learning_id"),
        ("generated", ("--learning-id", SECRET.upper(), "--variable", "hook"), "learning_id"),
    ],
)
def test_a_video_that_makes_no_sense_is_refused(
    machine: Machine, kind: str, extra: tuple[str, ...], field: str
) -> None:
    project(machine, kind=kind)

    document = refused(
        machine, 3, "MANIFEST_INVALID", "video", "create", "x", "--project", "uno", *extra
    )

    assert document["error"]["details"]["field"] == field
    assert SECRET.upper() not in json.dumps(document)


@pytest.mark.parametrize("kind", ["generated", "footage"])
def test_a_mixed_project_takes_both_kinds(machine: Machine, kind: str) -> None:
    project(machine, kind="mixed")

    new_video(machine, "mi-video", "uno", "--kind", kind)

    assert read(manifest(machine))["kind"] == kind


@pytest.mark.parametrize("slug", ["../x", "Mayus", "a_b", "a/b", "", "x" * 65, SECRET.upper()])
def test_a_slug_is_kebab_case_and_is_never_repeated(machine: Machine, slug: str) -> None:
    project(machine)

    document = refused(
        machine, 3, "INVALID_IDENTIFIER", "video", "create", slug, "--project", "uno"
    )

    if slug:
        assert slug not in json.dumps(document)


@pytest.mark.parametrize(
    "video_id",
    ["../x", "20261224-mi-video", "vid_123", SECRET, "vid_" + "0" * 25 + "a"],
)
def test_a_video_identifier_is_canonical_and_is_never_repeated(
    machine: Machine, video_id: str
) -> None:
    project(machine)
    new_video(machine)

    for order in (("show", video_id), ("transition", video_id, "script"), ("archive", video_id)):
        document = refused(machine, 3, "INVALID_IDENTIFIER", "video", *order, "--project", "uno")
        assert video_id not in json.dumps(document)


def test_usage_errors_do_not_repeat_what_was_typed(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)

    for args in (
        move(video_id, SECRET),
        ("video", "show", video_id),
        ("video", "create", "x", "--project", "uno", "--kind", SECRET),
    ):
        document = refused(machine, 2, "USAGE_ERROR", *args)
        assert SECRET not in json.dumps(document)


@pytest.mark.parametrize(
    "args",
    [
        ("create", "x"),
        ("show", "vid_" + "0" * 26),
        ("transition", "vid_" + "0" * 26, "script"),
        ("archive", "vid_" + "0" * 26),
    ],
)
def test_an_unknown_project_is_not_found(machine: Machine, args: tuple[str, ...]) -> None:
    project(machine)

    refused(machine, 4, "PROJECT_NOT_FOUND", "video", *args, "--project", "nadie")


def test_a_dry_run_writes_nothing_not_even_folders(machine: Machine) -> None:
    project(machine)
    before = tree(machine.store)

    data = machine.ok(
        "video", "create", "x", "--project", "uno", "--date", "20261224", "--dry-run"
    )["data"]

    assert data["changed"] is False
    assert data["plan"] == {"creates": ["projects/uno/videos/20261224-x/video.json"]}
    assert tree(machine.store) == before
    video_id = new_video(machine, "mi-video", "uno", "--learning-id", "a", "--variable", "hook")
    before = tree(machine.store)
    for args in (
        move(video_id, "script"),
        (
            *("video", "add-fact", video_id, "--project", "uno", "--claim", "c"),
            *("--url", "https://e.org/a", "--date", "2026-01-01T00:00:00Z"),
        ),
    ):
        assert machine.ok(*args, "--dry-run")["data"]["changed"] is False
    assert machine.ok(*move(video_id, "script"), "--dry-run")["data"]["plan"] == {
        "from": "idea",
        "to": "script",
    }
    assert tree(machine.store) == before


# The table of states.


@pytest.mark.parametrize("kind", ["generated", "footage"])
def test_only_the_steps_of_the_table_pass(machine: Machine, proven: None, kind: str) -> None:
    project(machine, kind=kind)
    video_id = new_video(machine)
    original = manifest(machine).read_bytes()
    steps = steps_of(kind)

    for current in STATES:
        allowed = [to for to in STATES if (current, to) in steps]
        for target in STATES:
            manifest(machine).write_bytes(original)
            put(machine, current)
            before = tree(machine.store)
            events = len(machine.events())
            exit_code, document = machine.run(*move(video_id, target))
            pair = (current, target)
            if current == target:
                assert (exit_code, document["data"]["changed"]) == (0, False), pair
                assert tree(machine.store) == before
            elif pair in steps and target not in ("approved", "rejected"):
                assert (exit_code, document["data"]["changed"]) == (0, True), pair
                after = read(manifest(machine))
                assert (after["status"], after["revision"]) == (target, 2), pair
                assert len(machine.events()) == events + 1
            else:
                assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION"), pair
                details = document["error"]["details"]
                assert details["from"] == current and details["to"] == target
                assert sorted(details["allowed"]) == sorted(allowed), pair
                assert all(to in document["error"]["message"] for to in allowed)
                assert tree(machine.store) == before


@pytest.mark.parametrize("kind", ["generated", "footage"])
def test_a_step_that_needs_proof_is_refused_while_nothing_can_give_it(
    machine: Machine, kind: str
) -> None:
    project(machine, kind=kind)
    video_id = new_video(machine)
    original = manifest(machine).read_bytes()

    for (current, target), evidence in steps_of(kind).items():
        if evidence is None:
            continue
        manifest(machine).write_bytes(original)
        put(machine, current)
        document = refused(machine, 3, "EVIDENCE_MISSING", *move(video_id, target))
        assert document["error"]["details"]["evidence"] == evidence
        assert document["error"]["details"]["to"] == target
        assert document["error"]["message"].startswith("Falta")


def test_footage_goes_to_production_without_a_script(machine: Machine) -> None:
    project(machine, kind="footage")
    video_id = new_video(machine)

    machine.ok(*move(video_id, "production"))

    assert read(manifest(machine))["status"] == "production"


def test_generated_video_does_not_skip_the_script(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 5, "INVALID_TRANSITION", *move(video_id, "production"))

    assert document["error"]["details"]["allowed"] == ["script"]


def test_a_recorded_hypothesis_lets_the_idea_become_a_script(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine, "mi-video", "uno", "--learning-id", "a", "--variable", "hook")

    machine.ok(*move(video_id, "script"))

    content = read(manifest(machine))
    assert content["status"] == "script"
    # A hypothesis proves nothing else.
    refused(machine, 3, "EVIDENCE_MISSING", *move(video_id, "production"))
    assert content["experiment"] == {
        "learning_id": "a",
        "variable": "hook",
        "format": None,
        "hook": None,
    }


@pytest.mark.parametrize(
    ("target", "order"), [("approved", "mcc video approve"), ("rejected", "mcc video reject")]
)
def test_approving_and_rejecting_have_their_own_orders(
    machine: Machine, proven: None, target: str, order: str
) -> None:
    project(machine)
    video_id = new_video(machine)
    put(machine, "review")

    document = refused(machine, 5, "INVALID_TRANSITION", *move(video_id, target))

    assert order in document["error"]["message"] + document["error"]["hint"]


def test_idea_to_approved_lists_where_it_may_go(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 5, "INVALID_TRANSITION", *move(video_id, "approved"))

    assert document["error"]["details"]["allowed"] == ["script"]


def test_archive_follows_the_same_table(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    refused(machine, 5, "INVALID_TRANSITION", "video", "archive", video_id, "--project", "uno")
    put(machine, "rejected")

    data = machine.ok("video", "archive", video_id, "--project", "uno", "--actor", "owner")["data"]
    again = machine.ok("video", "archive", video_id, "--project", "uno")["data"]

    assert (data["changed"], data["video"]["status"], again["changed"]) == (True, "archived", False)
    assert [(e["type"], e["from"], e["actor"]) for e in machine.events()] == [
        ("video.archived", "rejected", "owner")
    ]


# History.


def test_three_steps_leave_three_events(machine: Machine, proven: None) -> None:
    project(machine)
    video_id = new_video(machine)
    other = new_video(machine, "otro")

    answers = [
        machine.ok(*move(video_id, "script")),
        machine.ok(*move(video_id, "production"), "--actor", "owner"),
        machine.ok(*move(video_id, "render"), "--actor", "schedule"),
    ]

    events = machine.events()
    assert [(e["from"], e["to"], e["actor"], e["type"]) for e in events] == [
        ("idea", "script", "agent", "video.scripted"),
        ("script", "production", "owner", "video.production_started"),
        ("production", "render", "schedule", "video.render_started"),
    ]
    assert [e["request_id"] for e in events] == [a["meta"]["request_id"] for a in answers]
    for event in events:
        jsonschema.validate(event, load("event.schema.json"))
        assert event["subject_id"] == video_id != other
        assert datetime.fromisoformat(event["at"]).utcoffset() is not None
    assert read(manifest(machine))["revision"] == 4
    assert read(manifest(machine, "otro"))["revision"] == 1


def test_a_lost_event_warns_and_keeps_the_change(machine: Machine) -> None:
    project(machine, kind="footage")
    video_id = new_video(machine)
    (machine.folder() / "events").write_text("")

    document = machine.ok(*move(video_id, "production"))

    assert [w["code"] for w in document["warnings"]] == ["EVENT_NOT_RECORDED"]
    assert read(manifest(machine))["status"] == "production"


def test_a_change_keeps_the_fields_it_does_not_know(machine: Machine) -> None:
    project(machine, kind="footage")
    video_id = new_video(machine)
    edit(manifest(machine), legacy={"old": "1"}, extra="kept")

    machine.ok(*move(video_id, "production"))

    content = read(manifest(machine))
    assert (content["legacy"], content["extra"]) == ({"old": "1"}, "kept")


# Conflicts (E02-REQ-08).


def test_two_writes_from_the_same_revision_one_enters(machine: Machine) -> None:
    project(machine, kind="footage")
    new_video(machine)
    folder = FileManifests(str(machine.store)).video("uno", "20261224-mi-video")
    snapshot = folder.load("video.json")
    assert snapshot is not None
    first = snapshot.document | {"title": "a", "revision": 2}

    folder.replace("video.json", first, snapshot.fingerprint)
    with pytest.raises(CommandError) as error:
        folder.replace("video.json", first | {"title": "b"}, snapshot.fingerprint)

    assert error.value.code == "REVISION_CONFLICT"
    assert read(manifest(machine))["title"] == "a"


@pytest.mark.parametrize("order", ["transition", "add-fact"])
def test_a_manifest_changed_since_it_was_read_is_a_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, order: str
) -> None:
    project(machine, kind="footage")
    video_id = new_video(machine)
    real = ManifestFolder.replace

    def raced(folder: ManifestFolder, name: str, document: Any, fingerprint: str) -> Any:
        edit(manifest(machine), title="from elsewhere", revision=2)
        return real(folder, name, document, fingerprint)

    monkeypatch.setattr(ManifestFolder, "replace", raced)
    args = move(video_id, "production")
    if order == "add-fact":
        args = (
            *("video", "add-fact", video_id, "--project", "uno", "--claim", "c"),
            *("--url", "https://e.org/a", "--date", "2026-01-01T00:00:00Z"),
        )

    result, document = machine.run(*args)

    assert (result, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    content = read(manifest(machine))
    assert (content["title"], content["status"], content["facts"]) == ("from elsewhere", "idea", [])
    assert machine.events() == []


# Facts (INV-9).


def fact(video_id: str, *extra: str, claim: str = "El mar es azul") -> tuple[str, ...]:
    return ("video", "add-fact", video_id, "--project", "uno", "--claim", claim, *extra)


SOURCED = ("--url", "https://example.org/a?v=1", "--date", "2026-01-01T10:00:00+01:00")


def test_a_fact_keeps_its_sources_and_dates(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    second = ("--url", "http://example.org/b", "--date", "2026-02-01T00:00:00Z")

    first = machine.ok(*fact(video_id, *SOURCED, *second, "--checked-by", "fact-checker"))
    machine.ok(*fact(video_id, *SOURCED, claim="Otro"))
    repeated = machine.ok(*fact(video_id, *SOURCED, claim="Otro"))

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert first["data"]["changed"] is True and repeated["data"]["changed"] is False
    assert content["revision"] == 3
    assert content["facts"] == [
        {
            "claim": "El mar es azul",
            "sources": [
                {"url": "https://example.org/a?v=1", "date": "2026-01-01T10:00:00+01:00"},
                {"url": "http://example.org/b", "date": "2026-02-01T00:00:00Z"},
            ],
            "checked_by": "fact-checker",
        },
        {
            "claim": "Otro",
            "sources": [{"url": "https://example.org/a?v=1", "date": "2026-01-01T10:00:00+01:00"}],
            "checked_by": None,
        },
    ]
    events = machine.events()
    assert [(e["type"], e["from"], e["to"], e["source"]) for e in events] == [
        ("video.fact_added", "idea", "idea", "https://example.org/a?v=1")
    ] * 2


FUTURE = (datetime.now(UTC) + timedelta(days=2)).isoformat(timespec="seconds")
GOOD_URL = "https://example.org/a"
GOOD_DATE = "2026-01-01T00:00:00Z"


@pytest.mark.parametrize(
    ("args", "field"),
    [
        (("--date", GOOD_DATE), "sources.url"),
        (("--url", GOOD_URL), "sources.date"),
        ((), "sources.url"),
        (("--url", GOOD_URL, "--date", GOOD_DATE, "--url", GOOD_URL), "sources.date"),
        (("--url", GOOD_URL, "--date", GOOD_DATE, "--date", GOOD_DATE), "sources.url"),
        (("--url", " ", "--date", GOOD_DATE), "sources.url"),
        (("--url", "example.org/a", "--date", GOOD_DATE), "sources.url"),
        (("--url", "ftp://example.org/a", "--date", GOOD_DATE), "sources.url"),
        (("--url", "https:///a", "--date", GOOD_DATE), "sources.url"),
        (("--url", "https://[x", "--date", GOOD_DATE), "sources.url"),
        (("--url", "https://a b.org", "--date", GOOD_DATE), "sources.url"),
        (("--url", f"https://u:{SECRET}@e.org", "--date", GOOD_DATE), "sources.url"),
        (("--url", f"https://e.org/?access_token={SECRET}", "--date", GOOD_DATE), "sources.url"),
        (("--url", GOOD_URL, "--date", ""), "sources.date"),
        (("--url", GOOD_URL, "--date", "2026-01-01"), "sources.date"),
        (("--url", GOOD_URL, "--date", "2026-02-30T00:00:00Z"), "sources.date"),
        (("--url", GOOD_URL, "--date", FUTURE), "sources.date"),
        (("--url", GOOD_URL, "--date", GOOD_DATE, "--checked-by", SECRET.upper()), "checked_by"),
    ],
)
def test_a_fact_without_source_and_date_is_refused(
    machine: Machine, args: tuple[str, ...], field: str
) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 3, "INVALID_FACT", *fact(video_id, *args))

    assert document["error"]["details"]["field"] == field
    assert SECRET not in json.dumps(document)


@pytest.mark.parametrize("claim", ["", "   "])
def test_a_fact_says_something(machine: Machine, claim: str) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 3, "INVALID_FACT", *fact(video_id, *SOURCED, claim=claim))

    assert document["error"]["details"]["field"] == "claim"


# Hand edits.


_FACT = {"claim": "c", "sources": [{"url": GOOD_URL, "date": GOOD_DATE}], "checked_by": None}


def _source(**changes: str) -> list[dict[str, Any]]:
    return [_FACT | {"sources": [{"url": GOOD_URL, "date": GOOD_DATE} | changes]}]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"status": "published"}, "status"),
        ({"status": "approved"}, "approval"),
        ({"kind": "mixed"}, "kind"),
        ({"revision": 0}, "revision"),
        ({"revision": "1"}, "revision"),
        ({"ai_generated": False}, "ai_generated"),
        ({"title": "  "}, "title"),
        ({"id": "vid_x"}, "id"),
        ({"project_id": "otro"}, "project_id"),
        ({"slug": "otro"}, "slug"),
        ({"facts": [_FACT | {"sources": []}]}, "facts.0.sources"),
        ({"facts": _source(url=" ")}, "facts.0.sources.0.url"),
        ({"facts": _source(date="2026-13-01T00:00:00Z")}, "facts.0.sources.0.date"),
        ({"facts": _source(date=FUTURE)}, "facts.0.sources.0.date"),
        ({"facts": [_FACT | {"claim": " "}]}, "facts.0.claim"),
        (
            {"status": "approved", "approval": APPROVAL | {"source": " "}},
            "approval.source",
        ),
    ],
)
def test_a_manifest_edited_into_nonsense_is_not_used(
    machine: Machine, changes: dict[str, object], field: str
) -> None:
    project(machine)
    video_id = new_video(machine)
    edit(manifest(machine), **changes)

    for args in (("video", "show", video_id, "--project", "uno"), move(video_id, "script")):
        document = refused(machine, 3, "MANIFEST_INVALID", *args)
        assert document["error"]["details"]["field"] == field


def test_a_repeated_key_fails_closed(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    text = manifest(machine).read_text()
    manifest(machine).write_text(text.replace("{", '{"status": "review",', 1))

    refused(machine, 3, "MANIFEST_INVALID", *move(video_id, "production"))


def test_an_unreadable_video_is_never_reported_as_missing(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    new_video(machine, "otro")
    manifest(machine, "otro").write_text("{")

    refused(machine, 3, "MANIFEST_INVALID", "video", "show", video_id, "--project", "uno")


def test_a_videos_folder_that_cannot_be_looked_into_fails_closed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine)
    video_id = new_video(machine)
    real = Path.lstat

    def denied(path: Path) -> Any:
        if path.name == "video.json":
            raise PermissionError(path)
        return real(path)

    monkeypatch.setattr(Path, "lstat", denied)

    refused(machine, 3, "MANIFEST_INVALID", "video", "show", video_id, "--project", "uno")


def test_a_copied_folder_does_not_pass_as_the_video(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    copy = machine.folder() / "videos" / "20261225-mi-video"
    copy.mkdir()
    (copy / "video.json").write_bytes(manifest(machine).read_bytes())

    refused(machine, 3, "MANIFEST_INVALID", *move(video_id, "script"))


@pytest.mark.parametrize("folder", ["sin-fecha", "20261399-mi-video", "20261224-mi-video (1)"])
def test_a_folder_that_does_not_follow_the_convention_is_not_used(
    machine: Machine, folder: str
) -> None:
    project(machine)
    video_id = new_video(machine)
    manifest(machine).parent.rename(machine.folder() / "videos" / folder)

    refused(machine, 3, "MANIFEST_INVALID", "video", "show", video_id, "--project", "uno")


@pytest.mark.parametrize("level", ["videos", "video", "manifest"])
def test_a_link_never_leads_out_of_the_project(
    machine: Machine, tmp_path: Path, level: str
) -> None:
    project(machine)
    video_id = new_video(machine)
    path = {
        "videos": manifest(machine).parent.parent,
        "video": manifest(machine).parent,
        "manifest": manifest(machine),
    }[level]
    outside = tmp_path / "outside"
    path.rename(outside)
    path.symlink_to(outside)

    refused(machine, 3, "PATH_OUTSIDE_PROJECT", "video", "show", video_id, "--project", "uno")


def test_a_linked_video_folder_takes_no_new_video(machine: Machine, tmp_path: Path) -> None:
    project(machine)
    outside = tmp_path / "outside"
    outside.mkdir()
    (machine.folder() / "videos").symlink_to(outside)

    refused(machine, 3, "PATH_OUTSIDE_PROJECT", "video", "create", "x", "--project", "uno")

    assert list(outside.iterdir()) == []


# Isolation and state of the project.


def test_a_video_of_one_project_is_not_found_in_another(machine: Machine) -> None:
    project(machine, "uno", "footage")
    project(machine, "dos", "footage")
    video_id = new_video(machine)
    other = new_video(machine, "mi-video", "dos")
    assert other != video_id

    for args in (
        ("video", "show", video_id),
        ("video", "transition", video_id, "production"),
        ("video", "archive", video_id),
        ("video", "add-fact", video_id, "--claim", "c", *SOURCED),
    ):
        refused(machine, 4, "VIDEO_NOT_FOUND", *args, "--project", "dos")


@pytest.mark.parametrize(("status", "works"), [("paused", True), ("archived", False)])
def test_an_archived_project_takes_no_changes(machine: Machine, status: str, works: bool) -> None:
    folder = project(machine, kind="footage")
    video_id = new_video(machine)
    path = folder / "project.yaml"
    path.write_text(yaml.safe_dump(yaml.safe_load(path.read_text()) | {"status": status}))

    orders = (
        move(video_id, "production"),
        fact(video_id, *SOURCED),
        ("video", "create", "x", "--project", "uno"),
    )
    for args in orders:
        if works:
            machine.ok(*args)
        else:
            refused(machine, 5, "INVALID_TRANSITION", *args)
    machine.ok("video", "show", video_id, "--project", "uno")


def test_an_archived_video_takes_no_facts(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    put(machine, "archived")

    refused(machine, 5, "INVALID_TRANSITION", *fact(video_id, *SOURCED))


@pytest.mark.parametrize("break_it", [lambda p: p.write_text("status: ["), Path.unlink])
def test_an_unreadable_project_takes_no_changes(
    machine: Machine, break_it: Callable[[Path], object]
) -> None:
    folder = project(machine, kind="footage")
    video_id = new_video(machine)
    break_it(folder / "project.yaml")
    before = tree(machine.store)

    result, _ = machine.run(*move(video_id, "production"))

    assert result in (3, 4)
    assert tree(machine.store) == before


def test_the_human_text_says_what_happened(
    machine: Machine, capsys: pytest.CaptureFixture[str]
) -> None:
    from mcc.cli.api import create_app, execute

    project(machine, kind="footage")
    video_id = new_video(machine)
    capsys.readouterr()

    for args in (
        move(video_id, "production"),
        ("video", "show", video_id, "--project", "uno"),
    ):
        assert execute(create_app(), ["--human", *args]) == 0

    out = capsys.readouterr().out
    assert "pasa de idea a production" in out
    assert "status: production" in out


# A hypothesis for an idea that was created without one.


def hypothesis(video_id: str, learning: str = "a", variable: str = "hook") -> tuple[str, ...]:
    return (
        *("video", "set-hypothesis", video_id, "--project", "uno"),
        *("--learning-id", learning, "--variable", variable),
    )


def test_the_refusal_names_the_order_that_adds_the_hypothesis(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 3, "EVIDENCE_MISSING", *move(video_id, "script"))

    order = f"mcc video set-hypothesis {video_id} --project uno --learning-id"
    assert order in document["error"]["hint"]


def test_an_idea_gets_its_hypothesis_and_becomes_a_script(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)

    data = machine.ok(*hypothesis(video_id), "--actor", "owner")["data"]
    again = machine.ok(*hypothesis(video_id))["data"]

    content = read(manifest(machine))
    jsonschema.validate(content, load("video.schema.json"))
    assert (data["changed"], again["changed"]) == (True, False)
    assert content["revision"] == 2
    assert content["experiment"] == {
        "learning_id": "a",
        "variable": "hook",
        "format": None,
        "hook": None,
    }
    assert [(e["type"], e["from"], e["to"], e["actor"]) for e in machine.events()] == [
        ("video.hypothesis_set", "idea", "idea", "owner")
    ]
    machine.ok(*move(video_id, "script"))


def test_a_new_hypothesis_keeps_what_else_the_experiment_says(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    old = {"learning_id": "x", "variable": "y", "format": "f", "hook": "h"}
    edit(manifest(machine), experiment=old)

    machine.ok(*hypothesis(video_id))

    assert read(manifest(machine))["experiment"] == old | {"learning_id": "a", "variable": "hook"}


def test_a_dry_run_of_a_hypothesis_writes_nothing(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    before = tree(machine.store)

    data = machine.ok(*hypothesis(video_id), "--dry-run")["data"]

    assert data["changed"] is False
    assert data["plan"] == {"experiment": {"learning_id": "a", "variable": "hook"}}
    assert tree(machine.store) == before


@pytest.mark.parametrize("status", STATES[1:])
def test_a_hypothesis_is_only_set_while_the_video_is_an_idea(machine: Machine, status: str) -> None:
    project(machine)
    video_id = new_video(machine)
    put(machine, status)

    document = refused(machine, 5, "INVALID_TRANSITION", *hypothesis(video_id))

    assert document["error"]["details"]["from"] == status


def test_an_archived_project_takes_no_hypothesis(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    machine.ok("project", "archive", "uno")

    refused(machine, 5, "INVALID_TRANSITION", *hypothesis(video_id))


@pytest.mark.parametrize(
    ("learning", "variable", "field"),
    [(SECRET.upper(), "hook", "learning_id"), ("a", "Mal Puesta", "variable")],
)
def test_a_hypothesis_is_in_kebab_case(
    machine: Machine, learning: str, variable: str, field: str
) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(machine, 3, "MANIFEST_INVALID", *hypothesis(video_id, learning, variable))

    assert document["error"]["details"]["field"] == field
    assert SECRET.upper() not in json.dumps(document)


# The kind of a video is checked against its project every time it is read.


@pytest.mark.parametrize(
    ("kind", "changes", "field"),
    [
        ("generated", {"kind": "footage", "ai_generated": False}, "kind"),
        ("footage", {"kind": "generated", "ai_generated": True}, "kind"),
        ("footage", {"ai_generated": True}, "ai_generated"),
        ("mixed", {"ai_generated": False}, "ai_generated"),
    ],
)
def test_a_kind_edited_by_hand_is_not_used(
    machine: Machine, kind: str, changes: dict[str, object], field: str
) -> None:
    project(machine, kind=kind)
    extra = ("--kind", "generated") if kind == "mixed" else ()
    video_id = new_video(machine, "mi-video", "uno", *extra)
    edit(manifest(machine), **changes)

    for args in (
        ("video", "show", video_id, "--project", "uno"),
        move(video_id, "production"),
        ("video", "create", "mi-video", "--project", "uno", "--date", "20261224", *extra),
        ("project", "validate", "uno"),
    ):
        document = refused(machine, 3, "MANIFEST_INVALID", *args)
        assert document["error"]["details"]["field"] == field


# Sources without credentials.


@pytest.mark.parametrize(
    "url",
    [
        f"https://a.b/#access_token={SECRET}",
        f"https://a.b/#/ruta?token={SECRET}",
        f"https://a.b/?X-Amz-Signature={SECRET}",
        f"https://a.b/?client_secret={SECRET}",
        f"https://a.b/?X-Amz-Credential={SECRET}",
        f"https://a.b/?sessionid={SECRET}",
        f"https://a.b/?OAuth={SECRET}",
        f"https://a.b/?passwd=1&Password={SECRET}",
        f"https://a.b/?q=1#refresh%5Ftoken={SECRET}",
        f"https://{SECRET}@a.b/",
        "https://...",
        "https://.a.b",
        "https://a..b",
        "https://-a.b",
        "https://a.b-/",
        "https://a%20b/",
        "https://[1.2]/",
        "https://[v1.a]/",
        "https://" + "a" * 64 + ".b",
    ],
)
def test_a_source_carries_no_credential_and_has_a_real_host(machine: Machine, url: str) -> None:
    project(machine)
    video_id = new_video(machine)

    document = refused(
        machine, 3, "INVALID_FACT", *fact(video_id, "--url", url, "--date", GOOD_DATE)
    )

    assert document["error"]["details"]["field"] == "sources.url"
    assert SECRET not in json.dumps(document)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org./a",
        "http://localhost:8000/a",
        "https://192.168.0.1/a",
        "https://[2001:db8::1]:443/a",
        "https://españa.es/año?q=clave",
        "https://my_host.example.org/a#secretos-del-mar",
    ],
)
def test_an_ordinary_source_is_accepted(machine: Machine, url: str) -> None:
    project(machine)
    video_id = new_video(machine)

    machine.ok(*fact(video_id, "--url", url, "--date", GOOD_DATE))


# The lock of the project.


def test_every_order_that_writes_takes_the_turn_of_the_project(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(machine, kind="footage")
    held: list[str] = []
    unguarded: list[str] = []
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
            wanted = str(machine.folder() / "project.yaml")
            if file == "video.json" and wanted not in held:
                unguarded.append(name)
            return real(folder, file, *args)

        monkeypatch.setattr(ManifestFolder, name, spy)

    monkeypatch.setattr(FileLocks, "hold", hold)
    for name in ("load", "create", "replace"):
        watched(name)

    video_id = new_video(machine)
    machine.ok(*hypothesis(video_id))
    machine.ok(*fact(video_id, *SOURCED))
    machine.ok(*move(video_id, "production"))
    put(machine, "rejected")
    machine.ok("video", "archive", video_id, "--project", "uno")

    assert unguarded == []


# `project validate` reads the videos too.


def test_validate_reports_the_video_manifests_of_each_project(machine: Machine) -> None:
    project(machine)
    project(machine, "dos")
    new_video(machine)
    new_video(machine, "otro")
    new_video(machine, "mi-video", "dos")

    items = machine.ok("project", "validate")["data"]["items"]

    assert str(manifest(machine)) in items
    assert str(manifest(machine, "mi-video", "dos")) in items

    edit(manifest(machine), revision=0)
    edit(manifest(machine, "mi-video", "dos"), title=" ")
    document = refused(machine, 3, "MANIFEST_INVALID", "project", "validate")

    assert [(p["path"], p["field"]) for p in document["data"]["problems"]] == [
        (str(manifest(machine, "mi-video", "dos")), "title"),
        (str(manifest(machine)), "revision"),
    ]
    assert str(manifest(machine, "otro")) in document["data"]["items"]


def test_validate_reports_two_videos_with_one_identifier(machine: Machine) -> None:
    project(machine)
    video_id = new_video(machine)
    new_video(machine, "otro")
    edit(manifest(machine, "otro"), id=video_id)

    document = refused(machine, 3, "MANIFEST_INVALID", "project", "validate", "uno")

    assert [p["field"] for p in document["data"]["problems"]] == ["id"]


def test_validate_reports_a_videos_folder_that_leads_outside(
    machine: Machine, tmp_path: Path
) -> None:
    project(machine)
    outside = tmp_path / "outside"
    outside.mkdir()
    (machine.folder() / "videos").symlink_to(outside)

    refused(machine, 3, "PATH_OUTSIDE_PROJECT", "project", "validate", "uno")
