"""`mcc doctor --integration <id>`: what one service lacks here; the network only if asked."""

from collections.abc import Callable, Sequence
from typing import Final, Protocol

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
# All the probes of one order together.
ONLINE_SECONDS: Final = 60.0


class DeclarationFolder(Protocol):
    def find(self, integration_id: str) -> Declaration | Skipped | None:
        """One declaration; `Skipped` if it cannot be used; None if there is no such folder."""
        ...

    def closed(self) -> str | None:
        """Why no folder at all is read here, if so."""
        ...


class HostProber(Protocol):
    def probe(self, host: str, within: float) -> HostResult:
        """Whether the site answers in `within` seconds. Sends no credential and never raises."""
        ...


def diagnose_integration(
    integration_id: str,
    online: bool,
    folders: DeclarationFolder,
    resolve: Callable[[str], Credential],
    host_role: Callable[[], str],
    prober: HostProber,
    clock: Callable[[], float],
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
    results = (
        _probe(hosts, prober, clock)
        if online
        else dict.fromkeys(hosts, HostResult(HostStatus.NOT_CHECKED))
    )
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
    blocked = [h for h, r in results.items() if r.status is HostStatus.BLOCKED]
    unreachable = [h for h, r in results.items() if r.status is HostStatus.UNREACHABLE]
    not_probed = [h for h, r in results.items() if online and r.status is HostStatus.NOT_CHECKED]
    # The first line never says more than what the probes found.
    problems = [*reasons, *(["no se llega a sus sitios"] if blocked or unreachable else [])]
    if problems:
        headline = "no disponible: " + ", ".join(problems)
    elif not_probed:
        headline = "sin comprobar todos sus sitios"
    else:
        headline = "disponible"
    lines = [f"{declared['id']}: {headline}"]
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
    if blocked or unreachable or not_probed:
        unauthorized = [h for h in unreachable if results[h].reason == "proxy_auth"]
        failed = blocked + unreachable
        raise CommandError(
            HOST_UNREACHABLE,
            f"No se llega a: {', '.join(failed)}."
            if failed
            else f"Sin comprobar: {', '.join(not_probed)}.",
            _hint(blocked, unreachable, unauthorized, not_probed),
            # What the network or the proxy forbids stays so until someone changes it.
            retryable=not blocked and not unauthorized,
            details={"blocked": blocked, "unreachable": unreachable, "not_probed": not_probed},
            data=data,
            text=text,
        )
    return CommandResult(data=data, text=text)


def _probe(
    hosts: Sequence[str], prober: HostProber, clock: Callable[[], float]
) -> dict[str, HostResult]:
    """Each site in turn until the time of the order is spent; none is left out of the answer."""
    end = clock() + ONLINE_SECONDS
    results = {}
    for host in hosts:
        left = end - clock()
        results[host] = (
            prober.probe(host, left) if left > 0 else HostResult(HostStatus.NOT_CHECKED, "deadline")
        )
    return results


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


def _hint(
    blocked: Sequence[str],
    unreachable: Sequence[str],
    unauthorized: Sequence[str],
    not_probed: Sequence[str],
) -> str:
    hints = []
    if blocked:
        hints.append(
            f"Pide a Miguel que permita {_sites(blocked)} en la red del entorno de la nube "
            f"(dominios permitidos: {ALLOWED_HELP})."
        )
    if unauthorized:
        hints.append(
            f"El proxy pide autenticación para {_sites(unauthorized)} (407): revisa las "
            "credenciales del proxy (`HTTPS_PROXY`) o los dominios permitidos del entorno "
            f"({ALLOWED_HELP}). Sin cambiar eso, otro intento dará lo mismo."
        )
    if others := [host for host in unreachable if host not in unauthorized]:
        hints.append(f"Comprueba la red o el proxy hasta {_sites(others)} y repite con `--online`.")
    if not_probed:
        hints.append(
            f"Sin probar {_sites(not_probed)}: las pruebas tienen {ONLINE_SECONDS:.0f} s en total. "
            "Resuelve antes los sitios que no contestan y vuelve a probar."
        )
    return " ".join(hints)


def _sites(hosts: Sequence[str]) -> str:
    return ", ".join(f"`{host}`" for host in hosts)
