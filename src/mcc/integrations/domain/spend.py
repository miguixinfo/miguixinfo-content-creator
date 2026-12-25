"""The spend of a project: what its ledger says and whether one more cost fits (AD-11).

Pure rules over the lines already read. Every doubt is a problem, and a ledger with a
problem grants nothing (INV-5).
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum
from typing import Final
from zoneinfo import ZoneInfo

from mcc.shared.domain.secrets import has_secret_prefix, looks_secret

SCHEMA_VERSION: Final = 1
# The day and the month of a cost are Miguel's, as the date of the videos.
MADRID: Final = ZoneInfo("Europe/Madrid")
# Far above any real call; past it a figure is a mistake.
MAX_AMOUNT: Final = 1_000_000_000
STEP: Final = Decimal("0.000001")
CLOCK_SKEW: Final = timedelta(minutes=5)
APPROVAL_TTL: Final = timedelta(hours=24)
# A quote nobody approved in this time is no longer what Miguel was asked about.
QUOTE_TTL: Final = timedelta(hours=24)
# A reservation with no close after this long counts as spent.
STALE_AFTER: Final = timedelta(hours=24)
REFERENCE_PATTERN: Final = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$"
SOURCE_LENGTH: Final = 500


class Kind(StrEnum):
    QUOTED = "quoted"
    APPROVED = "approved"
    RESERVED = "reserved"
    # The grant was spent: the call may be on its way. A reservation has one at most.
    USED = "used"
    SETTLED = "settled"
    RELEASED = "released"


CLOSES: Final = (Kind.SETTLED, Kind.RELEASED)


@dataclass(frozen=True)
class Entry:
    """One line of the ledger."""

    entry_id: str
    # With its offset; written in UTC.
    at: datetime
    host_id: str
    provider: str
    unit: str
    kind: Kind
    amount: Decimal
    quote_id: str | None = None
    subject_id: str | None = None
    # The key of the caller: the same one is never charged twice.
    request_id: str | None = None
    # In a use or a close, the `entry_id` of its reservation.
    reservation_id: str | None = None
    # A close whose cost nobody told: the reserved amount counts.
    assumed: bool = False
    actor: str | None = None
    authorized_by: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class Problem:
    path: str
    line: int | None
    reason: str


@dataclass(frozen=True)
class Located:
    path: str
    line: int
    entry: Entry


@dataclass(frozen=True)
class Book:
    """The lines of every machine, told apart by what they are."""

    reservations: Mapping[str, Entry]
    uses: Mapping[str, Entry]
    closes: Mapping[str, Entry]
    quotes: Mapping[str, Entry]
    approvals: Mapping[str, Entry]
    problems: tuple[Problem, ...]

    def live(self) -> list[Entry]:
        """The reservations that were not released, oldest first."""
        return [
            entry
            for key, entry in self.reservations.items()
            if (close := self.closes.get(key)) is None or close.kind != Kind.RELEASED
        ]


def open_book(located: Iterable[Located], problems: Iterable[Problem], now: datetime) -> Book:
    found = list(problems)
    ordered = sorted(located, key=lambda item: (item.entry.at, item.entry.entry_id))
    reservations: dict[str, Entry] = {}
    uses: dict[str, Entry] = {}
    closes: dict[str, Entry] = {}
    quotes: dict[str, Entry] = {}
    approvals: dict[str, Entry] = {}
    seen: set[str] = set()

    def wrong(item: Located, reason: str) -> None:
        found.append(Problem(item.path, item.line, reason))

    later: list[Located] = []
    used_at: dict[str, Located] = {}
    for item in ordered:
        entry = item.entry
        if entry.entry_id in seen:
            wrong(item, "`entry_id` repetido")
            continue
        seen.add(entry.entry_id)
        if entry.at - now > CLOCK_SKEW:
            # It counts too, but either that clock or this one is wrong.
            wrong(item, "fecha futura: revisa el reloj")
        if entry.kind == Kind.RESERVED:
            reservations[entry.entry_id] = entry
        elif entry.kind == Kind.QUOTED:
            assert entry.quote_id is not None
            if entry.quote_id in quotes:
                wrong(item, "`quote_id` repetido")
            quotes[entry.quote_id] = entry
        else:
            later.append(item)
    for item in later:
        entry = item.entry
        if entry.kind == Kind.USED:
            key = entry.reservation_id or ""
            reserved = reservations.get(key)
            if reserved is None or (_service(reserved), reserved.amount) != (
                _service(entry),
                entry.amount,
            ):
                wrong(item, "usa una reserva que no está en el libro")
            elif key in uses:
                wrong(item, "la reserva ya estaba usada")
            else:
                uses[key] = entry
                used_at[key] = item
        elif entry.kind in CLOSES:
            key = entry.reservation_id or ""
            reserved = reservations.get(key)
            if reserved is None or _service(reserved) != _service(entry):
                wrong(item, "cierra una reserva que no está en el libro")
            elif not _closed_by_its_host(item, reserved):
                wrong(item, "cierra una reserva de otra máquina")
            elif key in closes:
                wrong(item, "la reserva ya estaba cerrada")
            else:
                closes[key] = entry
        else:
            key = entry.quote_id or ""
            quote = quotes.get(key)
            if quote is None or (_service(quote), quote.amount) != (_service(entry), entry.amount):
                wrong(item, "aprueba un presupuesto que no está en el libro")
            else:
                # Two machines may both record it; the first one counts.
                approvals.setdefault(key, entry)
    for key, item in used_at.items():
        close = closes.get(key)
        if close is not None and close.kind == Kind.RELEASED and item.entry.at > close.at:
            wrong(item, "usa una reserva ya liberada")
    return Book(reservations, uses, closes, quotes, approvals, tuple(found))


def _closed_by_its_host(item: Located, reserved: Entry) -> bool:
    """Only who opened a reservation settles or releases it: the line says that machine and
    is in its file, so another machine's ledger never frees this one's cap."""
    name = item.path.rsplit("/", 1)[-1]
    return item.entry.host_id == reserved.host_id and name.split("-", 1)[-1] == (
        f"{reserved.host_id}.jsonl"
    )


def _service(entry: Entry) -> tuple[str, str]:
    return entry.provider, entry.unit


@dataclass(frozen=True)
class Period:
    spent: Decimal = Decimal(0)
    reserved: Decimal = Decimal(0)

    @property
    def used(self) -> Decimal:
        return self.spent + self.reserved

    def add(self, amount: Decimal, is_spent: bool) -> "Period":
        if is_spent:
            return Period(self.spent + amount, self.reserved)
        return Period(self.spent, self.reserved + amount)


@dataclass(frozen=True)
class Usage:
    day: Period = Period()
    month: Period = Period()
    # Of the month: what counts because nobody told the real cost.
    assumed: Decimal = Decimal(0)
    stale: int = 0
    # Of the month: what the real costs went over what was reserved.
    overrun: Decimal = Decimal(0)


def usage(book: Book, provider: str, unit: str, now: datetime) -> Usage:
    """A cost belongs to the day it was reserved. A later day than today counts as today."""
    today = now.astimezone(MADRID).date()
    day, month = Period(), Period()
    assumed, overrun, stale = Decimal(0), Decimal(0), 0
    for entry in book.live():
        if _service(entry) != (provider, unit):
            continue
        reserved_on = entry.at.astimezone(MADRID).date()
        if (reserved_on.year, reserved_on.month) < (today.year, today.month):
            continue
        close = book.closes.get(entry.entry_id)
        old = close is None and now - entry.at >= STALE_AFTER
        amount = entry.amount if close is None else close.amount
        is_spent = close is not None or old
        month = month.add(amount, is_spent)
        if reserved_on >= today:
            day = day.add(amount, is_spent)
        stale += old
        overrun += max(amount - entry.amount, Decimal(0))
        if old or (close is not None and close.assumed):
            assumed += amount
    return Usage(day, month, assumed, stale, overrun)


def over_cap(used: Usage, daily: Decimal, monthly: Decimal, amount: Decimal) -> str | None:
    """Why `amount` more does not fit; reaching a cap exactly fits."""
    if daily <= 0 or monthly <= 0:
        return "no_budget"
    if used.day.used + amount > daily:
        return "daily"
    if used.month.used + amount > monthly:
        return "monthly"
    return None


class QuoteState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EXPIRED = "expired"
    USED = "used"


def quote_state(book: Book, quote_id: str, now: datetime) -> QuoteState:
    """A quote waits 24 hours for an approval, which allows one operation during 24 hours.

    An operation that was released was not made.
    """
    if any(entry.quote_id == quote_id for entry in book.live()):
        return QuoteState.USED
    quoted_at = book.quotes[quote_id].at
    approval = book.approvals.get(quote_id)
    if approval is None:
        return QuoteState.PENDING if now - quoted_at < QUOTE_TTL else QuoteState.EXPIRED
    if approval.at - quoted_at >= QUOTE_TTL:
        return QuoteState.EXPIRED
    in_time = now - approval.at < APPROVAL_TTL
    return QuoteState.APPROVED if in_time else QuoteState.EXPIRED


def estimate_credits(text: str) -> int:
    """One credit per character, by excess: what needs two UTF-16 units counts twice."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def as_amount(value: object) -> Decimal | None:
    """A figure the ledger takes: a finite number from 0 up to the maximum; else None."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return None
    number = Decimal(str(value))
    if not number.is_finite() or not 0 <= number <= MAX_AMOUNT:
        return None
    # Never rounded down: a cost is not made smaller.
    return number.quantize(STEP, rounding=ROUND_CEILING)


def plain(amount: Decimal) -> int | float:
    """`1000` rather than `1000.0`."""
    return int(amount) if amount == amount.to_integral_value() else float(amount)


def is_reference(value: str) -> bool:
    """A name for an operation or a subject, that is not a credential."""
    return (
        re.fullmatch(REFERENCE_PATTERN, value) is not None
        and not has_secret_prefix(value)
        and not looks_secret(value)
    )


def is_source(value: str) -> bool:
    return (
        bool(value.strip())
        and len(value) <= SOURCE_LENGTH
        and not any("\ud800" <= char <= "\udfff" for char in value)
        and not looks_secret(value)
    )
