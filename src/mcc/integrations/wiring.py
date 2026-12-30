"""Builds the integrations adapters. Only `cli` calls this."""

import os
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import typer

from mcc.integrations.adapters.inbound.commands import budget_app, integrations_app
from mcc.integrations.adapters.outbound.declarations import IntegrationFolders, integration_schema
from mcc.integrations.adapters.outbound.generators import load_generator, read_prompt
from mcc.integrations.adapters.outbound.job_file import job_bytes, job_schema, read_job
from mcc.integrations.adapters.outbound.keychain import read_keychain
from mcc.integrations.adapters.outbound.ledger import project_ledger, spend_schema
from mcc.integrations.adapters.outbound.mcp_review import McpReview, guard_schema, paid_guard
from mcc.integrations.adapters.outbound.paid_http import SendFailed, query, send
from mcc.integrations.adapters.outbound.permit_files import PermitFiles
from mcc.integrations.adapters.outbound.prober import HttpProber
from mcc.integrations.adapters.outbound.review import IntegrationReview
from mcc.integrations.application.credentials import CredentialResolver
from mcc.integrations.application.diagnosis import HostProber, diagnose_integration
from mcc.integrations.application.gate import BudgetGrant, Gate
from mcc.integrations.application.generation import Planner, PlanOrder
from mcc.integrations.application.jobs import JobCodec, Jobs, Refused
from mcc.integrations.application.permits import (
    McpPermits,
    PaidMcp,
    PermitOrder,
    invalid,
    not_found,
)
from mcc.integrations.application.registry import list_integrations
from mcc.integrations.application.validation import validate_integrations
from mcc.integrations.domain import spend
from mcc.integrations.domain.credentials import Credential
from mcc.integrations.domain.declaration import Declaration
from mcc.integrations.domain.generation import Answer, OutboundRequest
from mcc.shared.api import Actor, CommandResult, SchemaDocument, WarningInfo
from mcc.workspace.api import (
    configured_store,
    credentials_mode,
    event_sources,
    generated_folder,
    host_role,
    note_change,
    state_folder,
    store_lock,
)

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    """A ULID: 48 bits of time and 80 random ones."""
    number = (time.time_ns() // 1_000_000 << 80) | int.from_bytes(os.urandom(10))
    return f"{prefix}_" + "".join(_ALPHABET[(number >> s) & 31] for s in range(125, -1, -5))


def _gate() -> Gate:
    return Gate(project_ledger, _now, _new_id, note_change)


def resolve_credential(ref: str) -> Credential:
    return CredentialResolver(os.environ, read_keychain, credentials_mode).resolve(ref)


def reserve_budget(
    project_id: str,
    provider: str,
    unit: str,
    amount: float | Decimal,
    subject_id: str,
    request_id: str,
    approval_required: bool = False,
) -> BudgetGrant:
    return _gate().reserve(
        project_id, provider, unit, amount, subject_id, request_id, approval_required
    )


def spend_balance(project_id: str, provider: str, unit: str) -> dict[str, Any] | None:
    """None when the ledger is in doubt and the balance is unknown (`ledger_unreadable`)."""
    return _gate().balance(project_id, provider, unit)[0]


def _transport() -> httpx.BaseTransport | None:
    """The default one of `httpx`; tests put a fake server here."""
    return None


def send_paid(
    grant: BudgetGrant,
    project_id: str,
    provider: str,
    unit: str,
    amount: float | Decimal,
    request: OutboundRequest,
    domains: Sequence[str],
) -> Answer:
    """Every paid request of an integration goes out through here (INV-5.14)."""

    def use() -> None:
        _gate().use(grant, project_id, provider, unit, amount)

    return send(request, domains, use, _transport())


def _send_job(grant: BudgetGrant, request: OutboundRequest, domains: Sequence[str]) -> Answer:
    try:
        return send_paid(
            grant, grant.project_id, grant.provider, grant.unit, grant.amount, request, domains
        )
    except SendFailed as failure:
        raise Refused(failure.error, sent=failure.sent) from None


def _query(request: OutboundRequest, domains: Sequence[str]) -> Answer:
    try:
        return query(request, domains, _transport())
    except SendFailed as failure:
        raise Refused(failure.error, sent=failure.sent) from None


def _sleep(seconds: float) -> None:
    """Between two queries; tests put their own here."""
    time.sleep(seconds)


def use_grant(
    grant: BudgetGrant, project_id: str, provider: str, unit: str, amount: float | Decimal
) -> None:
    _gate().use(grant, project_id, provider, unit, amount)


def settle_grant(grant: BudgetGrant, cost: float | Decimal | None) -> tuple[WarningInfo, ...]:
    return _gate().settle(grant, cost)


def release_grant(grant: BudgetGrant) -> None:
    _gate().release(grant)


def budget_status(project_id: str) -> CommandResult:
    """The caps of a project and what is spent. Read only."""
    return _gate().status(project_id)


def budget_commands() -> typer.Typer:
    def approve(
        project_id: str, quote_id: str, source: str, actor: Actor, request_id: str, dry_run: bool
    ) -> CommandResult:
        return _gate().approve(project_id, quote_id, source, actor, request_id, dry_run)

    return budget_app(budget_status, approve)


def integration_commands(repository: Callable[[], Path]) -> typer.Typer:
    def list_all() -> CommandResult:
        folders = IntegrationFolders(repository(), configured_store)
        return list_integrations(folders, resolve_credential, host_role)

    def validate() -> CommandResult:
        root = repository()
        return validate_integrations(
            IntegrationReview(root, configured_store), McpReview(root, configured_store)
        )

    def planner() -> Planner:
        root = repository()
        return Planner(
            IntegrationFolders(root, configured_store),
            lambda declaration: load_generator(root, declaration),
            read_prompt,
            _gate().balance,
            lambda: _now().astimezone(spend.MADRID).date(),
        )

    def jobs() -> Jobs:
        return Jobs(
            planner(),
            _gate(),
            lambda project, writes: generated_folder(project, writes=writes),
            JobCodec(job_bytes, read_job),
            lambda project, name, timeout: store_lock(project, name, timeout=timeout),
            resolve_credential,
            _send_job,
            _query,
            note_change,
            event_sources,
            _now,
            _new_id,
            _clock,
            _sleep,
        )

    def generate(order: PlanOrder) -> CommandResult:
        return jobs().generate(order) if order.execute else planner().plan(order)

    def resume(
        project_id: str, job_id: str, wait_s: int, execute: bool, request_id: str
    ) -> CommandResult:
        return jobs().resume(project_id, job_id, wait_s, execute, request_id)

    def list_jobs(project_id: str) -> CommandResult:
        return jobs().jobs(project_id)

    def allow_mcp(order: PermitOrder) -> CommandResult:
        root = repository()
        folders = IntegrationFolders(root, configured_store)

        def declaration(integration_id: str) -> Declaration:
            found = folders.find(integration_id)
            if found is None:
                raise not_found(integration_id)
            if not isinstance(found, Declaration):
                raise invalid(integration_id, found.reason)
            return found

        def paid_mcp(found: Declaration) -> PaidMcp:
            guard = paid_guard(root, found.declared)
            if isinstance(guard, str):
                raise invalid(str(found.declared["id"]), guard)
            assert guard.unit is not None  # a paid one that agrees with its declaration
            return PaidMcp(guard.unit, tuple(guard.free_tools))

        permits = McpPermits(declaration, paid_mcp, _gate(), PermitFiles(state_folder), _now)
        return permits.allow(order)

    return integrations_app(list_all, validate, generate, resume, list_jobs, allow_mcp)


def _prober() -> HostProber:
    """Over the network; tests put a fake here."""
    return HttpProber()


def _clock() -> float:
    """Seconds that only go forward; tests put their own here."""
    return time.monotonic()


def integration_diagnosis(
    repository: Callable[[], Path],
) -> Callable[[str, bool], CommandResult]:
    """`mcc doctor --integration <id> [--online]`."""

    def diagnose(integration_id: str, online: bool) -> CommandResult:
        folders = IntegrationFolders(repository(), configured_store)
        return diagnose_integration(
            integration_id, online, folders, resolve_credential, host_role, _prober(), _clock
        )

    return diagnose


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (spend_schema(), integration_schema(), job_schema(), guard_schema())
