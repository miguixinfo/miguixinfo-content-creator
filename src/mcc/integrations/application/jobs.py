"""The paid jobs of a project (E09-REQ-08): asked for once, followed for free.

With `--execute` the order is: the turn of this request on this machine, a job that already
holds it (returned, nothing is paid), credential and request built, `prepared` written,
reservation, `submitting` written with it, grant used, request sent once, outcome written. A
process that dies leaves at most a `prepared` job, which sent nothing, or a `submitting` one,
which is `unknown`: what may have been charged stays counted and is never asked again on its
own.

Following (`resume`, `--wait`) only makes the free query of the port. When the provider says
that the job ended, its reservation is closed, on the machine that opened it, with the cost it
tells; with none, or one that means nothing, with what was reserved.

The ledger is the truth: what was held, sent and closed is read there, by `request_id` (the
job), and never from the figures of `job.json`.
"""

import contextlib
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any, Final, NoReturn

from mcc.integrations.application.gate import (
    LEDGER_UNREADABLE,
    SPEND_ASSUMED,
    BudgetGrant,
    Gate,
    Hold,
    InDoubt,
)
from mcc.integrations.application.generation import (
    MediaGenerator,
    Planner,
    PlanOrder,
    Prepared,
    not_runnable,
    require_wait,
)
from mcc.integrations.domain import spend
from mcc.integrations.domain.credentials import Credential, Secret
from mcc.integrations.domain.generation import Answer, OutboundRequest, Progress
from mcc.integrations.domain.jobs import (
    FINAL,
    FIRST_PAUSE_S,
    LAST_PAUSE_S,
    REFUSED,
    Job,
    JobStatus,
    hides_number,
    is_job_id,
    is_remote_id,
    number_mark,
    subject_of,
)
from mcc.shared.api import (
    ALREADY_EXISTS,
    AUTH_REJECTED,
    COST_CAP_REQUIRED,
    GENERATION_FAILED,
    GENERATION_UNKNOWN,
    INTEGRATION_NOT_RUNNABLE,
    JOB_NOT_FOUND,
    MANIFEST_INVALID,
    PROVIDER_UNAVAILABLE,
    WRITE_LOCKED,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
    shown,
    shown_found,
)
from mcc.workspace.api import ProjectChange, TextStore

JOB_RUNNING: Final = "JOB_RUNNING"
JOB_UNREADABLE: Final = "JOB_UNREADABLE"
REMOTE_ID_HIDDEN: Final = "REMOTE_ID_HIDDEN"
SPEND_NOT_SETTLED: Final = "SPEND_NOT_SETTLED"
JOB_FILE: Final = "job.json"
# Longer than a whole exchange with the provider.
_TURN_WAIT_S: Final = 150.0
# This many characters of a credential in a row are taken for the credential given back.
_ECHO_CHARS: Final = 12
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
    # Both raise `Refused`. `send` uses the grant right before sending; `query` is free.
    send: Callable[[BudgetGrant, OutboundRequest, Sequence[str]], Answer]
    query: Callable[[OutboundRequest, Sequence[str]], Answer]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    # The `source` of every event of a type about a job, as the history of a project has it.
    sources: Callable[[str, str, str], Sequence[str | None]]
    now: Callable[[], datetime]
    new_id: Callable[[str], str]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep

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
        asked = self._sent(order.project_id, job, warnings)
        if order.wait_s == 0:
            return asked
        told = list(warnings)
        try:
            return self._follow(
                order.project_id, job, order.wait_s, order.request_id, told, True, job.remote_id
            )
        except Exception as error:
            if isinstance(error, CommandError) and error.code == GENERATION_FAILED:
                raise
            # It is accepted and paid: no failure of a query may hide its job.
            said = f" {error.message}" if isinstance(error, CommandError) else ""
            # Read again: following may have closed the spend before it failed.
            asked = self._sent(order.project_id, job, told)
            spent = asked.data["job"]["spend"]["state"] == "settled"
            what = (
                "El gasto está cerrado en el libro. No se ha podido actualizar el trabajo."
                if spent
                else "No se ha podido seguir el trabajo."
            )
            how = self._how(order.project_id, job)[1]
            late = WarningInfo(JOB_RUNNING, f"{what}{said} {how} No lo pidas otra vez.")
            return replace(asked, warnings=(*asked.warnings, late))

    def _sent(self, project: str, job: Job, warnings: list[WarningInfo]) -> CommandResult:
        """Paid already: a ledger that cannot be read now must not hide it."""
        try:
            hold = self._hold(project, job)
            money = _money(job, hold)
        except Exception:
            hold = None
            money = (
                f"El proveedor la ha aceptado (número {_said_number(job)}) y puede estar cobrada; "
                "el gasto queda sin confirmar porque el libro no se puede leer."
            )
            unread = WarningInfo(
                LEDGER_UNREADABLE,
                "No se puede leer el libro de gasto: el gasto del trabajo está sin "
                "confirmar. Míralo con `mcc budget status` y no repitas la petición.",
            )
            if unread not in warnings:
                warnings.append(unread)
        order, how = self._how(project, job, "Para seguirlo,")
        text = f"Pedido una vez: trabajo {job.job_id}. {money} {how}"
        return _result(job, hold, True, text, warnings, executed=True, resume=order)

    def resume(
        self, project_id: str, job_id: str, wait_s: int, execute: bool, request_id: str
    ) -> CommandResult:
        """E09-REQ-08.3: asks how a job goes. No paid request is ever sent from here."""
        require_wait(wait_s)
        job, _ = self._load(self.folder(project_id, False), project_id, job_id)
        warnings: list[WarningInfo] = []
        if execute:
            # Before asking anybody: an archived project takes no turn. Whoever is sending
            # this request holds it, so what it left is read once it is done.
            store = self.folder(project_id, True)
            name = f"generation/{project_id}/{job.request_sha256}"
            with self.turn(project_id, name, _TURN_WAIT_S):
                job, _ = self._load(store, project_id, job_id)
                if job.remote_id is None and (freed := self._free(project_id, job, warnings)):
                    return freed
        hold = self._hold(project_id, job)
        if job.remote_id is None:
            if job.status == JobStatus.PREPARED and self.gate.doubts(project_id):
                raise _doubtful(job, hold)
            if job.status == JobStatus.PREPARED and (hold is None or not hold.used):
                text = f"El trabajo {job_id} no llegó a enviarse: no se ha pagado."
                order = None
                if hold is not None and hold.live:
                    order = _resume_order(project_id, job)
                    text += f" {_money(job, hold)} Para liberar la reserva, `{order}`."
                return _result(job, hold, False, text, warnings, resume=order)
            return self._found(project_id, job, warnings, "Nada que preguntar")
        # One that says it ended while its reservation is open is asked about again.
        if job.status in FINAL and (hold is None or hold.closed is not None):
            return self._found(project_id, job, warnings, "El trabajo ya acabó")
        if not execute:
            order, how = self._how(project_id, job, "Para preguntar cómo va,")
            text = f"{_money(job, hold)} {how}"
            return _result(job, hold, False, text, warnings, resume=order)
        return self._follow(project_id, job, wait_s, request_id, warnings, False)

    def jobs(self, project_id: str) -> CommandResult:
        """The jobs of one project, oldest first. Writes nothing and asks nobody."""
        found, warnings = self._all(self.folder(project_id, False))
        holds = self.gate.holds(project_id)
        warnings += self.gate.doubts(project_id)
        items: list[dict[str, Any]] = []
        lines: list[str] = []
        for job in sorted(found, key=lambda job: (job.created_at, job.job_id)):
            hold = _hold(job, holds)
            age = _age(job.created_at, self.now())
            order, how = None, ""
            if _pending(job, hold):
                order, how = self._how(project_id, job)
            view = _view(job, hold)
            warnings += [_hidden(job)] if hides_number(job.remote_id) else []
            items.append(view | {"age_s": age, "resume": order})
            line = f"{job.job_id}: {view['status']}"
            line += "" if age is None else f", hace {_ago(age)}"
            line += f". {_money(job, hold)}"
            lines.append(f"{line} {how}".rstrip())
        text = "\n".join(lines) or "No hay trabajos."
        return CommandResult(data={"jobs": items}, text=text, warnings=tuple(warnings))

    def _free(self, project: str, job: Job, warnings: list[WarningInfo]) -> CommandResult | None:
        """Releases what a run that died before sending still holds. The gate only does it
        with a whole ledger and no `used` line, so that nothing left this machine. Called with
        the turn of its request."""
        hold = self._hold(project, job)
        if job.status != JobStatus.PREPARED or hold is None or hold.closed:
            return None
        if hold.host_id != self.gate.host(project):
            warnings.append(_elsewhere(hold))
            return None
        try:
            self.gate.close(project, hold, None, release=True)
        except InDoubt:
            raise _doubtful(job, hold) from None
        text = (
            f"El trabajo {job.job_id} no llegó a enviarse: no se ha pagado y la reserva se ha "
            "liberado. Si aún lo quieres, repite `generate`."
        )
        return _result(job, self._hold(project, job), True, text, warnings, executed=True)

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
        message, credential = self._build(prepared)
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
        return self._answered(
            order, prepared.generator, credential, grant, store, job, stored, answer
        )

    def _build(self, prepared: Prepared) -> tuple[OutboundRequest, Credential]:
        """Before anything is written: without a credential or a request nothing is held."""
        declared = prepared.declaration.declared["credentials"]
        if not declared:
            raise not_runnable("no declara ninguna credencial")
        generator = prepared.generator
        if not all(callable(getattr(generator, name, None)) for name in ("status", "progress")):
            raise not_runnable("su adaptador no sabe consultar el estado")
        credential = self.resolve(declared[0]["ref"])
        try:
            message = prepared.generator.submit(prepared.request, credential)
            assert isinstance(message, OutboundRequest)
        except Exception:
            raise not_runnable("su adaptador no sabe armar la petición") from None
        return message, credential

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
        credential: Credential,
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
        if remote_id is None or not is_remote_id(remote_id) or _echoes(credential, remote_id):
            self._lost(order, store, job, stored, status=status)
        accepted = replace(job, status=JobStatus.SUBMITTED, remote_id=remote_id)
        mark = number_mark(remote_id)
        try:
            job, _ = self._write(store, accepted, stored)
        except CommandError:
            # The mark still confirms the number, should it be written down by hand. Nothing
            # may take the place of the message below.
            with contextlib.suppress(Exception):
                self._event(
                    order.project_id, accepted, "submitted", "submitting", order.request_id, mark
                )
            # E09-REQ-08.10: paid, and only this message keeps its number.
            raise CommandError(
                GENERATION_UNKNOWN,
                f"El proveedor ha aceptado la petición (número {remote_id}) y está pagada, "
                "pero no se ha podido escribir el trabajo.",
                f"Anota el número {remote_id}: el gasto cuenta y no se repite sola. {_CHECK}",
                details={"job_id": job.job_id, "remote_id": remote_id},
            ) from None
        self._event(order.project_id, job, "submitted", "submitting", order.request_id, mark)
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

    # Following.

    def _follow(
        self,
        project: str,
        job: Job,
        wait_s: int,
        request_id: str,
        warnings: list[WarningInfo],
        changed: bool,
        received: str | None = None,
    ) -> CommandResult:
        """Free queries until the job ends or the wait runs out (E09-REQ-08.9).

        `received` is the number the provider has just given this very run: it needs no
        confirmation from the history, which may not have been written.
        """
        self._require_noted(project, job, received)
        declaration = self.planner.declaration(job.integration)
        generator = self.planner.load(declaration)
        declared = declaration.declared
        assert job.remote_id is not None
        if not declared["credentials"]:
            raise not_runnable("no declara ninguna credencial")
        credential = self.resolve(declared["credentials"][0]["ref"])
        try:
            message = generator.status(job.remote_id, credential)
            assert isinstance(message, OutboundRequest)
        except Exception:
            raise not_runnable("su adaptador no sabe consultar el estado") from None
        ends = self.clock() + wait_s
        pause = FIRST_PAUSE_S
        progress = None
        try:
            while True:
                progress = self._poll(project, job, generator, message, declared["domains"])
                if progress is not None and progress.state != "running":
                    return self._ended(
                        project, job, progress, request_id, warnings, changed, received
                    )
                if self.clock() + pause > ends:
                    break
                self.sleep(pause)
                pause = min(pause * 2, LAST_PAUSE_S)
            said = "sigue en marcha" if progress else "no ha contestado a la consulta"
        except KeyboardInterrupt:
            # It is paid: whoever stops waiting still needs its number.
            said = "sigue pedido y la espera se ha interrumpido"
        order, how = self._how(project, job)
        warnings.append(WarningInfo(JOB_RUNNING, f"El trabajo {said}. {how}"))
        hold = self._hold(project, job)
        text = f"El trabajo {job.job_id} {said}. {_money(job, hold)} {how}"
        return _result(job, hold, changed, text, warnings, executed=True, resume=order)

    def _noted(self, project: str, job: Job) -> bool:
        """Whether the number of `job.json` is the one noted when it was accepted."""
        assert job.remote_id is not None
        noted = set(self.sources(project, "generation.submitted", job.job_id))
        return noted == {number_mark(job.remote_id)}

    def _require_noted(self, project: str, job: Job, received: str | None) -> None:
        """One that looks like a key and was read from disk is only sent back if it is the one
        noted: `job.json` can be edited, and a key put in its place would travel in the query."""
        if job.remote_id == received or not hides_number(job.remote_id):
            return
        if not self._noted(project, job):
            raise CommandError(
                MANIFEST_INVALID,
                f"El número del trabajo «{job.job_id}» parece una clave y el historial no "
                "confirma que sea el que dio el proveedor: no se envía.",
                "Revísalo a mano; lo gastado está en el libro de gasto.",
                details={"job_id": job.job_id},
            )

    def _how(self, project: str, job: Job, lead: str = "Retómalo con") -> tuple[str | None, str]:
        """The order that takes the job up again and the sentence that offers it; no order,
        and what is left to do, when `resume` would refuse to send its number."""
        if hides_number(job.remote_id):
            try:
                noted = self._noted(project, job)
            except Exception:
                noted = False
            if not noted:
                return None, (
                    "No se puede retomar con `resume`: su número parece una clave y el historial "
                    "no confirma que sea el que dio el proveedor. Busca el resultado y su coste "
                    "en la cuenta del proveedor con el número que guarda su `job.json`; lo "
                    "reservado sigue contando."
                )
        order = _resume_order(project, job)
        return order, f"{lead} `{order}`."

    def _poll(
        self,
        project: str,
        job: Job,
        generator: MediaGenerator,
        message: OutboundRequest,
        domains: Sequence[str],
    ) -> Progress | None:
        """None when there is nothing to believe yet: asking again is free."""
        try:
            answer = self.query(message, domains)
        except Refused as refused:
            if refused.error.code == INTEGRATION_NOT_RUNNABLE:
                raise refused.error from None
            return None
        status = answer.status
        if status == 429 or status >= 500:
            return None
        if status in (404, 410):
            # Accepted once and unknown now: it may have been charged all the same.
            raise CommandError(
                GENERATION_UNKNOWN,
                f"El proveedor no conoce el trabajo {job.job_id}.",
                f"{_money(job, self._hold(project, job))} No se libera ni se repite sola. {_CHECK}",
                details={"job_id": job.job_id, "status": status},
            )
        if not 200 <= status < 300:
            said = f"El proveedor ha respondido {status} a la consulta del trabajo {job.job_id}."
            hint = "Consultar no gasta y no cambia nada; no vuelvas a pedirlo."
            details: dict[str, Any] = {"job_id": job.job_id, "status": status}
            if status in (401, 403):
                raise CommandError(AUTH_REJECTED, said, hint, details=details)
            raise CommandError(PROVIDER_UNAVAILABLE, said, hint, retryable=True, details=details)
        try:
            progress = generator.progress(answer)
            if progress.state not in ("running", "succeeded", "failed"):
                return None
        except Exception:
            return None
        return progress

    def _ended(
        self,
        project: str,
        job: Job,
        progress: Progress,
        request_id: str,
        warnings: list[WarningInfo],
        changed: bool,
        received: str | None,
    ) -> CommandResult:
        """Closes the reservation once, and keeps what the provider said."""
        # What means nothing is None: the reserved amount counts, never zero.
        cost = spend.as_amount(progress.cost)
        store = self.folder(project, True)
        with self.turn(project, f"generation/{project}/{job.request_sha256}", _TURN_WAIT_S):
            fresh, stored = self._load(store, project, job.job_id)
            closed = self._settle(project, store, fresh, cost, warnings, received)
            done = fresh
            if closed or fresh.status not in FINAL:
                done = replace(fresh, status=JobStatus(progress.state), cost=_number(cost))
            if done != fresh:
                done, _ = self._write(store, done, stored)
                if done.status != fresh.status:
                    what, before = done.status.value, fresh.status.value
                    self._event(project, done, what, before, request_id)
                changed = True
        hold = self._hold(project, done)
        changed = changed or closed
        if done.status == JobStatus.FAILED:
            warnings += [_hidden(done)] if hides_number(done.remote_id) else []
            said = [_money(done, hold), *(w.message for w in warnings), "No se repite sola."]
            raise CommandError(
                GENERATION_FAILED,
                f"El proveedor da por fallido el trabajo {done.job_id}.",
                " ".join(said),
                details={"job_id": done.job_id, "warnings": [w.code for w in warnings]},
                data={"changed": changed, "job": _view(done, hold)},
            )
        text = f"Trabajo {done.job_id} terminado. {_money(done, hold)}"
        return _result(done, hold, changed, text, warnings, executed=True)

    def _settle(
        self,
        project: str,
        store: TextStore,
        job: Job,
        cost: Decimal | None,
        warnings: list[WarningInfo],
        received: str | None,
    ) -> bool:
        """Whether this run has closed the reservation the ledger links to the job."""
        try:
            hold = self._hold(project, job)
            if hold is None:
                message = (
                    "El libro de gasto no tiene aquí la reserva del trabajo: no se cierra nada. "
                    f"Se cierra con `resume` en la máquina «{shown_found(job.host_id)}», que la "
                    "abrió, y hasta entonces cuenta lo reservado."
                )
                warnings.append(WarningInfo(SPEND_NOT_SETTLED, message))
                return False
            if hold.closed is not None:
                return False
            if hold.host_id != self.gate.host(project):
                warnings.append(_elsewhere(hold))
                return False
            if (why := self._unsure(project, store, job, received)) is not None:
                message = f"{why} Lo reservado sigue contando; revísalo a mano."
                warnings.append(WarningInfo(SPEND_NOT_SETTLED, message))
                return False
            warnings += self.gate.close(project, hold, cost)
        except CommandError as error:
            message = f"{error.message} {error.hint}"
            warnings.append(WarningInfo(SPEND_NOT_SETTLED, message))
            return False
        if cost is None:
            message = (
                "No consta lo que ha costado: cuentan los "
                f"{spend.plain(hold.amount)} {hold.unit} reservados."
            )
            warnings.append(WarningInfo(SPEND_ASSUMED, message))
        return True

    def _unsure(self, project: str, store: TextStore, job: Job, received: str | None) -> str | None:
        """Why what the provider says may not be the cost of this job."""
        assert job.remote_id is not None
        # `job.json` can be edited: the number must be the one noted when it was accepted.
        if job.remote_id != received and not self._noted(project, job):
            return (
                "El historial del proyecto no confirma que ese número del proveedor sea el "
                "que se dio al aceptar el trabajo."
            )
        others, unreadable = self._all(store)
        if unreadable:
            return "Hay trabajos del proyecto que no se pueden leer: puede repetir su número."
        number = (job.integration, job.remote_id)
        if any((j.integration, j.remote_id) == number for j in others if j.job_id != job.job_id):
            return "Otro trabajo del proyecto tiene el mismo número del proveedor."
        return None

    # Reading and writing.

    def _found(
        self,
        project: str,
        job: Job,
        warnings: list[WarningInfo],
        lead: str = "Ya hay un trabajo con esa petición",
    ) -> CommandResult:
        """A job that is already there: nothing is asked for or paid."""
        hold = self._hold(project, job)
        released = hold is not None and not hold.live
        # `submitting` with no number reads as `unknown` (E09-REQ-08.2).
        if job.remote_id is None and not released and job.status != JobStatus.FAILED:
            raise _unknown_error(job, None, _money(replace(job, status=JobStatus.UNKNOWN), hold))
        text = (
            f"{lead}: {job.job_id}, {job.status.value}. "
            f"{_money(job, hold)} No se ha pedido ni pagado nada."
        )
        order = None
        if _pending(job, hold):
            order, how = self._how(project, job, "Para seguirlo,")
            text += f" {how}"
        return _result(job, hold, False, text, warnings, resume=order)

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

    def _load(self, store: TextStore, project: str, job_id: str) -> tuple[Job, bytes]:
        content = store.read(_path(job_id)) if is_job_id(job_id) else None
        if content is None:
            raise CommandError(
                JOB_NOT_FOUND,
                f"No hay ningún trabajo «{shown_found(job_id)}» en «{shown(project)}».",
                "Mira cuáles hay con `mcc integrations jobs`.",
                details={"job_id": shown_found(job_id)},
            )
        try:
            job = self.codec.read(content)
            if job.job_id != job_id:
                raise ValueError("another job")
        except ValueError:
            raise CommandError(
                MANIFEST_INVALID,
                f"El trabajo «{job_id}» no se puede leer.",
                "Revísalo a mano; lo gastado está en el libro de gasto.",
                details={"job_id": job_id},
            ) from None
        return job, content

    def _write(self, store: TextStore, job: Job, previous: bytes | None) -> tuple[Job, bytes]:
        """Whole or not at all, and only over what was read (AD-7)."""
        now = self.now().isoformat(timespec="seconds")
        job = replace(job, revision=job.revision + 1, updated_at=now)
        content = self.codec.write(job)
        store.write(_path(job.job_id), content, previous)
        return job, content

    def _event(
        self,
        project: str,
        job: Job,
        what: str,
        before: str,
        request_id: str,
        source: str | None = None,
    ) -> None:
        """INV-11.15: the fingerprint of the request, never its text."""
        change = ProjectChange(
            f"generation.{what}",
            job.job_id,
            before,
            job.status.value,
            Actor.AGENT,
            request_id,
            reason=f"sha256:{job.request_sha256}",
            source=source,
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
    resume: str | None = None,
) -> CommandResult:
    data: dict[str, Any] = {"changed": changed, "job": _view(job, hold)}
    if hides_number(job.remote_id) and _hidden(job) not in warnings:
        warnings = [*warnings, _hidden(job)]
    if resume is not None:
        data["resume"] = resume
    return CommandResult(data=data, text=text, warnings=tuple(warnings), executed=executed)


def _said_number(job: Job) -> str | None:
    return None if job.remote_id is None else shown(job.remote_id)


def _hidden(job: Job) -> WarningInfo:
    return WarningInfo(
        REMOTE_ID_HIDDEN,
        f"El número del proveedor del trabajo {job.job_id} parece una clave y no se muestra. "
        "Está entero en su `job.json`, que puede quedar fuera de la sincronización: consérvalo "
        "y sigue el trabajo en esta máquina.",
    )


def _echoes(credential: Credential, remote_id: str) -> bool:
    """A provider that gives back the key it was sent, or a long piece of it, gives no number
    to keep (INV-2)."""
    if not isinstance(credential, Secret):
        return False
    value, given = credential.reveal().casefold(), remote_id.casefold()
    size = min(len(value), _ECHO_CHARS)
    return bool(value) and any(
        value[at : at + size] in given for at in range(len(value) - size + 1)
    )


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
    # `submitting` with no number reads as `unknown` (E09-REQ-08.2).
    lost = job.status == JobStatus.SUBMITTING and job.remote_id is None
    document["status"] = JobStatus.UNKNOWN.value if lost else job.status.value
    # An edited file never makes a key be printed.
    for name in ("integration", "capability", "model", "unit", "host_id"):
        document[name] = shown_found(document[name])
    for name in ("reservation_id", "remote_id", "created_at", "updated_at"):
        document[name] = None if document[name] is None else shown(document[name])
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


def _resume_order(project: str, job: Job) -> str:
    return f"mcc integrations resume {job.job_id} --project {project} --execute"


def _pending(job: Job, hold: Hold | None) -> bool:
    """Whether `resume` still has something to ask or to release."""
    if hold is not None and not hold.live:
        return False
    held = hold is not None and hold.closed is None
    if job.remote_id is None:
        unsent = hold is not None and not hold.used and job.status == JobStatus.PREPARED
        return held and unsent
    return held or job.status not in FINAL


def _age(created_at: str, now: datetime) -> int | None:
    try:
        return max(int((now - datetime.fromisoformat(created_at)).total_seconds()), 0)
    except (ValueError, TypeError):
        return None


def _ago(seconds: int) -> str:
    if seconds < 3600:
        return f"{seconds // 60} min"
    return f"{seconds // 3600} h" if seconds < 86400 else f"{seconds // 86400} días"


def _elsewhere(hold: Hold) -> WarningInfo:
    message = (
        f"La reserva la abrió la máquina «{shown_found(hold.host_id)}» y solo ella la cierra: "
        "lo reservado sigue contando. Repite `resume` allí."
    )
    return WarningInfo(SPEND_NOT_SETTLED, message)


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


def _doubtful(job: Job, hold: Hold | None) -> CommandError:
    """A job that looks unsent, with a ledger that does not show it: possibly charged."""
    money = None
    if hold is not None and hold.live:
        amount = f"{spend.plain(hold.counted)} {hold.unit}"
        money = f"Puede que se hayan gastado {amount}: cuentan contra el tope."
    return _unknown_error(job, None, money)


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
