"""Builds the integrations adapters. Only `cli` calls this."""

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import typer

from mcc.integrations.adapters.inbound.commands import budget_app, integrations_app
from mcc.integrations.adapters.outbound.declarations import IntegrationFolders, integration_schema
from mcc.integrations.adapters.outbound.keychain import read_keychain
from mcc.integrations.adapters.outbound.ledger import project_ledger, spend_schema
from mcc.integrations.adapters.outbound.prober import HttpProber
from mcc.integrations.adapters.outbound.review import IntegrationReview
from mcc.integrations.application.credentials import CredentialResolver
from mcc.integrations.application.diagnosis import HostProber, diagnose_integration
from mcc.integrations.application.gate import BudgetGrant, Gate
from mcc.integrations.application.registry import list_integrations
from mcc.integrations.application.validation import validate_integrations
from mcc.integrations.domain.credentials import Credential
from mcc.shared.api import Actor, CommandResult, SchemaDocument, WarningInfo
from mcc.workspace.api import configured_store, credentials_mode, host_role, note_change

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
) -> BudgetGrant:
    return _gate().reserve(project_id, provider, unit, amount, subject_id, request_id)


def use_grant(
    grant: BudgetGrant, project_id: str, provider: str, unit: str, amount: float | Decimal
) -> None:
    _gate().use(grant, project_id, provider, unit, amount)


def settle_grant(grant: BudgetGrant, cost: float | Decimal | None) -> tuple[WarningInfo, ...]:
    return _gate().settle(grant, cost)


def release_grant(grant: BudgetGrant) -> None:
    _gate().release(grant)


def budget_commands() -> typer.Typer:
    def status(project_id: str) -> CommandResult:
        return _gate().status(project_id)

    def approve(
        project_id: str, quote_id: str, source: str, actor: Actor, request_id: str, dry_run: bool
    ) -> CommandResult:
        return _gate().approve(project_id, quote_id, source, actor, request_id, dry_run)

    return budget_app(status, approve)


def integration_commands(repository: Callable[[], Path]) -> typer.Typer:
    def list_all() -> CommandResult:
        folders = IntegrationFolders(repository(), configured_store)
        return list_integrations(folders, resolve_credential, host_role)

    def validate() -> CommandResult:
        return validate_integrations(IntegrationReview(repository(), configured_store))

    return integrations_app(list_all, validate)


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
    return (spend_schema(), integration_schema())
