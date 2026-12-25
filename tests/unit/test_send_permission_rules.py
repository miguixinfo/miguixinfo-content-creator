"""Deny wins: which of what enables and what denies is the later one (story 5.3)."""

from datetime import UTC, datetime, timedelta

import pytest

from mcc.publishing.domain.publication import Draft
from mcc.workspace.domain import send_permission as rules
from mcc.workspace.domain.video import CLOCK_SKEW

T = datetime(2026, 1, 1, 12, tzinfo=UTC)
SECOND = timedelta(seconds=1)


@pytest.mark.parametrize(
    ("after", "enabling", "denying", "wins"),
    [
        (SECOND, "a", "a", True),
        (timedelta(), "a", "a", False),
        (CLOCK_SKEW, "a", "b", False),
        (CLOCK_SKEW + SECOND, "a", "b", True),
        (SECOND, None, None, False),
        (SECOND, "a", None, False),
        (SECOND, None, "a", False),
        (CLOCK_SKEW + SECOND, None, None, True),
    ],
)
def test_what_enables_must_be_surely_later(
    after: timedelta, enabling: str | None, denying: str | None, wins: bool
) -> None:
    assert rules.overrides(rules.Moment(T + after, enabling), T, denying) is wins


def event(type_: str, at: datetime, host: str, subject: str = "uno") -> rules.HistoryEvent:
    return rules.HistoryEvent(at, type_, subject, "x", host, "owner", "events/f.jsonl")


@pytest.mark.parametrize(
    ("resumed_at", "now", "paused"),
    [
        # The reproduction of the review: a clock that runs ahead on another machine.
        (T + timedelta(minutes=4), T, True),
        (T + timedelta(minutes=4), T + timedelta(hours=1), True),
        (T + timedelta(minutes=6), T + timedelta(minutes=1), True),
        (T + timedelta(minutes=6), T + timedelta(minutes=6), False),
    ],
)
def test_a_resume_of_another_machine(resumed_at: datetime, now: datetime, paused: bool) -> None:
    history = rules.History(
        (event("project.paused", T, "a"), event("project.resumed", resumed_at, "b"))
    )

    codes = {b.code for b in rules.history_impediments(history, "uno", now)}

    assert (rules.Impediment.PROJECT_PAUSED in codes) is paused


def test_a_pause_dated_in_the_future_counts_already() -> None:
    history = rules.History((event("project.paused", T + SECOND, "a"),))

    (blocker,) = rules.history_impediments(history, "uno", T)

    assert blocker.code == rules.Impediment.PROJECT_PAUSED
    for part in ("owner", "en a ", (T + SECOND).isoformat(), "events/f.jsonl"):
        assert part in blocker.detail


def test_a_file_name_that_looks_like_a_secret_is_not_repeated() -> None:
    secret = "sk-ant-api03-" + "a1B2" * 12
    found = rules.history_impediments(rules.History(unreadable=(secret,)), "uno", T)

    assert secret not in found[0].detail


@pytest.mark.parametrize(
    "caption",
    [
        "\U0001f937\u200d\u2642\ufe0f",
        "\U0001f469\U0001f3fd\u200d\U0001f4bb",
        "\u2764\ufe0f\u200d\U0001f525",
        "\U0001f642\u200d\u2194\ufe0f",
        "10\u00a0€",
    ],
    ids=["shrug", "skin tone", "heart", "head", "no-break space"],
)
def test_emoji_sequences_and_no_break_spaces_are_text(caption: str) -> None:
    assert Draft(caption).problem() is None


@pytest.mark.parametrize(
    "caption",
    [
        "a\u200db",
        "a\u200d\U0001f525",
        "\U0001f525\u200da",
        "\U0001f525\u200d",
        "\u200d\U0001f525",
        "a\u200bb",
        "a\u202eb",
        "a\u2066b",
        "a\rb",
    ],
)
def test_what_is_not_seen_is_still_refused(caption: str) -> None:
    assert Draft(caption).problem() is not None


def test_the_account_that_gave_the_grant_also_voids_the_approval() -> None:
    """Its grant came after that revocation on one machine; the approval, from another one,
    is not surely after it."""
    grant = {"account_id": "otra", "mode": "standing", "scope": ["*"], "revoked_at": None}
    grant |= {"granted_at": (T + 2 * SECOND).isoformat()}
    approval = {
        "approved_at": (T + 3 * SECOND).isoformat(),
        "authorization": {"account_id": "otra", "number": 1},
    }
    granted = rules.HistoryEvent(T + 2 * SECOND, "authorization.granted", "otra", "standing:*", "a")
    revoked = event("authorization.revoked", T, "a", "otra")
    history = rules.History((revoked, granted))

    found = rules.approval_revocations(
        {"authorizations": [grant]}, history, "vid", approval, ["insta"]
    )

    assert found == [revoked]
