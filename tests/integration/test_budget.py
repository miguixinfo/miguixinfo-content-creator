"""Story 4.3, steps 1 and 2: nothing is paid without a grant, and a grant only for what fits.

The clock is injected, so day and month boundaries do not depend on when the tests run.
No test calls the network: there is no paid adapter yet.
"""

import copy
import dataclasses
import json
import multiprocessing
import pickle
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from multiprocessing.queues import Queue
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.integrations import wiring
from mcc.integrations.adapters.outbound.ledger import TurnLedger
from mcc.integrations.api import (
    BudgetGrant,
    estimate_credits,
    release_grant,
    reserve_budget,
    settle_grant,
    use_grant,
)
from mcc.integrations.application import gate
from mcc.integrations.domain.spend import Entry, Kind
from mcc.shared.api import CommandError, exit_code_for
from mcc.workspace.api import project_turn
from tests.integration import test_project_state as state
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree

NOON = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4
QUOTE = "quo_" + "0" * 26


@dataclass
class Clock:
    now: datetime = NOON

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(wiring, "_now", lambda: clock.now)
    return clock


def budget(m: Machine, daily: float = 1000, monthly: float = 15000, project: str = "uno") -> None:
    args = ["project", "set-budget", project, "--provider", "elevenlabs", "--unit", "credits"]
    m.ok(*args, "--daily", str(daily), "--monthly", str(monthly), "--source", "msg-1")


@pytest.fixture
def uno(machine: Machine, clock: Clock) -> Path:
    folder = machine.create()
    budget(machine)
    return folder


_REQUESTS = iter(range(10**6))


def reserve(
    amount: float = 100,
    subject: str = "vid-1",
    request: str | None = None,
    project: str = "uno",
    provider: str = "elevenlabs",
) -> BudgetGrant:
    request = request or f"req-{next(_REQUESTS)}"
    return reserve_budget(project, provider, "credits", amount, subject, request)


def use(grant: BudgetGrant) -> None:
    use_grant(grant, grant.project_id, grant.provider, grant.unit, grant.amount)


def denied(code: str, call: Callable[[], object]) -> CommandError:
    with pytest.raises(CommandError) as raised:
        call()
    assert raised.value.code == code, raised.value
    return raised.value


def quoted(amount: float = 100, subject: str = "vid-1") -> str:
    error = denied("BUDGET_REQUIRED", lambda: reserve(amount, subject))
    assert exit_code_for(error.code) == 6
    quote_id: str = error.details["quote_id"]
    return quote_id


def approve(m: Machine, quote_id: str, *extra: str) -> dict[str, Any]:
    return m.ok("budget", "approve", quote_id, "--project", "uno", "--source", "msg-9", *extra)


def status(m: Machine, project: str = "uno") -> dict[str, Any]:
    document = m.ok("budget", "status", "--project", project)
    data: dict[str, Any] = document["data"]
    data["warnings"] = [w["code"] for w in document["warnings"]]
    return data


def figures(m: Machine) -> dict[str, tuple[float, float, float]]:
    (item,) = status(m)["items"]
    return {
        period: (item[period]["spent"], item[period]["reserved"], item[period]["remaining"])
        for period in ("day", "month")
    }


def lines(folder: Path) -> list[dict[str, Any]]:
    found = [
        json.loads(line)
        for path in sorted((folder / "spend").glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    for line in found:
        jsonschema.validate(line, load("spend-entry.schema.json"))
    return found


def ledger_file(folder: Path, name: str = "202612-nube.jsonl") -> Path:
    (folder / "spend").mkdir(exist_ok=True)
    return folder / "spend" / name


# Estimate, grant and ledger.


@pytest.mark.parametrize(("text", "credits"), [("", 0), ("a" * 100, 100), ("año 🏍", 6)])
def test_the_estimate_is_one_credit_per_character_and_by_excess(text: str, credits: int) -> None:
    assert estimate_credits(text) == credits


def test_the_reservation_is_on_disk_before_the_grant_and_settles_at_the_real_cost(
    machine: Machine, uno: Path
) -> None:
    """The ledger of an accepted request (E04-REQ-03.2)."""
    grant = reserve(estimate_credits("a" * 100))
    (reserved,) = lines(uno)
    assert (reserved["kind"], reserved["amount"]) == ("reserved", 100)
    assert figures(machine)["day"] == (0, 100, 900)

    use(grant)
    settle_grant(grant, 52)

    _, used, settled = lines(uno)
    assert (used["kind"], used["amount"]) == ("used", 100)
    assert used["reservation_id"] == reserved["entry_id"]
    assert (settled["kind"], settled["amount"], settled["assumed"]) == ("settled", 52, False)
    assert settled["reservation_id"] == reserved["entry_id"] == grant.reservation_id
    assert (uno / "spend" / "202612-nube.jsonl").is_file()
    assert figures(machine) == {"day": (52, 0, 948), "month": (52, 0, 14948)}
    assert status(machine)["warnings"] == []


def test_status_shows_cap_spent_reserved_and_what_is_left(machine: Machine, uno: Path) -> None:
    """E04-REQ-03.1: the figures of the story."""
    settle_grant(reserve(300), 300)
    reserve(100)

    (item,) = status(machine)["items"]

    assert item["day"] == {"cap": 1000, "spent": 300, "reserved": 100, "remaining": 600}
    assert item["month"] == {"cap": 15000, "spent": 300, "reserved": 100, "remaining": 14600}
    before = tree(machine.store)
    assert status(machine) == status(machine)
    assert tree(machine.store) == before


@pytest.mark.parametrize("cost", [None, -1, float("nan"), float("inf"), 1e12, True, "52"])
def test_a_lost_or_meaningless_cost_counts_what_was_reserved(
    machine: Machine, uno: Path, cost: Any
) -> None:
    """The ledger of a lost response (E04-REQ-03.3): never released, and reported."""
    grant = reserve(100)
    use(grant)

    settle_grant(grant, cost)

    settled = lines(uno)[-1]
    assert (settled["kind"], settled["amount"], settled["assumed"]) == ("settled", 100, True)
    assert figures(machine)["day"] == (100, 0, 900)
    assert status(machine)["items"][0]["assumed"] == 100
    assert status(machine)["warnings"] == ["SPEND_ASSUMED"]
    denied("GRANT_REJECTED", lambda: release_grant(grant))


def test_a_cost_above_the_estimate_is_recorded_as_it_is(machine: Machine, uno: Path) -> None:
    settle_grant(reserve(100), 130.5)

    assert figures(machine)["day"] == (130.5, 0, 869.5)


def test_a_request_the_provider_refused_spends_nothing(machine: Machine, uno: Path) -> None:
    """E04-REQ-03.4."""
    grant = reserve(100, request="take-1")
    use(grant)

    release_grant(grant)
    release_grant(grant)  # the same answer twice is one line

    assert [line["kind"] for line in lines(uno)] == ["reserved", "used", "released"]
    assert figures(machine)["day"] == (0, 0, 1000)
    denied("GRANT_REJECTED", lambda: settle_grant(grant, 5))
    reserve(100, request="take-1")  # nothing was charged, so it may be tried again


def test_a_reservation_nobody_closed_stays_counted_and_is_spent_after_a_day(
    machine: Machine, uno: Path, clock: Clock
) -> None:
    budget(machine, 150, 15000)
    reserve(100)

    clock.forward(hours=11, minutes=59)  # still the same day in Madrid
    assert figures(machine)["month"] == (0, 100, 14900)
    clock.forward(hours=12, minutes=1)

    assert figures(machine) == {"day": (0, 0, 150), "month": (100, 0, 14900)}
    assert status(machine)["items"][0]["stale_reservations"] == 1
    assert status(machine)["warnings"] == ["SPEND_ASSUMED"]


def test_the_same_request_is_never_charged_twice(machine: Machine, uno: Path) -> None:
    grant = reserve(100, request="take-1")

    for amount in (100, 1):

        def again(amount: int = amount) -> BudgetGrant:
            return reserve(amount, request="take-1")

        error = denied("ALREADY_EXISTS", again)
        assert error.details["reservation_id"] == grant.reservation_id
    settle_grant(grant, 100)
    denied("ALREADY_EXISTS", lambda: reserve(100, request="take-1"))

    assert len(lines(uno)) == 2


@pytest.mark.parametrize("period", ["daily", "monthly"])
def test_reaching_a_cap_fits_and_one_more_does_not(
    machine: Machine, uno: Path, period: str
) -> None:
    budget(machine, *((100, 15000) if period == "daily" else (1000, 100)))
    settle_grant(reserve(60), 60)
    quoted(40.000001, "vid-2")

    reserve(40)  # with what is already reserved, exactly the cap

    error = denied("BUDGET_REQUIRED", lambda: reserve(1))
    assert error.details["reason"] == period
    assert [line["kind"] for line in lines(uno)].count("reserved") == 2


@pytest.mark.parametrize("caps", [None, (0, 15000), (1000, 0), (0, 0)])
def test_without_a_confirmed_cap_nothing_is_granted(
    machine: Machine, clock: Clock, caps: tuple[int, int] | None
) -> None:
    folder = machine.create()
    if caps:
        budget(machine, *caps)

    error = denied("BUDGET_REQUIRED", lambda: reserve(100))

    assert error.details["reason"] == "no_budget"
    assert [line["kind"] for line in lines(folder)] == ["quoted"]


def test_a_cap_of_another_service_or_unit_does_not_count(machine: Machine, uno: Path) -> None:
    settle_grant(reserve(1000), 1000)

    denied("BUDGET_REQUIRED", lambda: reserve(1, provider="higgsfield"))
    denied("BUDGET_REQUIRED", lambda: reserve_budget("uno", "elevenlabs", "usd", 1, "v", "r"))


def test_asking_again_keeps_the_same_quote(machine: Machine, uno: Path) -> None:
    """The ledger of a refused request (INV-5.2)."""
    budget(machine, 10, 10)

    assert quoted() == quoted()
    assert quoted(subject="vid-2") != quoted()

    first, _ = lines(uno)
    assert (first["kind"], first["amount"], first["subject_id"]) == ("quoted", 100, "vid-1")


@pytest.mark.parametrize(
    "amount", [0, -5, float("nan"), float("inf"), float("-inf"), 1e12, True, "100", None]
)
def test_an_amount_that_means_nothing_is_refused(uno: Path, amount: Any) -> None:
    error = denied("MANIFEST_INVALID", lambda: reserve(amount))

    assert error.details == {"field": "amount"}
    assert not (uno / "spend").exists()


@pytest.mark.parametrize("field", ["provider", "subject_id", "request_id"])
def test_what_looks_like_a_credential_is_neither_stored_nor_repeated(uno: Path, field: str) -> None:
    values = {"provider": "elevenlabs", "subject_id": "v", "request_id": "r"} | {field: SECRET}

    error = denied(
        "MANIFEST_INVALID",
        lambda: reserve_budget(
            "uno", values["provider"], "credits", 1, values["subject_id"], values["request_id"]
        ),
    )

    assert SECRET not in f"{error} {error.hint} {error.details}"
    assert not (uno / "spend").exists()


# The grant (INV-5.3 and 5.4).


@pytest.mark.parametrize(
    "asked",
    [
        ("dos", "elevenlabs", "credits", 100),
        ("uno", "higgsfield", "credits", 100),
        ("uno", "elevenlabs", "usd", 100),
        ("uno", "elevenlabs", "credits", 101),
        ("uno", "elevenlabs", "credits", 99),
    ],
)
def test_a_grant_is_for_one_project_service_and_amount(
    uno: Path, asked: tuple[str, str, str, int]
) -> None:
    grant = reserve(100)

    denied("GRANT_REJECTED", lambda: use_grant(grant, *asked))

    use(grant)  # the refusal did not spend it


def test_a_grant_is_used_once_and_cannot_be_copied(uno: Path) -> None:
    grant = reserve(100)
    for duplicate in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError):
            duplicate(grant)
    use(grant)

    error = denied("GRANT_REJECTED", lambda: use(grant))

    assert exit_code_for(error.code) == 6


@pytest.mark.parametrize("released", [False, True])
def test_a_closed_grant_cannot_be_used(uno: Path, released: bool) -> None:
    grant = reserve(100)
    if released:
        release_grant(grant)
    else:
        settle_grant(grant, 1)

    denied("GRANT_REJECTED", lambda: use(grant))


# Punctual approval (INV-5.5).


def test_an_approval_allows_one_operation_and_raises_no_cap(machine: Machine, uno: Path) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    manifest = (uno / "project.yaml").read_bytes()

    data = approve(machine, quote_id, "--actor", "owner")["data"]

    assert data["changed"] is True
    assert data["quote"]["expires_at"] == "2026-12-25T12:00:00+00:00"
    approved = lines(uno)[-1]
    assert (approved["kind"], approved["actor"], approved["authorized_by"]) == (
        "approved",
        "owner",
        "owner",
    )
    assert (approved["source"], approved["at"]) == ("msg-9", "2026-12-24T12:00:00+00:00")
    event = machine.events()[-1]
    assert (event["type"], event["subject_id"], event["source"]) == (
        "budget.approved",
        quote_id,
        "msg-9",
    )
    assert (uno / "project.yaml").read_bytes() == manifest
    before = tree(machine.store)
    assert approve(machine, quote_id)["data"]["changed"] is False
    assert tree(machine.store) == before

    grant = reserve(100)

    assert lines(uno)[-1]["quote_id"] == quote_id
    use(grant)
    assert quoted() != quote_id
    assert [q["state"] for q in status(machine)["quotes"]] == ["used", "pending"]
    code, document = machine.run(
        "budget", "approve", quote_id, "--project", "uno", "--source", "msg-9"
    )
    assert (code, document["error"]["code"]) == (5, "INVALID_TRANSITION")


def test_an_approval_that_was_not_needed_is_not_spent(machine: Machine, uno: Path) -> None:
    budget(machine, 10, 10)
    approve(machine, quoted())
    budget(machine, 1000, 1000)

    reserve(100)

    assert lines(uno)[-1]["quote_id"] is None
    assert status(machine)["quotes"][0]["state"] == "approved"


def test_an_approval_is_for_that_operation_and_no_more(machine: Machine, uno: Path) -> None:
    budget(machine, 10, 10)
    approve(machine, quoted())

    quoted(101)
    quoted(100, "vid-2")
    grant = reserve(90)  # less than approved fits in it

    release_grant(grant)
    reserve(100)  # nothing was sent, so the approval still stands


@pytest.mark.parametrize(("hours", "passes"), [(23.999, True), (24, False), (25, False)])
def test_an_approval_lasts_24_hours(
    machine: Machine, uno: Path, clock: Clock, hours: float, passes: bool
) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    approve(machine, quote_id)

    clock.forward(hours=hours)

    if passes:
        reserve(100)
        return
    assert quoted() != quote_id
    assert status(machine)["quotes"][0]["state"] == "expired"
    code, _ = machine.run("budget", "approve", quote_id, "--project", "uno", "--source", "m")
    assert code == 5


def test_a_dry_run_of_an_approval_writes_nothing(machine: Machine, uno: Path) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    before = tree(machine.store)

    data = approve(machine, quote_id, "--dry-run")["data"]

    assert (data["changed"], data["plan"]) == (False, {"changes": True})
    assert tree(machine.store) == before


@pytest.mark.parametrize(
    ("quote_id", "source", "expected"),
    [
        (QUOTE, "msg", (4, "QUOTE_NOT_FOUND")),
        (SECRET, "msg", (4, "QUOTE_NOT_FOUND")),
        (QUOTE, " ", (3, "MANIFEST_INVALID")),
        (QUOTE, "token: " + SECRET, (3, "MANIFEST_INVALID")),
    ],
)
def test_an_approval_that_cannot_be_recorded(
    machine: Machine, uno: Path, quote_id: str, source: str, expected: tuple[int, str]
) -> None:
    before = tree(machine.store)

    code, document = machine.run(
        "budget", "approve", quote_id, "--project", "uno", "--source", source
    )

    assert (code, document["error"]["code"]) == expected
    assert SECRET not in json.dumps(document)
    assert tree(machine.store) == before


# A stopped project (INV-5.8).


def _pause(m: Machine) -> None:
    m.ok("project", "pause", "uno")


def _archive(m: Machine) -> None:
    m.ok("project", "archive", "uno")


def _stop_store(m: Machine) -> None:
    (m.store / "PAUSE").write_text("")


@pytest.mark.parametrize(
    ("stop", "reason"),
    [
        (_pause, "project_paused"),
        (_archive, "project_archived"),
        (_stop_store, "store_paused"),
    ],
)
def test_a_stopped_project_spends_nothing_even_with_an_approval(
    machine: Machine, uno: Path, stop: Callable[[Machine], None], reason: str
) -> None:
    budget(machine, 10, 10)
    approve(machine, quoted())
    stop(machine)
    before = tree(uno / "spend")

    error = denied("SPENDING_BLOCKED", lambda: reserve(100))

    assert error.details == {"reason": reason}
    assert exit_code_for(error.code) == 6
    assert tree(uno / "spend") == before
    data = status(machine)
    assert data["blocked"] == reason
    assert data["items"][0]["day"]["remaining"] == 0


@pytest.mark.parametrize("stop", [_pause, _stop_store])
def test_a_pause_between_the_grant_and_the_call_releases_it(
    machine: Machine, uno: Path, stop: Callable[[Machine], None]
) -> None:
    grant = reserve(100)
    stop(machine)

    denied("SPENDING_BLOCKED", lambda: use(grant))

    assert lines(uno)[-1]["kind"] == "released"


def test_what_happened_is_recorded_even_if_the_project_stopped(machine: Machine, uno: Path) -> None:
    grant = reserve(100)
    use(grant)
    _archive(machine)

    settle_grant(grant, 40)

    assert lines(uno)[-1]["amount"] == 40


def test_an_archived_project_takes_no_approval(machine: Machine, uno: Path) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    _archive(machine)

    code, document = machine.run("budget", "approve", quote_id, "--project", "uno", "--source", "m")

    assert (code, document["error"]["code"]) == (5, "INVALID_TRANSITION")


# Days and months are those of Madrid.


@pytest.mark.parametrize(
    ("before", "after", "same_month"),
    [
        # Winter midnight is 23:00 UTC.
        ("2026-12-24T22:59:59", "2026-12-24T23:00:00", True),
        # The day the clocks go forward lasts 23 hours; summer midnight is 22:00 UTC.
        ("2027-03-28T21:59:59", "2027-03-28T22:00:00", True),
        # The day they go back lasts 25.
        ("2027-10-31T22:59:59", "2027-10-31T23:00:00", False),
        # Month and year end.
        ("2027-01-31T22:59:59", "2027-01-31T23:00:00", False),
        ("2026-12-31T22:59:59", "2026-12-31T23:00:00", False),
    ],
)
def test_the_day_and_the_month_end_at_midnight_in_madrid(
    machine: Machine, uno: Path, clock: Clock, before: str, after: str, same_month: bool
) -> None:
    budget(machine, 100, 150)
    clock.now = datetime.fromisoformat(before + "+00:00")
    settle_grant(reserve(100), 100)
    denied("BUDGET_REQUIRED", lambda: reserve(1, "a"))

    clock.now = datetime.fromisoformat(after + "+00:00")

    if same_month:
        assert figures(machine) == {"day": (0, 0, 50), "month": (100, 0, 50)}
        assert denied("BUDGET_REQUIRED", lambda: reserve(51)).details["reason"] == "monthly"
    else:
        assert figures(machine) == {"day": (0, 0, 100), "month": (0, 0, 150)}
        reserve(100)


@pytest.mark.parametrize("midnight", ["2027-03-27T23:00:00", "2027-10-30T22:00:00"])
def test_the_first_midnight_of_a_clock_change_starts_the_day(
    machine: Machine, uno: Path, clock: Clock, midnight: str
) -> None:
    budget(machine, 100, 15000)
    start = datetime.fromisoformat(midnight + "+00:00")
    clock.now = start - timedelta(seconds=1)
    settle_grant(reserve(100), 100)

    clock.now = start

    reserve(100)


def test_the_file_of_a_line_is_that_of_its_month_in_madrid(
    machine: Machine, uno: Path, clock: Clock
) -> None:
    clock.now = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)

    reserve(1)

    assert [p.name for p in (uno / "spend").iterdir()] == ["202701-nube.jsonl"]


def test_a_line_from_the_future_stops_the_spending(
    machine: Machine, uno: Path, clock: Clock
) -> None:
    reserve(1)
    clock.forward(minutes=-5)
    reserve(1)  # five minutes of difference between clocks are accepted
    clock.forward(seconds=-1)

    error = denied("MANIFEST_INVALID", lambda: reserve(1))

    assert "reloj" in error.message
    assert status(machine)["items"][0]["day"]["remaining"] == 0


def test_a_clock_without_a_time_zone_stops_the_spending(uno: Path, clock: Clock) -> None:
    clock.now = datetime(2026, 12, 24, 12, 0)

    error = denied("SPENDING_BLOCKED", lambda: reserve(1))

    assert error.details == {"reason": "clock"}


# The ledger cannot be trusted (INV-5.7).


def _line(**changes: Any) -> str:
    line: dict[str, Any] = {
        "schema_version": 1,
        "entry_id": "spn_" + "1" * 26,
        "at": "2026-12-24T10:00:00+00:00",
        "host_id": "mac",
        "provider": "elevenlabs",
        "unit": "credits",
        "kind": "reserved",
        "amount": 1,
        "quote_id": None,
        "subject_id": "v",
        "request_id": "r",
        "reservation_id": None,
        "assumed": False,
        "actor": None,
        "authorized_by": None,
        "source": None,
    } | changes
    return json.dumps(line) + "\n"


def _close(entry: str, **changes: Any) -> str:
    values: dict[str, Any] = {"entry_id": entry, "kind": "released"}
    values |= {"reservation_id": "spn_" + "1" * 26}
    return _line(**(values | changes))


def _quote(entry: str, **changes: Any) -> str:
    values: dict[str, Any] = {"entry_id": entry, "kind": "quoted", "quote_id": QUOTE}
    return _line(**(values | changes))


OTHER = "spn_" + "2" * 26
THIRD = "spn_" + "3" * 26

CORRUPT = {
    "cut": _line()[:-20],
    "garbage": "no\n" + _line(),
    "not an object": "[1]\n",
    "deep": "[" * 100_000 + "\n",
    "duplicate key": _line().replace('"amount": 1', '"amount": 500, "amount": 1'),
    "unknown field": _line(extra=1),
    "missing field": _line().replace('"assumed": false, ', ""),
    "nan": _line().replace('"amount": 1', '"amount": NaN'),
    "negative": _line(amount=-1),
    "zero": _line(amount=0),
    "absurd": _line(amount=1e12),
    "text amount": _line(amount="1"),
    "boolean amount": _line(amount=True),
    "newer schema": _line(schema_version=2),
    "no offset": _line(at="2026-12-24T10:00:00"),
    "impossible date": _line(at="2026-13-01T10:00:00+00:00"),
    "no request": _line(request_id=None),
    "close without reservation": _line(kind="settled"),
    "repeated id": _line() + _line(),
    "orphan close": _close(OTHER),
    "close of another service": _line() + _close(OTHER, provider="other"),
    "closed twice": _line() + _close(OTHER) + _close(THIRD),
    "orphan approval": _line(
        kind="approved", quote_id=QUOTE, actor="owner", authorized_by="owner", source="m"
    ),
    "approval of another amount": _quote(OTHER)
    + _quote(THIRD, kind="approved", amount=9, actor="owner", authorized_by="owner", source="m"),
    "repeated quote": _quote(OTHER) + _quote(THIRD),
    "orphan use": _close(OTHER, kind="used"),
    "use of another amount": _line() + _close(OTHER, kind="used", amount=2),
    "used twice": _line() + _close(OTHER, kind="used") + _close(THIRD, kind="used"),
    "use without reservation": _line(kind="used"),
    "used after released": _line()
    + _close(OTHER)
    + _close(THIRD, kind="used", at="2026-12-24T10:00:01+00:00"),
}


@pytest.mark.parametrize("content", CORRUPT.values(), ids=CORRUPT)
def test_with_a_line_in_doubt_nothing_is_granted_and_the_file_is_named(
    machine: Machine, uno: Path, content: str
) -> None:
    path = ledger_file(uno, "202612-mac.jsonl")
    path.write_text(content, encoding="utf-8")
    before = tree(machine.store)

    error = denied("MANIFEST_INVALID", lambda: reserve(1))

    assert error.details["path"] == str(path)
    assert tree(machine.store) == before
    data = status(machine)
    assert "LEDGER_UNREADABLE" in data["warnings"]
    assert data["problems"][0]["path"] == str(path)
    assert all(item["day"]["remaining"] == 0 for item in data["items"])


def test_status_tolerates_a_line_cut_short_and_counts_the_rest(machine: Machine, uno: Path) -> None:
    settle_grant(reserve(100), 100)
    path = uno / "spend" / "202612-nube.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"schema')

    data = status(machine)

    assert data["items"][0]["day"]["spent"] == 100
    assert data["problems"] == [
        {"path": str(path), "line": 3, "reason": "línea ilegible o no válida"}
    ]


def test_a_whole_line_without_its_newline_and_a_blank_one_are_read(
    machine: Machine, uno: Path
) -> None:
    ledger_file(uno).write_text("\n" + _line(amount=7).rstrip("\n"), encoding="utf-8")

    assert figures(machine)["day"] == (0, 7, 993)
    reserve(1)
    assert figures(machine)["day"] == (0, 8, 992)


def _conflict_copy(spend: Path) -> Path:
    path = spend / "202612-mac (conflict).jsonl"
    path.write_text(_line())
    return path


def _folder(spend: Path) -> Path:
    path = spend / "202612-mac.jsonl"
    path.mkdir()
    return path


def _link(spend: Path) -> Path:
    path = spend / "202612-mac.jsonl"
    path.symlink_to(spend / "nowhere")
    return path


@pytest.mark.parametrize("spoil", [_conflict_copy, _folder, _link])
def test_anything_else_in_the_folder_stops_the_spending(
    uno: Path, spoil: Callable[[Path], Path]
) -> None:
    (uno / "spend").mkdir()
    path = spoil(uno / "spend")

    error = denied("MANIFEST_INVALID", lambda: reserve(1))

    assert error.details["path"] == str(path)


@pytest.mark.parametrize("link", [False, True])
def test_a_spend_folder_that_is_not_one_stops_the_spending(
    machine: Machine, uno: Path, link: bool
) -> None:
    if link:
        machine.create("dos")
        (uno / "spend").symlink_to(machine.folder("dos"))
    else:
        (uno / "spend").write_text("")

    with pytest.raises(CommandError):
        reserve(1)
    assert machine.run("budget", "status", "--project", "uno")[0] == 3


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("daily: 1000", "daily: 1000\n  daily: 9999"),
        ("daily: 1000", "daily: 1000\n  extra: 1"),
        ("daily: 1000", "daily: -1"),
        ("status: active", "status: other"),
        ("status: active", "status: ["),
    ],
)
def test_a_manifest_in_doubt_grants_nothing(uno: Path, old: str, new: str) -> None:
    path = uno / "project.yaml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))

    with pytest.raises(CommandError):
        reserve(1)
    assert not (uno / "spend").exists()


def test_a_reservation_that_cannot_be_written_gives_no_grant(uno: Path) -> None:
    (uno / "spend").mkdir(mode=0o500)
    try:
        with pytest.raises(CommandError):
            reserve(1)
    finally:
        (uno / "spend").chmod(0o700)


def test_a_project_that_does_not_exist(machine: Machine, uno: Path) -> None:
    denied("PROJECT_NOT_FOUND", lambda: reserve(1, project="nada"))
    assert machine.run("budget", "status", "--project", "nada")[0] == 4


# Isolation (INV-13) and machines.


def test_the_spend_of_a_project_does_not_touch_or_count_in_another(
    machine: Machine, uno: Path
) -> None:
    machine.create("dos")
    budget(machine, project="dos")
    other = tree(machine.folder("dos"))

    settle_grant(reserve(1000), 1000)

    assert tree(machine.folder("dos")) == other
    assert status(machine, "dos")["items"][0]["day"]["spent"] == 0
    reserve(1000, project="dos")


def test_the_cap_counts_the_ledgers_of_every_machine_and_month_file(
    machine: Machine, uno: Path
) -> None:
    ledger_file(uno, "202612-mac.jsonl").write_text(_line(amount=600))
    ledger_file(uno, "202601-old.jsonl").write_text(_line(entry_id=OTHER, amount=300))

    quoted(101)
    reserve(100)

    assert figures(machine)["month"] == (0, 1000, 14000)


def _foreign(**changes: Any) -> Callable[[TurnLedger, Entry], None]:
    """Another machine writes its line between our first read and our own line."""

    def interleaved(ledger: TurnLedger, entry: Entry, real=TurnLedger.append) -> None:  # type: ignore[no-untyped-def]
        if entry.kind == Kind.RESERVED:
            folder = Path(ledger._turn._lines._folder) / "spend"  # type: ignore[attr-defined]
            folder.mkdir(exist_ok=True)
            (folder / "202612-mac.jsonl").write_text(_line(**changes))
        real(ledger, entry)

    return interleaved


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"amount": 901}, "BUDGET_REQUIRED"),
        ({"request_id": "take-1"}, "ALREADY_EXISTS"),
    ],
)
def test_what_another_machine_wrote_meanwhile_takes_the_reservation_back(
    machine: Machine, uno: Path, monkeypatch: pytest.MonkeyPatch, changes: Any, code: str
) -> None:
    monkeypatch.setattr(TurnLedger, "append", _foreign(**changes))

    denied(code, lambda: reserve(100, request="take-1"))

    mine = [line["kind"] for line in lines(uno) if line["host_id"] == "nube"]
    assert mine[:2] == ["reserved", "released"]


def test_an_approval_taken_by_another_machine_meanwhile_is_not_used_twice(
    machine: Machine, uno: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    approve(machine, quote_id)
    monkeypatch.setattr(TurnLedger, "append", _foreign(quote_id=quote_id))

    denied("GRANT_REJECTED", lambda: reserve(100))

    assert [line["kind"] for line in lines(uno)][-1] == "released"


def _ask(number: int, state_dir: str, host: str, start: Any, answers: "Queue[str]") -> None:
    import os

    os.environ["MCC_STATE_DIR"] = state_dir
    os.environ["MCC_HOST_ID"] = host
    start.wait()
    try:
        reserve(100, request=f"process-{number}")
        answers.put("granted")
    except CommandError as error:
        answers.put(error.code)


@pytest.mark.parametrize("machines", [1, 2])
def test_processes_at_once_never_exceed_the_cap(machine: Machine, uno: Path, machines: int) -> None:
    """INV-5.6, and two state folders, where no lock is shared."""
    budget(machine, 100, 100)
    context = multiprocessing.get_context("fork")
    for round_ in range(3):
        shutil.rmtree(uno / "spend", ignore_errors=True)
        start, answers = context.Barrier(4), context.Queue()
        processes = [
            context.Process(
                target=_ask,
                args=(n, f"{machine.state}-{n % machines}", f"host{n % machines}", start, answers),
            )
            for n in range(4)
        ]
        for process in processes:
            process.start()
        found = [answers.get(timeout=30) for _ in processes]
        for process in processes:
            process.join(timeout=30)

        granted = found.count("granted")
        # One machine: exactly one. Two that see each other: both may step back, never both pass.
        assert granted == 1 if machines == 1 else granted <= 1, (round_, found)
        if machines == 1:
            assert found.count("BUDGET_REQUIRED") == 3


# The turn of a project (step 1).


def test_a_turn_adds_one_whole_line_to_the_file_of_the_machine(machine: Machine, uno: Path) -> None:
    with project_turn("uno", "spend", writes=True) as turn:
        for month, line in [("202612", b"a\nb\n"), ("202612", b"a"), ("../x", b"a\n")]:
            with pytest.raises(ValueError):
                turn.append(month, line)
        turn.append("202612", b"a\n")

        (file,) = turn.files()

    assert (file.name, file.content) == ("202612-nube.jsonl", b"a\n")


def test_a_turn_that_only_reads_adds_nothing_and_no_other_folder_has_turns(
    machine: Machine, uno: Path
) -> None:
    with project_turn("uno", "spend", writes=False) as turn, pytest.raises(RuntimeError):
        turn.append("202612", b"a\n")
    with pytest.raises(ValueError):
        project_turn("uno", "events", writes=True)


def test_a_budget_changed_by_hand_into_the_future_grants_nothing(uno: Path) -> None:
    path = uno / "project.yaml"
    content = yaml.safe_load(path.read_text())
    content["budgets"][0]["authorized_at"] = "2099-01-01T00:00:00+00:00"
    path.write_text(yaml.safe_dump(content))

    denied("MANIFEST_INVALID", lambda: reserve(1))


# A grant is only as good as its reservation in the ledger (INV-5.3, 5.4).


def _forged(grant: BudgetGrant, **changes: Any) -> BudgetGrant:
    """Past the freeze, as a careless or hostile caller could."""
    for field, value in changes.items():
        object.__setattr__(grant, field, value)
    return grant


def test_a_grant_cannot_be_changed(uno: Path) -> None:
    grant = reserve(1)

    with pytest.raises(dataclasses.FrozenInstanceError):
        grant.amount = Decimal(900000)  # type: ignore[misc]
    assert not hasattr(grant, "__dict__")


@pytest.mark.parametrize(
    "changes",
    [{"amount": Decimal(900000)}, {"provider": "higgsfield"}, {"unit": "usd"}, {"subject_id": "x"}],
)
def test_a_grant_that_differs_from_its_reservation_is_refused(
    uno: Path, changes: dict[str, Any]
) -> None:
    grant = _forged(reserve(1), **changes)

    denied("GRANT_REJECTED", lambda: use(grant))
    denied("GRANT_REJECTED", lambda: settle_grant(grant, 1))
    denied("GRANT_REJECTED", lambda: release_grant(grant))
    assert [line["kind"] for line in lines(uno)] == ["reserved"]


def test_single_use_is_of_the_reservation_not_of_the_object(
    uno: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    grant = reserve(1)
    twin = BudgetGrant(
        grant.reservation_id, "uno", "elevenlabs", "credits", grant.amount, grant.subject_id
    )
    use(grant)
    monkeypatch.setattr(gate, "_CLAIMED", set())  # as another process: only the ledger tells

    error = denied("GRANT_REJECTED", lambda: use(twin))

    assert "pide una concesión nueva" not in error.hint
    assert [line["kind"] for line in lines(uno)] == ["reserved", "used"]


def test_a_grant_without_a_reservation_here_is_refused(
    uno: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unknown = BudgetGrant("spn_" + "9" * 26, "uno", "elevenlabs", "credits", Decimal(1), "v")
    denied("GRANT_REJECTED", lambda: use(unknown))
    grant = reserve(1)
    monkeypatch.setenv("MCC_HOST_ID", "mac")  # the reservation is of the other machine

    denied("GRANT_REJECTED", lambda: use(grant))


@pytest.mark.parametrize("finish", [lambda g: settle_grant(g, 5), release_grant])
def test_a_close_that_fails_never_says_the_provider_was_not_called(
    uno: Path, finish: Callable[[BudgetGrant], object]
) -> None:
    grant = reserve(100)
    use(grant)
    path = uno / "spend" / "202612-nube.jsonl"
    path.write_text("roto\n" + path.read_text().splitlines()[1] + "\n")

    error = denied("GRANT_REJECTED", lambda: finish(grant))

    assert "No se ha llamado" not in error.hint and "concesión nueva" not in error.hint
    assert "Puede que la llamada" in error.hint and "sigue contando" in error.hint


def test_a_close_that_cannot_be_written_keeps_the_same_warning(
    uno: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    grant = reserve(100)
    use(grant)

    def full(ledger: TurnLedger, entry: Entry) -> None:
        raise CommandError("MANIFEST_INVALID", "No se puede escribir.", "Pide otra y repite.")

    monkeypatch.setattr(TurnLedger, "append", full)

    error = denied("MANIFEST_INVALID", lambda: settle_grant(grant, 5))

    assert "Puede que la llamada" in error.hint and "repite" not in error.hint


# A grant expires (INV-5.5).


@pytest.mark.parametrize(
    ("wait", "stands"), [({}, True), ({"seconds": 1}, False), ({"days": 40}, False)]
)
def test_a_grant_is_for_the_day_of_its_reservation(
    machine: Machine, uno: Path, clock: Clock, wait: dict[str, int], stands: bool
) -> None:
    clock.now = datetime(2026, 12, 24, 22, 59, 59, tzinfo=UTC)  # 23:59:59 in Madrid
    grant = reserve(1000)
    clock.forward(**wait)

    if stands:
        use(grant)
        assert lines(uno)[-1]["kind"] == "used"
        return
    error = denied("GRANT_REJECTED", lambda: use(grant))

    assert "liberado" in error.hint
    assert [line["kind"] for line in lines(uno)] == ["reserved", "released"]
    release_grant(grant)  # the same close is not written twice
    assert len(lines(uno)) == 2


@pytest.mark.parametrize(("seconds", "stands"), [(-1, True), (0, False)])
def test_a_grant_does_not_outlive_its_approval(
    machine: Machine, uno: Path, clock: Clock, seconds: int, stands: bool
) -> None:
    budget(machine, 10, 10)
    approve(machine, quoted())
    clock.forward(hours=23, minutes=59)
    grant = reserve(100)
    clock.forward(minutes=1, seconds=seconds)

    if stands:
        use(grant)
        return
    denied("GRANT_REJECTED", lambda: use(grant))
    assert lines(uno)[-1]["kind"] == "released"


# A used reservation is never released, and nothing says it was not sent.


def _next_day(m: Machine, clock: Clock) -> None:
    clock.forward(days=1)


def _approval_runs_out(m: Machine, clock: Clock) -> None:
    clock.forward(minutes=1)  # the same day in Madrid


@pytest.mark.parametrize(
    "happens",
    [lambda m, clock: _pause(m), _next_day, _approval_runs_out],
    ids=["paused", "next day", "approval expired"],
)
def test_a_used_grant_is_not_released_by_what_happens_later(
    machine: Machine, uno: Path, clock: Clock, happens: Callable[[Machine, Clock], None]
) -> None:
    budget(machine, 10, 10)
    approve(machine, quoted())
    clock.forward(hours=23, minutes=59)
    grant = reserve(100)
    use(grant)
    happens(machine, clock)

    error = denied("GRANT_REJECTED", lambda: use(grant))

    assert "Puede que la llamada" in error.hint
    assert [line["kind"] for line in lines(uno)][-2:] == ["reserved", "used"]


@pytest.mark.parametrize(
    ("project", "provider", "unit", "amount"),
    [
        ("uno", "elevenlabs", "credits", 99),
        ("dos", "elevenlabs", "credits", 100),
        ("uno", "higgsfield", "credits", 100),
    ],
)
def test_after_a_use_no_refusal_says_the_provider_was_not_called(
    uno: Path, project: str, provider: str, unit: str, amount: int
) -> None:
    grant = reserve(100)
    use(grant)

    error = denied("GRANT_REJECTED", lambda: use_grant(grant, project, provider, unit, amount))

    assert "Puede que la llamada" in error.hint and "No la repitas" in error.hint
    assert "No se ha llamado" not in error.hint and "concesión nueva" not in error.hint


def test_after_a_use_a_ledger_in_doubt_still_says_not_to_repeat(uno: Path) -> None:
    grant = reserve(100)
    use(grant)
    with (uno / "spend" / "202612-nube.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("roto\n")

    error = denied("GRANT_REJECTED", lambda: use(grant))

    assert "No la repitas" in error.hint


@pytest.mark.parametrize("paused", [False, True])
def test_a_lost_used_line_does_not_revive_the_grant_in_this_process(
    machine: Machine, uno: Path, paused: bool
) -> None:
    grant = reserve(100)
    use(grant)
    path = uno / "spend" / "202612-nube.jsonl"
    path.write_text(path.read_text().splitlines()[0] + "\n")
    if paused:
        _pause(machine)

    error = denied("GRANT_REJECTED", lambda: use(grant))

    assert "No la repitas" in error.hint
    assert [line["kind"] for line in lines(uno)] == ["reserved"]


@pytest.mark.parametrize(
    ("first", "then", "says"),
    [
        (release_grant, lambda g: settle_grant(g, 52), "liberada: no cuenta"),
        (lambda g: settle_grant(g, 5), release_grant, "liquidada: cuenta lo anotado"),
        (lambda g: settle_grant(g, 5), lambda g: settle_grant(g, 6), "liquidada"),
    ],
)
def test_the_hint_of_a_second_close_says_what_the_ledger_counts(
    uno: Path,
    first: Callable[[BudgetGrant], object],
    then: Callable[[BudgetGrant], object],
    says: str,
) -> None:
    grant = reserve(100)
    use(grant)
    first(grant)

    error = denied("GRANT_REJECTED", lambda: then(grant))

    assert says in error.hint and "sigue contando" not in error.hint
    assert "No la repitas" in error.hint


def test_an_approval_recorded_too_late_is_not_one(machine: Machine, uno: Path) -> None:
    """Two machines, or a clock: the command refuses it, and so does reading it."""
    budget(machine, 10, 10)
    quoted_at = "2026-12-23T10:00:00+00:00"
    ledger_file(uno, "202612-mac.jsonl").write_text(
        _quote(OTHER, amount=100, subject_id="vid-1", at=quoted_at)
        + _quote(
            THIRD,
            kind="approved",
            amount=100,
            subject_id="vid-1",
            at="2026-12-24T10:00:00+00:00",
            actor="owner",
            authorized_by="owner",
            source="m",
        ),
        encoding="utf-8",
    )

    assert [q["state"] for q in status(machine)["quotes"]] == ["expired"]
    assert quoted() != QUOTE


# A quote expires too.


@pytest.mark.parametrize(("seconds", "state"), [(-1, "pending"), (0, "expired")])
def test_a_quote_lasts_24_hours(
    machine: Machine, uno: Path, clock: Clock, seconds: int, state: str
) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    clock.forward(hours=24, seconds=seconds)

    assert [q["state"] for q in status(machine)["quotes"]] == [state]
    code, _ = machine.run("budget", "approve", quote_id, "--project", "uno", "--source", "m")
    assert code == (0 if state == "pending" else 5)
    if state == "expired":
        assert quoted() != quote_id


def test_an_old_quote_cannot_be_approved(machine: Machine, uno: Path, clock: Clock) -> None:
    budget(machine, 10, 10)
    quote_id = quoted()
    clock.forward(days=400)

    code, document = machine.run("budget", "approve", quote_id, "--project", "uno", "--source", "m")

    assert (code, document["error"]["code"]) == (5, "INVALID_TRANSITION")


# A cost above what was reserved.


def test_an_overrun_is_recorded_flagged_and_counted(machine: Machine, uno: Path) -> None:
    budget(machine, 150, 15000)
    grant = reserve(100)
    use(grant)

    warnings = settle_grant(grant, 130.5)

    assert [w.code for w in warnings] == ["SPEND_OVERRUN"]
    assert lines(uno)[-1]["amount"] == 130.5
    data = status(machine)
    assert data["warnings"] == ["SPEND_OVERRUN"]
    assert data["items"][0]["overrun"] == 30.5
    denied("BUDGET_REQUIRED", lambda: reserve(20))
    assert settle_grant(reserve(10), 10) == ()


# Midnight, rounding and the second look.


def test_the_second_look_is_at_the_day_of_the_reservation(
    machine: Machine, uno: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    budget(machine, 100, 15000)
    clock.now = datetime(2026, 12, 24, 22, 59, 59, tzinfo=UTC)
    interleaved = _foreign(amount=100, at="2026-12-24T22:59:59+00:00")

    def across_midnight(ledger: TurnLedger, entry: Entry) -> None:
        interleaved(ledger, entry)
        if entry.kind == Kind.RESERVED:
            clock.forward(seconds=1)

    monkeypatch.setattr(TurnLedger, "append", across_midnight)

    denied("BUDGET_REQUIRED", lambda: reserve(100))


def test_a_line_of_a_later_day_than_today_counts_today(
    machine: Machine, uno: Path, clock: Clock
) -> None:
    budget(machine, 100, 15000)
    clock.now = datetime(2026, 12, 24, 22, 59, tzinfo=UTC)
    ledger_file(uno, "202612-mac.jsonl").write_text(
        _line(amount=100, at="2026-12-24T23:01:00+00:00")
    )

    assert figures(machine)["day"] == (0, 100, 0)
    assert denied("BUDGET_REQUIRED", lambda: reserve(1)).details["reason"] == "daily"


def test_an_amount_is_never_rounded_down(uno: Path) -> None:
    reserve(100.0000001)

    assert lines(uno)[-1]["amount"] == 100.000001


def test_a_pause_that_appears_while_reserving_takes_the_reservation_back(
    machine: Machine, uno: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def paused(ledger: TurnLedger, entry: Entry, real=TurnLedger.append) -> None:  # type: ignore[no-untyped-def]
        real(ledger, entry)
        if entry.kind == Kind.RESERVED:
            _stop_store(machine)

    monkeypatch.setattr(TurnLedger, "append", paused)

    denied("SPENDING_BLOCKED", lambda: reserve(100))

    assert [line["kind"] for line in lines(uno)] == ["reserved", "released"]


def test_a_turn_adds_nothing_once_it_is_over(machine: Machine, uno: Path) -> None:
    with project_turn("uno", "spend", writes=True) as turn:
        pass

    with pytest.raises(RuntimeError):
        turn.append("202612", b"a\n")
    assert not (uno / "spend").exists()
