"""The states of a publication and the strict reading of its file (story 5.3)."""

import json
from dataclasses import fields
from typing import Any, cast

import pytest

from mcc.publishing.adapters.outbound.documents import JsonPublications
from mcc.publishing.api import Status, can_move, may_have_gone_out
from mcc.publishing.domain.publication import Draft, drafted
from mcc.shared.api import CommandError
from mcc.studio.application.render import passed_control
from mcc.studio.domain.render import Provenance

S = Status
# The table of the architecture; every other pair is refused.
ALLOWED = {
    (S.DRAFT, S.SCHEDULED),
    (S.SCHEDULED, S.DRAFT),
    (S.SCHEDULED, S.PUBLISHING),
    (S.PUBLISHING, S.PUBLISHED),
    (S.PUBLISHING, S.FAILED),
    (S.FAILED, S.SCHEDULED),
    (S.PUBLISHED, S.MEASURED),
}


@pytest.mark.parametrize("current", list(S))
@pytest.mark.parametrize("target", list(S))
def test_only_the_steps_of_the_table_are_allowed(current: Status, target: Status) -> None:
    assert can_move(current, target) is ((current, target) in ALLOWED)


def publication(**changes: object) -> dict[str, Any]:
    document = drafted(
        Draft("Hola"),
        publication_id="pub_" + "0" * 26,
        video_id="vid",
        account_id="insta",
        render_id="rnd",
        sha256="0" * 64,
        ai_generated=False,
        previous=None,
    )
    return document | changes


ATTEMPT = {
    "attempt_id": "a",
    "host_id": "nube",
    "started_at": "2026-12-01T10:00:00Z",
    "remote_handle": None,
    "commit_started_at": None,
    "outcome": "pending",
    "error": None,
}


@pytest.mark.parametrize(
    ("changes", "gone"),
    [
        ({}, False),
        ({"status": "scheduled"}, False),
        ({"status": "failed", "attempts": [ATTEMPT]}, False),
        ({"status": "publishing"}, True),
        ({"status": "published"}, True),
        ({"status": "measured"}, True),
        ({"post_id": "1"}, True),
        ({"url": "https://example.com/1"}, True),
        ({"status": "failed", "attempts": [ATTEMPT | {"outcome": "unknown"}]}, True),
        (
            {"attempts": [ATTEMPT | {"commit_started_at": "2026-12-01T10:00:00Z"}]},
            True,
        ),
        (
            {
                "attempts": [
                    ATTEMPT | {"commit_started_at": "2026-12-01T10:00:00Z", "outcome": "rejected"}
                ]
            },
            False,
        ),
    ],
)
def test_what_may_have_gone_out_counts_as_sent(changes: dict[str, object], gone: bool) -> None:
    assert may_have_gone_out(publication(**changes)) is gone


def parse(content: str) -> dict[str, Any]:
    return JsonPublications().parse("insta.json", content.encode())


IMPORTED = {"imported": True, "status": "published", "caption": None}


def test_only_an_imported_publication_already_sent_lacks_text_and_time() -> None:
    assert parse(json.dumps(publication(**IMPORTED)))["caption"] is None
    assert parse(json.dumps(publication()))["status"] == "draft"


@pytest.mark.parametrize(
    "changes",
    [
        {"caption": None},
        {"status": "scheduled"},
        {"status": "published", "scheduled_at": "2026-12-01T10:00:00Z"},
        IMPORTED | {"status": "draft"},
        {"surprise": 1},
        {"attempts": [ATTEMPT | {"surprise": 1}]},
        {"ai_label": "no"},
        {"cover_at_s": -1},
        {"scheduled_at": "2026-99-01T10:00:00Z"},
    ],
)
def test_a_file_that_says_something_odd_is_not_understood(changes: dict[str, object]) -> None:
    with pytest.raises(CommandError) as error:
        parse(json.dumps(publication(**changes)))

    assert error.value.code == "MANIFEST_INVALID"


@pytest.mark.parametrize(
    ("content", "code"),
    [
        # Complete, so that only the repeated key is wrong.
        (json.dumps(publication())[:-1] + ', "caption": "b"}', "MANIFEST_INVALID"),
        (json.dumps(publication(schema_version=True)), "MANIFEST_INVALID"),
        (json.dumps(publication(schema_version=1.0)), "MANIFEST_INVALID"),
        ("[]", "MANIFEST_INVALID"),
        ('{"schema_version": 2}', "SCHEMA_TOO_NEW"),
    ],
)
def test_repeated_keys_and_newer_versions_are_refused(content: str, code: str) -> None:
    with pytest.raises(CommandError) as error:
        parse(content)

    assert error.value.code == code


class Records:
    def __init__(self, record: Provenance | None) -> None:
        self.record = record

    def provenance(self, folder: str, name: str) -> Provenance | None:
        assert (folder, name) == ("video", "renders/v001.json")
        return self.record


@pytest.mark.parametrize(
    ("changes", "passed"),
    [
        ({}, True),
        ({"kind": "preview"}, False),
        ({"profile": None}, False),
        ({"render_id": "rnd_2"}, False),
        ({"output_sha256": "1" * 64}, False),
        (None, False),
    ],
)
def test_quality_is_that_of_the_very_render(changes: dict[str, Any] | None, passed: bool) -> None:
    said: dict[str, Any] = dict.fromkeys((f.name for f in fields(Provenance)), None)
    said |= {"render_id": "rnd_1", "kind": "final", "profile": "short"}
    said |= {"output_sha256": "0" * 64}
    record = None if changes is None else Provenance(**(said | changes))
    render = {"path": "renders/v001.mp4", "render_id": "rnd_1", "sha256": "0" * 64}

    assert passed_control(cast(Any, Records(record)), "video", render) is passed
