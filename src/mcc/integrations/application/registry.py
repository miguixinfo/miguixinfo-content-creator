"""`mcc integrations list`: what the folders declare and what this machine can use."""

from collections.abc import Callable
from typing import Protocol

from mcc.integrations.domain.credentials import Credential, ProxyInjected
from mcc.integrations.domain.declaration import (
    CredentialStatus,
    Declaration,
    Skipped,
    overall_status,
    unavailable_reasons,
)
from mcc.shared.api import CREDENTIAL_MISSING, CommandError, CommandResult, WarningInfo

SKIPPED_WARNING = "INTEGRATION_SKIPPED"


class DeclarationFolders(Protocol):
    def read(self) -> tuple[list[Declaration], list[Skipped]]:
        """Reads declarations only: no code of an integration is loaded."""
        ...


def list_integrations(
    folders: DeclarationFolders,
    resolve: Callable[[str], Credential],
    host_role: Callable[[], str],
) -> CommandResult:
    declarations, skipped = folders.read()
    role = host_role()
    items = []
    lines = []
    for declaration in declarations:
        status = overall_status([_status(ref, resolve) for ref in declaration.required_refs])
        reasons = unavailable_reasons(status, declaration.hosts, role)
        items.append(
            {
                **declaration.declared,
                "available": not reasons,
                "reasons": reasons,
                "credential_status": status.value,
            }
        )
        state = "no disponible: " + ", ".join(reasons) if reasons else "disponible"
        lines.append(f"{declaration.declared['id']}: {state} (credencial: {status.value})")
    warnings = tuple(WarningInfo(SKIPPED_WARNING, f"{s.path}: {s.reason}") for s in skipped)
    lines += [f"Aviso: {warning.message}" for warning in warnings]
    return CommandResult(
        data={"items": items, "next_cursor": None},
        text="\n".join(lines) or "No hay integraciones.",
        warnings=warnings,
    )


def _status(ref: str, resolve: Callable[[str], Credential]) -> CredentialStatus:
    """Only whether it is there: the value is dropped at once (INV-2)."""
    try:
        credential = resolve(ref)
    except CommandError as error:
        if error.code != CREDENTIAL_MISSING:
            raise
        return CredentialStatus.MISSING
    if isinstance(credential, ProxyInjected):
        return CredentialStatus.UNKNOWN
    return CredentialStatus.PRESENT
