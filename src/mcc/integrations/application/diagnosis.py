"""`mcc doctor --integration <id>`: what one service lacks here; the network only if asked."""

from collections.abc import Callable, Sequence
from typing import Protocol

from mcc.integrations.application.registry import credential_status
from mcc.integrations.domain.credentials import Credential
from mcc.integrations.domain.declaration import (
    Declaration,
    Skipped,
    overall_status,
    unavailable_reasons,
)
from mcc.integrations.domain.reachability import HostResult, HostStatus
from mcc.shared.api import (
    HOST_UNREACHABLE,
    INTEGRATION_INVALID,
    INTEGRATION_NOT_FOUND,
    CommandError,
    CommandResult,
)

ALLOWED_HELP = "https://code.claude.com/docs/en/cloud-environments#allow-specific-domains"


class DeclarationFolder(Protocol):
    def find(self, integration_id: str) -> Declaration | Skipped | None:
        """One declaration; `Skipped` if it cannot be used; None if there is no such folder."""
        ...

    def closed(self) -> str | None:
        """Why no folder at all is read here, if so."""
        ...


class HostProber(Protocol):
    def probe(self, host: str) -> HostResult:
        """Whether the site answers. Sends no credential and never raises."""
        ...


def diagnose_integration(
    integration_id: str,
    online: bool,
    folders: DeclarationFolder,
    resolve: Callable[[str], Credential],
    host_role: Callable[[], str],
    prober: HostProber,
) -> CommandResult:
    declaration = _declaration(integration_id, folders)
    declared = declaration.declared
    credentials = [
        {
            "ref": c["ref"],
            "required": c["required"],
            "status": credential_status(c["ref"], resolve),
        }
        for c in declared["credentials"]
    ]
    status = overall_status([c["status"] for c in credentials if c["required"]])
    reasons = unavailable_reasons(status, declaration.hosts, host_role())
    # A site in both lists is asked once, as the one of the calls.
    uses = dict.fromkeys(declared["download_domains"], "download")
    uses.update(dict.fromkeys(declared["domains"], "api"))
    hosts = list(dict.fromkeys([*declared["domains"], *declared["download_domains"]]))
    unchecked = HostResult(HostStatus.NOT_CHECKED)
    results = {host: prober.probe(host) if online else unchecked for host in hosts}
    data = {
        "integration": declared["id"],
        "online": online,
        "available": not reasons,
        "reasons": reasons,
        "credential_status": status.value,
        "credentials": [{**c, "status": c["status"].value} for c in credentials],
        "domains": [
            {
                "host": host,
                "use": uses[host],
                "status": result.status.value,
                "reason": result.reason,
            }
            for host, result in results.items()
        ],
    }
    lines = [
        f"{declared['id']}: "
        + ("no disponible: " + ", ".join(reasons) if reasons else "disponible")
    ]
    lines += [
        f"  credencial {c['ref']}{'' if c['required'] else ' (opcional)'}: {c['status'].value}"
        for c in credentials
    ]
    for host, result in results.items():
        why = f" ({result.reason})" if result.reason else ""
        lines.append(f"  {host}: {result.status.value}{why}")
    if not online:
        lines.append("Sin `--online` no se toca la red.")
    text = "\n".join(lines)
    blocked = [h for h, r in results.items() if r.status is HostStatus.BLOCKED]
    unreachable = [h for h, r in results.items() if r.status is HostStatus.UNREACHABLE]
    if blocked or unreachable:
        raise CommandError(
            HOST_UNREACHABLE,
            f"No se llega a: {', '.join(blocked + unreachable)}.",
            _hint(blocked, unreachable),
            # What the network forbids stays so until someone changes it.
            retryable=not blocked,
            details={"blocked": blocked, "unreachable": unreachable},
            data=data,
            text=text,
        )
    return CommandResult(data=data, text=text)


def _declaration(integration_id: str, folders: DeclarationFolder) -> Declaration:
    # What was typed is never repeated: it could be a key.
    found = folders.find(integration_id)
    if isinstance(found, Declaration):
        return found
    if isinstance(found, Skipped):
        raise CommandError(
            INTEGRATION_INVALID,
            f"La integración de `{found.path}` no es válida.",
            "Corrige lo que se dice y compruébala con `mcc integrations list`.",
            details={"path": found.path, "reason": found.reason},
        )
    reason = folders.closed()
    raise CommandError(
        INTEGRATION_NOT_FOUND,
        "No existe esa integración.",
        "Mira las que hay con `mcc integrations list`.",
        details={"reason": reason} if reason else None,
    )


def _hint(blocked: Sequence[str], unreachable: Sequence[str]) -> str:
    hints = []
    if blocked:
        sites = ", ".join(f"`{host}`" for host in blocked)
        hints.append(
            f"Pide a Miguel que permita {sites} en la red del entorno de la nube "
            f"(dominios permitidos: {ALLOWED_HELP})."
        )
    if unreachable:
        sites = ", ".join(f"`{host}`" for host in unreachable)
        hints.append(f"Comprueba la red o el proxy hasta {sites} y repite con `--online`.")
    return " ".join(hints)
