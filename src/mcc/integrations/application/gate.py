"""No paid call without a grant, and a grant only for what fits (E04-REQ-03, INV-5).

The order is reserve, use, call, settle. A reservation is written before the grant exists, and
the grant is only as good as that line: every step reads it again. A release takes it back: the
one asked for a request the provider never got or refused, or one of the gate itself while no
`used` line exists, so that nothing can have been sent.

The turn only holds back this machine. So after writing a reservation every ledger is read
again and it is taken back if, with the others, it does not fit: of two machines that see each
other's files, at most one keeps its grant. Machines that do not see each other's files yet
each have the whole cap to themselves (SP-13).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, NoReturn

from mcc.integrations.application.ports import Cap, Ledger, Ledgers
from mcc.integrations.domain import spend
from mcc.integrations.domain.spend import Book, Entry, Kind, QuoteState
from mcc.shared.api import (
    ALREADY_EXISTS,
    BUDGET_REQUIRED,
    GRANT_REJECTED,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    QUOTE_NOT_FOUND,
    SPENDING_BLOCKED,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
    shown,
)
from mcc.workspace.api import ProjectChange, is_service_name

LEDGER_UNREADABLE = "LEDGER_UNREADABLE"
SPEND_ASSUMED = "SPEND_ASSUMED"
SPEND_OVERRUN = "SPEND_OVERRUN"
# Only Miguel approves; `--source` refers to the message where he decided.
OWNER = "owner"
BLOCK_REASONS = {
    "store_paused": "El almacén está en pausa (`PAUSE`)",
    "project_paused": "El proyecto está en pausa",
    "project_archived": "El proyecto está archivado",
    "clock": "El reloj de esta máquina no da la zona horaria",
}
# The `job_id` of a generation and the identifier of an order of `mcc`.
_OWN_ID = re.compile(r"gen_[0-9A-HJKMNP-TV-Z]{26}|[0-9a-f]{32}")
_NOT_AGAIN = "No la repitas; revisa el libro de gasto y la cuenta del proveedor."


def _maybe_sent(counted: str = "lo reservado sigue contando") -> str:
    """The hint once a call may be out; `counted` is what the ledger says of its cost."""
    return f"Puede que la llamada al proveedor ya se haya hecho: {counted}. {_NOT_AGAIN}"


_UNCONFIRMED = "no se puede confirmar en el libro que lo reservado sigue contando"
# Reservations this process already used: a `used` line that goes missing gives no second call.
# It is no help to another process, which only has the ledger.
_CLAIMED: set[str] = set()


class InDoubt(Exception):
    """The ledger does not show that nothing was sent: what is reserved stays counted."""


@dataclass(frozen=True, slots=True)
class BudgetGrant:
    """Permission for one paid call, not to be changed or copied.

    What it says is checked against its reservation, and whether it was used is in the ledger.
    """

    reservation_id: str
    project_id: str
    provider: str
    unit: str
    amount: Decimal
    subject_id: str

    def __reduce__(self) -> NoReturn:
        raise TypeError("a budget grant is neither copied nor stored")


@dataclass(frozen=True)
class Hold:
    """A reservation as the ledger tells it: what was held, and what became of it."""

    reservation_id: str
    # The machine that opened it, the only one that closes it.
    host_id: str
    provider: str
    unit: str
    amount: Decimal
    subject_id: str
    request_id: str
    # A `used` line: the request may have left.
    used: bool
    # `settled`, `released`, or None while open.
    closed: str | None
    # What counts against the caps.
    counted: Decimal
    assumed: bool

    @property
    def live(self) -> bool:
        return self.closed != Kind.RELEASED


@dataclass(frozen=True)
class Gate:
    ledgers: Ledgers
    now: Callable[[], datetime]
    # A new identifier with the given prefix.
    new_id: Callable[[str], str]
    # Adds the event of an approval to the history of the project.
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]

    def reserve(
        self,
        project_id: str,
        provider: str,
        unit: str,
        amount: float | Decimal,
        subject_id: str,
        request_id: str,
        approval_required: bool = False,
    ) -> BudgetGrant:
        """Writes the reservation and grants one call, or raises: there is no other answer.

        With `approval_required`, for a cost nobody can estimate, `amount` is its cap and it
        needs an approval of its own even if it fits (E09-REQ-06.1).
        """
        value = spend.as_amount(amount)
        if value is None or value <= 0:
            raise _invalid("amount")
        for field, name in (("provider", provider), ("unit", unit)):
            if not is_service_name(name):
                raise _invalid(field)
        if not spend.is_reference(subject_id):
            raise _invalid("subject_id")
        # One the program makes is known by its form: some look like a key by chance.
        if not (_OWN_ID.fullmatch(request_id) or spend.is_reference(request_id)):
            raise _invalid("request_id")
        with self.ledgers(project_id, True) as ledger:
            _require_open(ledger)
            now = self._now()
            book = _clean(ledger, now)
            _require_new(book, request_id)
            reason: str | None = "cost_unknown"
            if not approval_required:
                reason = _over(ledger, book, provider, unit, value, now)
            quote_id = None
            if reason is not None:
                quote_id = _approved(book, provider, unit, value, subject_id, now)
                if quote_id is None:
                    self._require_budget(
                        ledger, book, project_id, provider, unit, value, subject_id, reason
                    )
            entry = self._entry(
                ledger,
                now,
                provider,
                unit,
                Kind.RESERVED,
                value,
                quote_id=quote_id,
                subject_id=subject_id,
                request_id=request_id,
            )
            ledger.append(entry)
            try:
                book, reason = self._confirm(ledger, entry)
            except CommandError:
                # Nothing was sent: the grant never existed.
                ledger.append(self._follow(ledger, entry, Kind.RELEASED, entry.amount))
                raise
            if reason is not None:
                ledger.append(self._follow(ledger, entry, Kind.RELEASED, entry.amount))
                self._require_budget(
                    ledger, book, project_id, provider, unit, value, subject_id, reason
                )
        return BudgetGrant(entry.entry_id, project_id, provider, unit, value, subject_id)

    def _confirm(self, ledger: Ledger, mine: Entry) -> tuple[Book, str | None]:
        """The reservation read back with what other machines wrote meanwhile.

        Returns why it no longer fits under the cap, if so.
        """
        _require_open(ledger)
        now = self._now()
        book = _clean(ledger, now)
        if mine.entry_id not in book.reservations:
            raise _grant_rejected("la reserva no se lee en el libro")
        assert mine.request_id is not None
        _require_new(book, mine.request_id, mine.entry_id)
        if mine.quote_id is None:
            # The day of the reservation, even if midnight passed since.
            return book, _over(ledger, book, mine.provider, mine.unit, Decimal(0), mine.at)
        if any(e.quote_id == mine.quote_id and e != mine for e in book.live()):
            raise _grant_rejected("la aprobación ya se ha usado")
        return book, None

    def _require_budget(
        self,
        ledger: Ledger,
        book: Book,
        project_id: str,
        provider: str,
        unit: str,
        amount: Decimal,
        subject_id: str,
        reason: str,
    ) -> NoReturn:
        """INV-5.2: refuses with a numbered quote, the same one while nobody answers it."""
        now = self._now()
        asked = (provider, unit, amount, subject_id)
        quote_id = next(
            (
                key
                for key, q in book.quotes.items()
                if (q.provider, q.unit, q.amount, q.subject_id) == asked
                and spend.quote_state(book, key, now) == QuoteState.PENDING
            ),
            None,
        )
        if quote_id is None:
            quote_id = self.new_id("quo")
            entry = self._entry(
                ledger,
                now,
                provider,
                unit,
                Kind.QUOTED,
                amount,
                quote_id=quote_id,
                subject_id=subject_id,
            )
            ledger.append(entry)
        why = {
            "no_budget": "no hay un tope confirmado",
            "daily": "no cabe en el tope de hoy",
            "monthly": "no cabe en el tope de este mes",
            "cost_unknown": "no se puede estimar su coste y ese tope necesita un sí",
        }[reason]
        raise CommandError(
            BUDGET_REQUIRED,
            f"{spend.plain(amount)} {unit} de {provider}: {why}.",
            f"Pídeselo a Miguel: `mcc budget approve {quote_id} --project {project_id} "
            "--source <mensaje>`.",
            details={
                "quote_id": quote_id,
                "estimated": spend.plain(amount),
                "provider": provider,
                "unit": unit,
                "reason": reason,
            },
        )

    def use(
        self,
        grant: BudgetGrant,
        project_id: str,
        provider: str,
        unit: str,
        amount: float | Decimal,
    ) -> None:
        """What is called right before a paid request is sent (INV-5.3, INV-5.4).

        Returns only for a grant of that very project, service and amount, whose reservation in
        the ledger of this machine says the same, is of today, is still approved and was never
        used. The `used` line is on disk before it returns.
        """
        if not isinstance(grant, BudgetGrant):
            raise _grant_rejected("no hay concesión")
        asked = (project_id, provider, unit, spend.as_amount(amount))
        mismatch = asked != (grant.project_id, grant.provider, grant.unit, grant.amount)
        # The ledger of the grant: what it says of its use comes before any other answer.
        with self.ledgers(grant.project_id, True) as ledger:
            now = self._now()
            book = spend.open_book(*ledger.read(), now)
            if grant.reservation_id in book.uses or grant.reservation_id in _CLAIMED:
                raise _grant_spent("ya se ha usado")
            if mismatch:
                raise _grant_rejected("es de otro proyecto, servicio o cantidad")
            _require_clean(book)
            reserved = _reservation(ledger, book, grant)
            if reserved is None:
                raise _grant_rejected("no corresponde a una reserva de esta máquina")
            if reserved.entry_id in book.closes:
                raise _grant_spent("su reserva ya está cerrada")
            # No `used` line: nothing was sent with this grant, so releasing it is safe.
            if (reason := ledger.blocked()) is not None:
                ledger.append(self._follow(ledger, reserved, Kind.RELEASED, reserved.amount))
                raise _blocked(reason)
            if (why := _lapsed(book, reserved, now)) is not None:
                ledger.append(self._follow(ledger, reserved, Kind.RELEASED, reserved.amount))
                raise CommandError(
                    GRANT_REJECTED,
                    f"La concesión de gasto no vale: {why}.",
                    "No se ha llamado al proveedor y la reserva se ha liberado; "
                    "pide una concesión nueva.",
                )
            ledger.append(self._follow(ledger, reserved, Kind.USED, reserved.amount))
            _CLAIMED.add(reserved.entry_id)

    def settle(self, grant: BudgetGrant, cost: float | Decimal | None) -> tuple[WarningInfo, ...]:
        """The real cost; None, or a figure that means nothing, counts the reserved one.

        A cost over the reserved one is recorded whole, and warned about.
        """
        value = spend.as_amount(cost)
        amount = grant.amount if value is None else value
        self._finish(grant, Kind.SETTLED, amount, value is None)
        if amount <= grant.amount:
            return ()
        return (_overrun(amount - grant.amount, grant.provider, grant.unit),)

    def release(self, grant: BudgetGrant) -> None:
        """Only when it is known that the provider did not get the request or refused it."""
        self._finish(grant, Kind.RELEASED, grant.amount, False)

    def host(self, project_id: str) -> str:
        """The name of this machine in the ledger."""
        with self.ledgers(project_id, True) as ledger:
            assert ledger.host_id is not None  # opened to write
            return ledger.host_id

    def holds(self, project_id: str) -> list[Hold]:
        """Every reservation of the project, oldest first. Writes nothing."""
        with self.ledgers(project_id, False) as ledger:
            book = spend.open_book(*ledger.read(), self._now())
        holds = []
        for key, entry in book.reservations.items():
            close = book.closes.get(key)
            counted = entry.amount if close is None else close.amount
            if close is not None and close.kind == Kind.RELEASED:
                counted = Decimal(0)
            holds.append(
                Hold(
                    key,
                    entry.host_id,
                    entry.provider,
                    entry.unit,
                    entry.amount,
                    entry.subject_id or "",
                    entry.request_id or "",
                    key in book.uses,
                    None if close is None else close.kind.value,
                    counted,
                    close is not None and close.assumed,
                )
            )
        return holds

    def close(
        self, project_id: str, hold: Hold, cost: Decimal | None, *, release: bool = False
    ) -> tuple[WarningInfo, ...]:
        """Closes by `reservation_id` what a process that is gone reserved. What was held is
        read from the ledger, never from who asks, and only the machine that reserved closes."""
        grant = BudgetGrant(
            hold.reservation_id,
            project_id,
            hold.provider,
            hold.unit,
            hold.amount,
            hold.subject_id,
        )
        if release:
            self._take_back(grant)
            return ()
        return self.settle(grant, cost)

    def _take_back(self, grant: BudgetGrant) -> None:
        """Releases what another process reserved, only if the ledger, read under its turn,
        is whole and has no `used` line for it: a damaged one may have lost that line."""
        with self.ledgers(grant.project_id, True) as ledger:
            book = spend.open_book(*ledger.read(), self._now())
            if book.problems or grant.reservation_id in book.uses:
                raise InDoubt
            self._finish_in(ledger, book, grant, Kind.RELEASED, grant.amount, False)

    def doubts(self, project_id: str) -> list[WarningInfo]:
        """Why the ledger of the project cannot be trusted; empty if it can. Writes nothing."""
        with self.ledgers(project_id, False) as ledger:
            return _doubts(spend.open_book(*ledger.read(), self._now()))

    def _finish(self, grant: BudgetGrant, kind: Kind, amount: Decimal, assumed: bool) -> None:
        counted = _UNCONFIRMED
        try:
            with self.ledgers(grant.project_id, True) as ledger:
                # Recording what happened does not need a clean ledger.
                book = spend.open_book(*ledger.read(), self._now())
                counted = _counted(book.closes.get(grant.reservation_id))
                self._finish_in(ledger, book, grant, kind, amount, assumed)
        except CommandError as error:
            # Whatever failed, the call may be out: no hint may lead to paying it twice.
            raise CommandError(
                error.code,
                f"No se ha podido cerrar la reserva. {error.message}",
                _maybe_sent(counted),
                details=error.details,
            ) from error

    def _finish_in(
        self,
        ledger: Ledger,
        book: Book,
        grant: BudgetGrant,
        kind: Kind,
        amount: Decimal,
        assumed: bool,
    ) -> None:
        """Writes the close of a reservation of this machine; the same one twice is one."""
        reserved = _reservation(ledger, book, grant)
        if reserved is None:
            raise _grant_rejected("no corresponde a una reserva de esta máquina")
        done = book.closes.get(reserved.entry_id)
        if done is not None:
            if (done.kind, done.amount) != (kind, amount):
                raise _grant_rejected("su reserva ya está cerrada de otra forma")
            return
        ledger.append(self._follow(ledger, reserved, kind, amount, assumed))

    def approve(
        self,
        project_id: str,
        quote_id: str,
        source: str,
        actor: Actor,
        request_id: str,
        dry_run: bool,
    ) -> CommandResult:
        """INV-5.5: one operation of that quote during 24 hours. No cap changes."""
        if not spend.is_source(source):
            raise _invalid("source")
        with self.ledgers(project_id, not dry_run) as ledger:
            if ledger.archived:
                raise _not_approvable("El proyecto está archivado y no admite permisos nuevos.")
            now = self._now()
            book = _clean(ledger, now)
            quote = book.quotes.get(quote_id)
            if quote is None:
                raise CommandError(
                    QUOTE_NOT_FOUND,
                    f"No hay ningún presupuesto «{shown(quote_id)}» en «{shown(project_id)}».",
                    "Consulta los que hay con `mcc budget status`.",
                    details={"quote_id": shown(quote_id), "project_id": shown(project_id)},
                )
            state = spend.quote_state(book, quote_id, now)
            if state == QuoteState.USED:
                raise _not_approvable("Ese presupuesto ya se ha usado.")
            if state == QuoteState.EXPIRED:
                raise _not_approvable("Ese presupuesto ha caducado.")
            approval = book.approvals.get(quote_id)
            changes = approval is None
            if approval is None:
                entry = self._entry(
                    ledger,
                    now,
                    quote.provider,
                    quote.unit,
                    Kind.APPROVED,
                    quote.amount,
                    quote_id=quote_id,
                    subject_id=quote.subject_id,
                    actor=actor.value,
                    authorized_by=OWNER,
                    source=source,
                )
                if not dry_run:
                    ledger.append(entry)
                approval = entry
        warnings: tuple[WarningInfo, ...] = ()
        # Outside the turn: the history takes its own.
        if changes and not dry_run:
            change = ProjectChange(
                "budget.approved",
                quote_id,
                "pending",
                "approved",
                actor,
                request_id,
                source=source,
            )
            warnings = self.note(project_id, change)
        data: dict[str, Any] = {
            "changed": changes and not dry_run,
            "quote": {
                "quote_id": quote_id,
                "provider": quote.provider,
                "unit": quote.unit,
                "amount": spend.plain(quote.amount),
                "subject_id": quote.subject_id,
                "approved_at": _written(approval.at),
                "expires_at": _written(approval.at + spend.APPROVAL_TTL),
                "source": approval.source,
            },
        }
        if dry_run:
            data["plan"] = {"changes": changes}
        if not changes:
            text = f"El presupuesto {quote_id} ya estaba aprobado: no cambia nada."
        elif dry_run:
            text = f"El presupuesto {quote_id} se aprobaría; no se ha escrito nada."
        else:
            text = f"Presupuesto {quote_id} aprobado para una sola operación durante 24 horas."
        return CommandResult(data=data, text=text, warnings=warnings)

    def status(self, project_id: str) -> CommandResult:
        """E04-REQ-03.1. Writes nothing; what cannot be trusted leaves nothing to spend."""
        with self.ledgers(project_id, False) as ledger:
            now = self._now()
            book = spend.open_book(*ledger.read(), now)
            blocked = ledger.blocked()
            budgets = dict(ledger.budgets)
        today = now.astimezone(spend.MADRID).date()
        services = set(budgets) | {(e.provider, e.unit) for e in book.reservations.values()}
        closed = blocked is not None or bool(book.problems)
        items: list[dict[str, Any]] = []
        warnings = _doubts(book)
        lines = []
        for provider, unit in sorted(services):
            used = spend.usage(book, provider, unit, now)
            cap = budgets.get((provider, unit))
            day_left, month_left, periods = _left(used, cap, closed)
            item = {
                "provider": provider,
                "unit": unit,
                **periods,
                "assumed": spend.plain(used.assumed),
                "overrun": spend.plain(used.overrun),
                "stale_reservations": used.stale,
            }
            items.append(item)
            if used.assumed:
                warnings.append(
                    WarningInfo(
                        SPEND_ASSUMED,
                        f"{spend.plain(used.assumed)} {unit} de {provider} de este mes cuentan "
                        "como gastados sin que conste su coste real.",
                    )
                )
            if used.overrun:
                warnings.append(_overrun(used.overrun, provider, unit))
            lines.append(
                f"{provider} ({unit}): quedan {spend.plain(day_left)} hoy y "
                f"{spend.plain(month_left)} este mes."
            )
        quotes = [
            {
                "quote_id": key,
                "provider": q.provider,
                "unit": q.unit,
                "amount": spend.plain(q.amount),
                "subject_id": q.subject_id,
                "state": spend.quote_state(book, key, now).value,
            }
            for key, q in book.quotes.items()
        ]
        data = {
            "date": today.isoformat(),
            "blocked": blocked,
            "items": items,
            "quotes": quotes,
            "problems": [
                {"path": p.path, "line": p.line, "reason": p.reason} for p in book.problems
            ],
        }
        if blocked is not None:
            lines.insert(0, f"{BLOCK_REASONS[blocked]}: no se puede gastar.")
        text = "\n".join(lines) or "No hay topes ni gasto."
        return CommandResult(data=data, text=text, warnings=tuple(warnings))

    def balance(
        self, project_id: str, provider: str, unit: str, amount: Decimal | None = None
    ) -> tuple[dict[str, Any] | None, str | None]:
        """What is left of a service today and this month, and why `amount` would not go
        through now. Writes nothing.

        With a ledger in doubt nothing is known of what was spent: the balance is None, never
        figures that would pass for a real one."""
        with self.ledgers(project_id, False) as ledger:
            now = self._now()
            book = spend.open_book(*ledger.read(), now)
            blocked = ledger.blocked()
            cap = ledger.budgets.get((provider, unit))
        if book.problems:
            return None, blocked or "ledger_unreadable"
        used = spend.usage(book, provider, unit, now)
        periods = _left(used, cap, blocked is not None)[2]
        data = {"provider": provider, "unit": unit, **periods, "blocked": blocked}
        reason = blocked
        if reason is None and amount is not None:
            daily, monthly = (cap.daily, cap.monthly) if cap else (Decimal(0), Decimal(0))
            reason = spend.over_cap(used, daily, monthly, amount)
        return data, reason

    def _now(self) -> datetime:
        now = self.now()
        if now.utcoffset() is None:
            raise _blocked("clock")
        # In UTC, so that 24 hours are 24 hours when the clocks of Madrid change.
        return now.astimezone(UTC).replace(microsecond=0)

    def _entry(
        self,
        ledger: Ledger,
        now: datetime,
        provider: str,
        unit: str,
        kind: Kind,
        amount: Decimal,
        **fields: Any,
    ) -> Entry:
        assert ledger.host_id is not None or kind == Kind.APPROVED  # a dry run writes nothing
        host_id = ledger.host_id or "dry-run"
        return Entry(self.new_id("spn"), now, host_id, provider, unit, kind, amount, **fields)

    def _follow(
        self,
        ledger: Ledger,
        reserved: Entry,
        kind: Kind,
        amount: Decimal,
        assumed: bool = False,
    ) -> Entry:
        """The use or the close of a reservation."""
        return self._entry(
            ledger,
            self._now(),
            reserved.provider,
            reserved.unit,
            kind,
            amount,
            quote_id=reserved.quote_id,
            subject_id=reserved.subject_id,
            request_id=reserved.request_id,
            reservation_id=reserved.entry_id,
            assumed=assumed,
        )


def _doubts(book: Book) -> list[WarningInfo]:
    return [
        WarningInfo(
            LEDGER_UNREADABLE,
            f"«{p.path}»{'' if p.line is None else f', línea {p.line}'}: {p.reason}. "
            "No se concede ningún gasto hasta corregirlo.",
        )
        for p in book.problems
    ]


def _clean(ledger: Ledger, now: datetime) -> Book:
    """INV-5.7: with one line in doubt, nothing is granted."""
    book = spend.open_book(*ledger.read(), now)
    _require_clean(book)
    return book


def _require_clean(book: Book) -> None:
    if book.problems:
        first = book.problems[0]
        raise CommandError(
            MANIFEST_INVALID,
            f"El libro de gasto no es fiable «{first.path}»: {first.reason}. No se gasta.",
            "Corrige el archivo a mano; mcc no lo ha cambiado.",
            details={"path": first.path, "line": first.line},
        )


def _counted(close: Entry | None) -> str:
    """What the cost of a reservation is in the ledger, given its close."""
    if close is None:
        return "lo reservado sigue contando"
    if close.kind == Kind.RELEASED:
        return "la reserva consta como liberada: no cuenta contra los topes"
    return (
        f"la reserva consta como liquidada: cuenta lo anotado ({spend.plain(close.amount)} "
        f"{close.unit})"
    )


def _reservation(ledger: Ledger, book: Book, grant: BudgetGrant) -> Entry | None:
    """The line behind a grant, if it was written by this machine and says the same."""
    entry = book.reservations.get(grant.reservation_id)
    if entry is None or entry.host_id != ledger.host_id:
        return None
    written = (entry.provider, entry.unit, entry.amount, entry.subject_id)
    if written != (grant.provider, grant.unit, grant.amount, grant.subject_id):
        return None
    return entry


def _lapsed(book: Book, reserved: Entry, now: datetime) -> str | None:
    """A grant is for the day of its reservation and no longer than its approval (INV-5.5)."""
    today = now.astimezone(spend.MADRID).date()
    if reserved.at.astimezone(spend.MADRID).date() != today:
        return "su reserva es de otro día"
    if reserved.quote_id is not None:
        approval = book.approvals.get(reserved.quote_id)
        if approval is None or now - approval.at >= spend.APPROVAL_TTL:
            return "la aprobación ha caducado"
    return None


def _overrun(amount: Decimal, provider: str, unit: str) -> WarningInfo:
    return WarningInfo(
        SPEND_OVERRUN,
        f"El coste real de {provider} pasa en {spend.plain(amount)} {unit} de lo reservado; "
        "cuenta entero contra los topes.",
    )


def _require_open(ledger: Ledger) -> None:
    """INV-5.8: no approval overrides it."""
    if (reason := ledger.blocked()) is not None:
        raise _blocked(reason)


def _require_new(book: Book, request_id: str, mine: str | None = None) -> None:
    """One key, one charge: a new attempt only after a release."""
    for entry in book.live():
        if entry.request_id == request_id and entry.entry_id != mine:
            raise CommandError(
                ALREADY_EXISTS,
                "Esa operación ya tiene su gasto reservado o hecho; no se cobra dos veces.",
                "Comprueba su resultado antes de pedir otra.",
                details={"request_id": request_id, "reservation_id": entry.entry_id},
            )


def _over(
    ledger: Ledger,
    book: Book,
    provider: str,
    unit: str,
    amount: Decimal,
    now: datetime,
) -> str | None:
    cap = ledger.budgets.get((provider, unit))
    if cap is None:
        return "no_budget"
    used = spend.usage(book, provider, unit, now)
    return spend.over_cap(used, cap.daily, cap.monthly, amount)


def _approved(
    book: Book,
    provider: str,
    unit: str,
    amount: Decimal,
    subject_id: str,
    now: datetime,
) -> str | None:
    """An approval in time, unused, for this operation and at least this much."""
    for key, quote in book.quotes.items():
        same = (quote.provider, quote.unit, quote.subject_id) == (provider, unit, subject_id)
        fits = same and amount <= quote.amount
        if fits and spend.quote_state(book, key, now) == QuoteState.APPROVED:
            return key
    return None


def _left(
    used: spend.Usage, cap: Cap | None, closed: bool
) -> tuple[Decimal, Decimal, dict[str, dict[str, int | float]]]:
    """What is left today and this month, and both periods; nothing if `closed`."""
    daily, monthly = (cap.daily, cap.monthly) if cap else (Decimal(0), Decimal(0))
    month_left = Decimal(0) if closed else max(monthly - used.month.used, Decimal(0))
    day_left = Decimal(0) if closed else max(daily - used.day.used, Decimal(0))
    day_left = min(day_left, month_left)
    periods = {
        "day": _period(used.day, daily, day_left),
        "month": _period(used.month, monthly, month_left),
    }
    return day_left, month_left, periods


def _period(period: spend.Period, cap: Decimal, left: Decimal) -> dict[str, int | float]:
    return {
        "cap": spend.plain(cap),
        "spent": spend.plain(period.spent),
        "reserved": spend.plain(period.reserved),
        "remaining": spend.plain(left),
    }


def _written(at: datetime) -> str:
    return at.astimezone(UTC).isoformat(timespec="seconds")


def _blocked(reason: str) -> CommandError:
    return CommandError(
        SPENDING_BLOCKED,
        f"{BLOCK_REASONS[reason]}: no se gasta, tampoco con una aprobación.",
        "Quita la pausa o usa un proyecto activo.",
        details={"reason": reason},
    )


def _grant_rejected(why: str) -> CommandError:
    return CommandError(
        GRANT_REJECTED,
        f"La concesión de gasto no vale: {why}.",
        "No se ha llamado al proveedor; pide una concesión nueva.",
    )


def _grant_spent(why: str) -> CommandError:
    """The grant already went its way, so a call may have been made with it."""
    hint = f"Puede que la llamada al proveedor ya se haya hecho. {_NOT_AGAIN}"
    return CommandError(GRANT_REJECTED, f"La concesión de gasto no vale: {why}.", hint)


def _not_approvable(message: str) -> CommandError:
    return CommandError(
        INVALID_TRANSITION,
        message,
        "Repite la operación: si no cabe, dará un presupuesto nuevo.",
    )


def _invalid(field: str) -> CommandError:
    """The value is never repeated: it could be a secret."""
    return CommandError(
        MANIFEST_INVALID,
        f"El valor de `{field}` no sirve para el libro de gasto.",
        "Usa nombres sin credenciales y cantidades mayores que cero.",
        details={"field": field},
    )
