"""What choosing one side of a conflict would lose or give back (E06-REQ-04.11, 04.12)."""

from typing import Any

import pytest

from mcc.shared.domain.secrets import REDACTED
from mcc.storage.domain.choice import differing_fields, missing_lines, permits_more, revives, sends

KEY = "sk_" + "a1b2c3d4e5f6a7b8c9d0e1f2"


def project(**fields: Any) -> dict[str, Any]:
    return {"status": "active", "authorizations": [], "budgets": [], **fields}


GRANT = {"account_id": "a", "mode": "standing", "scope": ["publish"], "revoked_at": None}
CAP = {"provider": "Eleven", "unit": "credits", "daily": 5, "monthly": 50}


@pytest.mark.parametrize(
    ("chosen", "other", "expected"),
    [
        (project(authorizations=[GRANT]), project(), ["authorizations"]),
        (
            project(authorizations=[GRANT]),
            project(authorizations=[GRANT | {"revoked_at": "x"}]),
            ["authorizations"],
        ),
        (project(), project(authorizations=[GRANT]), []),
        (project(budgets=[CAP]), project(), ["budgets"]),
        (project(budgets=[CAP | {"monthly": 51}]), project(budgets=[CAP]), ["budgets"]),
        (project(budgets=[CAP | {"provider": "eleven"}]), project(budgets=[CAP]), []),
        (project(), project(status="paused"), ["status"]),
        (project(), project(status="archived"), ["status"]),
        (project(status="paused"), project(), []),
    ],
)
def test_what_a_project_permits_beyond_another(
    chosen: dict[str, Any], other: dict[str, Any], expected: list[str]
) -> None:
    assert permits_more("project.yaml", chosen, other) == expected


def account(**publishing: Any) -> dict[str, Any]:
    base = {"enabled": False, "runner": "cloud", "max_per_day": 1, "stale_after_h": None}
    return {"publishing": base | publishing}


@pytest.mark.parametrize(
    ("chosen", "expected"),
    [
        (account(), []),
        (account(enabled=True), ["publishing.enabled"]),
        (account(runner="local"), ["publishing.runner"]),
        (account(max_per_day=2), ["publishing.max_per_day"]),
        (account(max_per_day=None), ["publishing.max_per_day"]),
        (account(stale_after_h=21), ["publishing.stale_after_h"]),
        (account(stale_after_h=20), []),
    ],
)
def test_what_an_account_permits_beyond_another(
    chosen: dict[str, Any], expected: list[str]
) -> None:
    assert permits_more("account.yaml", chosen, account()) == expected


def test_a_version_that_cannot_be_read_may_be_narrower() -> None:
    assert permits_more("project.yaml", project(), None) == ["unreadable"]


def test_what_counts_as_a_send() -> None:
    assert sends({"status": "draft", "attempts": [{"commit_started_at": None}]}) == set()
    for status in ("publishing", "published", "measured"):
        assert sends({"status": status})
    assert sends({"legacy": {"publication": "published"}})
    assert not sends({"legacy": {"publication": "pending"}})
    assert not sends({"post_id": "1"}) <= sends({"post_id": "2"})


def test_fields_are_named_and_values_are_not() -> None:
    one = {"a": {"b": 1, "c": 2}, "d": [1], KEY: 1, "same": 1}
    other = {"a": {"b": 9, "c": 2}, "d": [2], "same": 1, "new": None}

    assert sorted(differing_fields(one, other)) == sorted(["a.b", "d", "new", REDACTED])


def test_a_missing_line_with_a_key_is_not_repeated() -> None:
    assert missing_lines(b"a\n", f"a\nb\n{KEY}\n".encode()) == ["b", REDACTED]


APPROVED = {"decision": "approved", "at": "t1"}
REJECTED = {"decision": "rejected", "at": "t2"}


def video(status: str, at: str | None = None, *decisions: dict[str, str]) -> dict[str, Any]:
    approval = None if at is None else {"approved_at": at}
    return {"status": status, "approval": approval, "decisions": list(decisions)}


@pytest.mark.parametrize(
    ("chosen", "other", "expected"),
    [
        (video("approved", "t1", APPROVED), video("archived", "t1", APPROVED), True),
        (video("review"), video("archived"), True),
        (video("archived"), video("archived"), False),
        (video("approved", "t1", APPROVED), video("rejected", None, REJECTED), True),
        (video("approved", "t1", APPROVED), video("review", None, APPROVED), True),
        (video("approved", "t1", APPROVED), video("review"), False),
        (video("approved", "t3", REJECTED), video("rejected", None, REJECTED), False),
        (video("review"), video("approved", "t1", APPROVED), False),
    ],
)
def test_what_brings_back_a_withdrawn_video(
    chosen: dict[str, Any], other: dict[str, Any], expected: bool
) -> None:
    assert revives(chosen, other) is expected


@pytest.mark.parametrize(
    ("chosen", "other", "expected"),
    [
        (project(accounts=["a"]), project(), ["accounts"]),
        (project(), project(accounts=["a"]), []),
        (project(kind="a"), project(kind="b"), ["kind"]),
        (
            project(authorizations=[GRANT | {"granted_at": "t2"}]),
            project(authorizations=[GRANT | {"granted_at": "t1"}]),
            ["authorizations"],
        ),
        (
            project(authorizations=[GRANT]),
            project(authorizations=[GRANT, GRANT | {"mode": "per_video"}]),
            ["authorizations"],
        ),
    ],
)
def test_what_else_a_project_permits(
    chosen: dict[str, Any], other: dict[str, Any], expected: list[str]
) -> None:
    assert permits_more("project.yaml", chosen, other) == expected


@pytest.mark.parametrize(
    ("chosen", "other", "expected"),
    [
        ("unknown", "invalid", ["credential_status"]),
        ("valid", "unknown", ["credential_status"]),
        ("invalid", "valid", []),
    ],
)
def test_a_better_credential_permits_more(chosen: str, other: str, expected: list[str]) -> None:
    one = account() | {"credential_status": chosen}
    two = account() | {"credential_status": other}

    assert permits_more("account.yaml", one, two) == expected


@pytest.mark.parametrize("name", ["platform", "timezone", "credential_ref"])
def test_another_network_zone_or_credential_is_asked_about(name: str) -> None:
    assert permits_more("account.yaml", account() | {name: "x"}, account() | {name: "y"}) == [name]


def decided(verdict: str, at: str) -> dict[str, str]:
    return {"decision": verdict, "at": at}


def rendered(document: dict[str, Any], *versions: int) -> dict[str, Any]:
    renders = [{"render_id": f"r{n}", "version": n, "kind": "final"} for n in versions]
    if document["approval"] is not None:
        document["approval"]["render_id"] = f"r{versions[-1]}"
    return document | {"renders": renders}


OLD, NEW = "2026-12-01T10:00:00+00:00", "2026-12-02T10:00:00+00:00"


def test_a_newer_approval_of_the_other_side_is_not_undone() -> None:
    old = video("approved", OLD, decided("approved", OLD))
    new = video("approved", NEW, decided("approved", NEW))

    assert revives(old, new)
    assert not revives(new, old)
    # It knew the old one and replaced it.
    both = video("approved", NEW, decided("approved", OLD), decided("approved", NEW))
    assert revives(old, both)


def test_a_newer_render_of_the_other_side_is_not_undone() -> None:
    approved = rendered(video("approved", OLD, decided("approved", OLD)), 1)
    newer = rendered(video("review"), 1, 2)

    assert revives(approved, newer)
    assert not revives(approved, rendered(video("review"), 1))
