"""The paid jobs of a project (E09-REQ-08): asked for once.

With `--execute` the order is: the turn of this request on this machine, a job that already
holds it (returned, nothing is paid), credential and request built, `prepared` written,
reservation, `submitting` written with it, grant used, request sent once, outcome written. A
process that dies leaves at most a `prepared` job, which sent nothing, or a `submitting` one,
which is `unknown`: what may have been charged stays counted and is never asked again on its
own.

The ledger is the truth: what was held and sent is read there, by `request_id` (the job), and
never from the figures of `job.json`.
"""

import contextlib
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any, Final, NoReturn

from mcc.integrations.application.gate import LEDGER_UNREADABLE, BudgetGrant, Gate, Hold
from mcc.integrations.application.generation import (
    MediaGenerator,
    Planner,
    PlanOrder,
    Prepared,
    not_runnable,
)
from mcc.integrations.domain import spend
from mcc.integrations.domain.credentials import Credential
from mcc.integrations.domain.generation import Answer, OutboundRequest
from mcc.integrations.domain.jobs import (
    REFUSED,
    Job,
    JobStatus,
    is_job_id,
    is_remote_id,
    subject_of,
)
from mcc.shared.api import (
    ALREADY_EXISTS,
    AUTH_REJECTED,
    COST_CAP_REQUIRED,
    GENERATION_FAILED,
    GENERATION_UNKNOWN,
    PROVIDER_UNAVAILABLE,
    WRITE_LOCKED,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import ProjectChange, TextStore

JOB_UNREADABLE: Final = "JOB_UNREADABLE"
JOB_FILE: Final = "job.json"
# Longer than a whole exchange with the provider.
_TURN_WAIT_S: Final = 150.0
_CHECK = "Mira la cuenta del proveedor antes de nada; repetirla exige `--again` y otra reserva."


class Refused(Exception):
    """A request that could not be sent or queried; `sent` as in the one way out."""

    def __init__(self, error: CommandError, *, sent: bool) -> None:
        super().__init__(error.message)
        self.error = error
        self.sent = sent


@dataclass(frozen=True)
class JobCodec:
    write: Callable[[Job], bytes]
    read: Callable[[bytes], Job]


@dataclass(frozen=True)
class Jobs:
    planner: Planner
    gate: Gate
    # `library/generated/` of a project; the last value says whether it will be written.
    folder: Callable[[str, bool], TextStore]
    codec: JobCodec
    # One turn of this machine for a name, asked in the name of a project.
    turn: Callable[[str, str, float], AbstractContextManager[None]]
    resolve: Callable[[str], Credential]
    # Raises `Refused`; it uses the grant right before sending.
    send: Callable[[BudgetGrant, OutboundRequest, Sequence[str]], Answer]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    now: Callable[[], datetime]
    new_id: Callable[[str], str]

    # Orders.

    def generate(self, order: PlanOrder) -> CommandResult:
        prepared = self.planner.prepare(order)
        fingerprint = prepared.request.fingerprint()
        name = f"generation/{order.project_id}/{fingerprint}"
        warnings = self.planner.price_warnings(prepared)
        waited = False
        with contextlib.ExitStack() as turn:
            # Only a turn that is taken means that another order has this very request in
            # hand; a lock met while asking is an error like any other.
            try:
                turn.enter_context(self.turn(order.project_id, name, 0))
            except CommandError as error:
                if error.code != WRITE_LOCKED:
                    raise
                waited = True
                turn.enter_context(self.turn(order.project_id, name, _TURN_WAIT_S))
            job, sent = self._ask(order, prepared, waited, warnings)
        if not sent:
            # What the other order left is returned.
            return self._found(order.project_id, job, warnings)
        return self._sent(order.project_id, job, warnings)

    def _sent(self, project: str, job: Job, warnings: list[WarningInfo]) -> CommandResult:
        """Paid already: a ledger that cannot be read now must not hide it."""
        try:
            hold = self._hold(project, job)
            money = _money(job, hold)
        except Exception:
            hold = None
            money = (
                f"El proveedor la ha aceptado (número {job.remote_id}) y puede estar cobrada; "
                "el gasto queda sin confirmar porque el libro no se puede leer."
            )
            warnings.append(
                WarningInfo(
                    LEDGER_UNREADABLE,
                    "No se puede leer el libro de gasto: el gasto del trabajo está sin "
                    "confirmar. Míralo con `mcc budget status` y no repitas la petición.",
                )
            )
        text = f"Pedido una vez: trabajo {job.job_id}. {money}"
        return _result(job, hold, True, text, warnings, executed=True)

    # Asking.

    def _ask(
        self,
        order: PlanOrder,
        prepared: Prepared,
        waited: bool,
        warnings: list[WarningInfo],
    ) -> tuple[Job, bool]:
        """The job of the order, and whether this run has just sent it."""
        project = order.project_id
        store = self.folder(project, True)
        fingerprint = prepared.request.fingerprint()
        found, unreadable = self._all(store)
        warnings += unreadable
        same = [job for job in found if job.request_sha256 == fingerprint]
        holds = self.gate.holds(project)
        wanted = order.again and not waited
        if not wanted and (holder := _holder(fingerprint, same, holds)) is not None:
            return holder, False
        if prepared.amount is None:
            self.planner.plan(order)  # raises `COST_CAP_REQUIRED`
        if prepared.over_max_cost:
            raise CommandError(
                COST_CAP_REQUIRED,
                "El coste estimado pasa del `--max-cost` dado: no se pide.",
                "Sube el tope o cambia la petición.",
            )
        message = self._build(prepared)
        job, stored = self._prepare(store, project, prepared, same, holds)
        amount = prepared.amount
        assert amount is not None
        grant = self.gate.reserve(
            project,
            job.integration,
            job.unit,
            amount,
            subject_of(fingerprint),
            job.job_id,
            approval_required=prepared.estimated is None,
        )
        job = replace(job, status=JobStatus.SUBMITTING, reservation_id=grant.reservation_id)
        try:
            job, stored = self._write(store, job, stored)
        except CommandError:
            self.gate.release(grant)
            raise
        domains = prepared.declaration.declared["domains"]
        try:
            answer = self.send(grant, message, domains)
        except Refused as refused:
            if refused.sent:
                self._lost(order, store, job, stored)
            self._rejected(order, grant, store, job, stored, refused.error, None)
        except CommandError as error:
            # The gate did not let it go: nothing was sent.
            self._rejected(order, grant, store, job, stored, error, None)
        return self._answered(order, prepared.generator, grant, store, job, stored, answer)

    def _build(self, prepared: Prepared) -> OutboundRequest:
        """Before anything is written: without a credential or a request nothing is held."""
        declared = prepared.declaration.declared["credentials"]
        if not declared:
            raise not_runnable("no declara ninguna credencial")
        credential = self.resolve(declared[0]["ref"])
        try:
            message = prepared.generator.submit(prepared.request, credential)
            assert isinstance(message, OutboundRequest)
        except Exception:
            raise not_runnable("su adaptador no sabe armar la petición") from None
        return message

    def _prepare(
        self,
        store: TextStore,
        project: str,
        prepared: Prepared,
        same: list[Job],
        holds: list[Hold],
    ) -> tuple[Job, bytes]:
        """A `prepared` job of the same request is taken up again: it sent nothing."""
        request = prepared.request
        amount = prepared.amount
        assert amount is not None
        now = self.now().isoformat(timespec="seconds")
        job = None
        previous: bytes | None = None
        for old in same:
            hold = _hold(old, holds)
            # One whose run died holding money is left as it is: it keeps counting.
            if old.status == JobStatus.PREPARED and (hold is None or not hold.live):
                job, previous = old, store.read(_path(old.job_id))
                break
        figures: dict[str, Any] = {
            "unit": prepared.unit,
            "estimated": _number(prepared.estimated),
            "max_cost": _number(prepared.max_cost),
            "reserved": spend.plain(amount),
        }
        if job is None:
            job = Job(
                job_id=self.new_id("gen"),
                revision=0,
                integration=request.integration,
                capability=request.capability,
                model=request.model,
                prompt=request.prompt,
                params=dict(request.params),
                request_sha256=request.fingerprint(),
                status=JobStatus.PREPARED,
                cost=None,
                reservation_id=None,
                remote_id=None,
                host_id=self.gate.host(project),
                created_at=now,
                updated_at=now,
                **figures,
            )
        else:
            job = replace(job, host_id=self.gate.host(project), **figures)
        return self._write(store, job, previous)

    def _answered(
        self,
        order: PlanOrder,
        generator: MediaGenerator,
        grant: BudgetGrant,
        store: TextStore,
        job: Job,
        stored: bytes,
        answer: Answer,
    ) -> tuple[Job, bool]:
        status = answer.status
        if status in REFUSED:
            try:
                cost = generator.charged(answer)
                charged = None if cost is None else spend.as_amount(cost)
                # Only None says that nothing was charged.
                if cost is not None and charged is None:
                    raise ValueError("a cost that means nothing")
            except Exception:
                self._lost(order, store, job, stored, status=status)
            self._rejected(order, grant, store, job, stored, _refusal(status, charged), charged)
        remote_id: str | None = None
        if 200 <= status < 300:
            try:
                remote_id = generator.submitted(answer)
            except Exception:
                remote_id = None
        if remote_id is None or not is_remote_id(remote_id):
            self._lost(order, store, job, stored, status=status)
        accepted = replace(job, status=JobStatus.SUBMITTED, remote_id=remote_id)
        try:
            job, _ = self._write(store, accepted, stored)
        except CommandError:
            # E09-REQ-08.10: paid, and only this message keeps its number.
            raise CommandError(
                GENERATION_UNKNOWN,
                f"El proveedor ha aceptado la petición (número {remote_id}) y está pagada, "
                "pero no se ha podido escribir el trabajo.",
                f"Anota el número {remote_id}: el gasto cuenta y no se repite sola. {_CHECK}",
                details={"job_id": job.job_id, "remote_id": remote_id},
            ) from None
        self._event(order.project_id, job, "submitted", "submitting", order.request_id)
        return job, True

    def _lost(
        self,
        order: PlanOrder,
        store: TextStore,
        job: Job,
        stored: bytes,
        status: int | None = None,
    ) -> NoReturn:
        """It may have arrived: the reservation stays open, so that it counts."""
        lost = replace(job, status=JobStatus.UNKNOWN)
        # If it cannot be written, `submitting` on disk reads the same.
        with contextlib.suppress(CommandError):
            self._write(store, lost, stored)
        self._event(order.project_id, lost, "unknown", "submitting", order.request_id)
        raise _unknown_error(lost, status)

    def _rejected(
        self,
        order: PlanOrder,
        grant: BudgetGrant,
        store: TextStore,
        job: Job,
        stored: bytes,
        error: CommandError,
        charged: Decimal | None,
    ) -> NoReturn:
        """The provider did not get it or refused it (E09-REQ-08.6)."""
        project = order.project_id
        note = ""
        freed = not charged
        hold = self._hold(project, job)
        # The gate releases by itself some it does not let go.
        if hold is not None and hold.closed is None:
            try:
                if charged:
                    self.gate.settle(grant, charged)
                else:
                    self.gate.release(grant)
            except CommandError as unclosed:
                note = f" {unclosed.message} {unclosed.hint}"
                freed = False
        failed = replace(job, status=JobStatus.FAILED, cost=_number(charged))
        try:
            self._write(store, failed, stored)
        except CommandError as unwritten:
            note += f" No se ha podido anotar en el trabajo: {unwritten.message}"
        self._event(project, failed, "failed", "submitting", order.request_id)
        spent = (
            f"Cuentan {spend.plain(charged)} {job.unit} que el proveedor dice haber cobrado."
            if charged
            else "No se ha cobrado nada."
        )
        if freed:
            spent += " La reserva se ha liberado."
        raise CommandError(
            error.code,
            error.message,
            f"{spent}{note}",
            retryable=error.retryable and not charged and not note,
            details=error.details | {"job_id": job.job_id},
        )

    # Reading and writing.

    def _found(self, project: str, job: Job, warnings: list[WarningInfo]) -> CommandResult:
        """A job that is already there: nothing is asked for or paid."""
        hold = self._hold(project, job)
        released = hold is not None and not hold.live
        # `submitting` with no number reads as `unknown` (E09-REQ-08.2).
        if job.remote_id is None and not released and job.status != JobStatus.FAILED:
            raise _unknown_error(job, None, _money(replace(job, status=JobStatus.UNKNOWN), hold))
        text = (
            f"Ya hay un trabajo con esa petición: {job.job_id}, {job.status.value}. "
            f"{_money(job, hold)} No se ha pedido ni pagado nada."
        )
        return _result(job, hold, False, text, warnings)

    def _hold(self, project: str, job: Job) -> Hold | None:
        return _hold(job, self.gate.holds(project))

    def _all(self, store: TextStore) -> tuple[list[Job], list[WarningInfo]]:
        """Oldest first. What cannot be read is said; the ledger still holds what it cost."""
        found: list[Job] = []
        warnings: list[WarningInfo] = []
        for job_id in store.others(""):
            if not is_job_id(job_id):
                continue
            try:
                content = store.read(_path(job_id))
                if content is None:
                    continue
                job = self.codec.read(content)
                if job.job_id != job_id:
                    raise ValueError("another job")
                found.append(job)
            except (CommandError, ValueError):
                message = f"El trabajo «{job_id}» no se puede leer: revísalo a mano."
                warnings.append(WarningInfo(JOB_UNREADABLE, message))
        return found, warnings

    def _write(self, store: TextStore, job: Job, previous: bytes | None) -> tuple[Job, bytes]:
        """Whole or not at all, and only over what was read (AD-7)."""
        now = self.now().isoformat(timespec="seconds")
        job = replace(job, revision=job.revision + 1, updated_at=now)
        content = self.codec.write(job)
        store.write(_path(job.job_id), content, previous)
        return job, content

    def _event(self, project: str, job: Job, what: str, before: str, request_id: str) -> None:
        """INV-11.15: the fingerprint of the request, never its text."""
        change = ProjectChange(
            f"generation.{what}",
            job.job_id,
            before,
            job.status.value,
            Actor.AGENT,
            request_id,
            reason=f"sha256:{job.request_sha256}",
        )
        # The job and the ledger rule; a lost line never changes what was paid.
        with contextlib.suppress(CommandError):
            self.note(project, change)


def _result(
    job: Job,
    hold: Hold | None,
    changed: bool,
    text: str,
    warnings: Sequence[WarningInfo],
    *,
    executed: bool = False,
) -> CommandResult:
    data = {"changed": changed, "job": _view(job, hold)}
    return CommandResult(data=data, text=text, warnings=tuple(warnings), executed=executed)


def _path(job_id: str) -> str:
    return f"{job_id}/{JOB_FILE}"


def _hold(job: Job, holds: list[Hold]) -> Hold | None:
    """The reservation of a job according to the ledger: its live one, else the last."""
    mine = [
        hold
        for hold in holds
        if (hold.request_id, hold.provider, hold.subject_id)
        == (job.job_id, job.integration, subject_of(job.request_sha256))
    ]
    return next((hold for hold in mine if hold.live), mine[-1] if mine else None)


def _holder(fingerprint: str, same: list[Job], holds: list[Hold]) -> Job | None:
    """The job that stands for this request, so that it is not paid again (E09-REQ-08.4).

    A `prepared` one sent nothing and one whose reservation was released was not charged:
    neither stands. The ledger is asked too, so that an edited or lost job changes nothing.
    """
    by_id = {job.job_id: job for job in same}
    for job in reversed(same):
        hold = _hold(job, holds)
        if hold is None:
            if job.status != JobStatus.PREPARED:
                return job
        elif hold.live and (hold.used or job.status != JobStatus.PREPARED):
            return job
    for hold in reversed(holds):
        paid = hold.subject_id == subject_of(fingerprint) and hold.live and hold.used
        if paid and hold.request_id not in by_id:
            raise CommandError(
                ALREADY_EXISTS,
                "El libro de gasto tiene esta petición pagada o quizá pagada y su trabajo "
                "no se lee.",
                _CHECK,
                details={"job_id": hold.request_id},
            )
    return None


def _view(job: Job, hold: Hold | None) -> dict[str, Any]:
    """The job without the text of its request, and what the ledger says it cost."""
    document = asdict(replace(job, params={}))
    del document["prompt"], document["params"], document["revision"]
    document["status"] = job.status.value
    document["spend"] = {
        "state": "none" if job.status == JobStatus.PREPARED else "unconfirmed",
        "counted": None,
        "assumed": False,
        "unit": job.unit,
    }
    if hold is not None:
        document["spend"] = {
            "state": hold.closed or "open",
            "counted": spend.plain(hold.counted),
            "assumed": hold.assumed,
            "unit": hold.unit,
        }
    return document


def _money(job: Job, hold: Hold | None) -> str:
    """What was spent or may have been, in plain words."""
    if hold is None:
        if job.status == JobStatus.PREPARED:
            return "No se ha gastado nada."
        return "El libro de gasto de esta máquina no tiene su reserva: puede haberse cobrado."
    amount = f"{spend.plain(hold.counted)} {hold.unit}"
    if hold.closed == "released":
        return "No se ha gastado nada: la reserva se liberó."
    if hold.closed == "settled":
        if hold.assumed:
            return f"Cuentan como gastados {amount}: no consta el coste real."
        return f"Gastados {amount}."
    if job.status in (JobStatus.UNKNOWN, JobStatus.SUBMITTING):
        return f"Puede que se hayan gastado {amount}: cuentan contra el tope."
    return f"Reservados {amount}, aún sin cerrar: cuentan contra el tope."


def _unknown_error(job: Job, status: int | None, money: str | None = None) -> CommandError:
    said = money or (
        f"Puede que se hayan gastado {job.reserved} {job.unit}: cuentan contra el tope."
    )
    details: dict[str, Any] = {"job_id": job.job_id}
    if status is not None:
        details["status"] = status
    return CommandError(
        GENERATION_UNKNOWN,
        f"No se sabe si el proveedor recibió la petición del trabajo {job.job_id}.",
        f"{said} No se repite sola. {_CHECK}",
        details=details,
    )


def _refusal(status: int, charged: Decimal | None) -> CommandError:
    """Only the status is repeated, never what the provider says."""
    message = f"El proveedor ha respondido {status} y no hace el trabajo."
    details: dict[str, Any] = {"status": status}
    if status in (401, 403):
        return CommandError(AUTH_REJECTED, message, "", details=details)
    if status == 429:
        return CommandError(
            PROVIDER_UNAVAILABLE, message, "", retryable=not charged, details=details
        )
    return CommandError(GENERATION_FAILED, message, "", details=details)


def _number(value: Decimal | None) -> float | None:
    return None if value is None else spend.plain(value)
