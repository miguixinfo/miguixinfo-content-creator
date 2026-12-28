"""`mcc integrations allow-mcp` (INV-5.18): one call to a paid MCP, paid before it is made.

Nobody tells `mcc` what the call cost, so the whole cap is counted as spent, and only then is
the permit written. Nothing is sent to anyone.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from mcc.integrations.application.gate import Gate
from mcc.integrations.domain import spend
from mcc.integrations.domain.declaration import Declaration
from mcc.integrations.domain.mcp_permit import PERMIT_TTL, is_tool, permit_document, subject_of
from mcc.shared.api import (
    INTEGRATION_INVALID,
    INTEGRATION_NOT_FOUND,
    USAGE_ERROR,
    WORK_DIR_NOT_USABLE,
    CommandError,
    CommandResult,
    shown,
)


@dataclass(frozen=True)
class PermitOrder:
    project_id: str
    integration_id: str
    tool: str
    max_cost: float
    execute: bool
    # The one of this run: one reservation each.
    request_id: str


@dataclass(frozen=True)
class PaidMcp:
    """What the permit needs of an integration, as its `guard.json` says it."""

    unit: str
    free_tools: tuple[str, ...]


class Permits(Protocol):
    def open(self, integration: str, now: datetime) -> Callable[[str, bytes], None]:
        """Ready to add a permit; raises `OSError` if it could not. Old ones are deleted."""
        ...


@dataclass(frozen=True)
class McpPermits:
    # The declaration of an integration that can be used; raises otherwise.
    declaration: Callable[[str], Declaration]
    # Its paid MCP; raises for a `guard.json` that does not serve.
    paid_mcp: Callable[[Declaration], PaidMcp]
    gate: Gate
    permits: Permits
    now: Callable[[], datetime]

    def allow(self, order: PermitOrder) -> CommandResult:
        if not is_tool(order.tool):
            raise _usage("`--tool` es el nombre de la herramienta, sin `mcp__<servidor>__`.")
        amount = spend.as_amount(order.max_cost)
        # Nothing measures the real cost: a symbolic cap would count next to nothing.
        if amount is None or amount < 1:
            raise _usage("`--max-cost` debe ser al menos 1, en la unidad del servicio.")
        declaration = self.declaration(order.integration_id)
        mcp = self.paid_mcp(declaration)
        if order.tool in mcp.free_tools:
            raise invalid(order.integration_id, "esa herramienta es gratuita y no necesita permiso")
        # E09-REQ-06.1: a cost nobody can estimate needs a yes of its own.
        approval = declaration.declared["cost"]["estimate"] == "unknown"
        if not order.execute:
            return self._plan(order, amount, mcp.unit, approval)
        return self._grant(order, amount, mcp.unit, approval)

    def _plan(
        self, order: PermitOrder, amount: Decimal, unit: str, approval: bool
    ) -> CommandResult:
        balance, reason = self.gate.balance(order.project_id, order.integration_id, unit, amount)
        data: dict[str, Any] = {
            "changed": False,
            "integration": order.integration_id,
            "tool": order.tool,
            "plan": {
                "max_cost": spend.plain(amount),
                "unit": unit,
                "budget": balance,
                "fits": reason is None,
                "reason": reason,
                "approval_required": approval or reason in ("no_budget", "daily", "monthly"),
            },
        }
        fits = "Cabe." if reason is None else f"No cabe ({reason})."
        ask = " Hará falta la aprobación de Miguel: su coste no se estima." if approval else ""
        text = (
            f"Permitir una llamada a «{order.tool}» contaría {spend.plain(amount)} {unit} como "
            f"gastados. {fits}{ask} No se ha concedido nada: repítelo con `--execute`."
        )
        return CommandResult(data=data, text=text)

    def _grant(
        self, order: PermitOrder, amount: Decimal, unit: str, approval: bool
    ) -> CommandResult:
        integration, project = order.integration_id, order.project_id
        try:
            add = self.permits.open(integration, self.now())
        except OSError:
            raise _unwritable("No se ha gastado ni permitido nada.") from None
        grant = self.gate.reserve(
            project,
            integration,
            unit,
            amount,
            subject_of(integration, order.tool),
            order.request_id,
            approval,
        )
        self.gate.use(grant, project, integration, unit, amount)
        # The cost is never told: the reserved one counts, and is shown as assumed.
        self.gate.settle(grant, None)
        created = self.now().replace(microsecond=0)
        content = permit_document(integration, order.tool, project, grant.reservation_id, created)
        try:
            add(grant.reservation_id, content)
        except OSError:
            raise _unwritable(
                f"Los {spend.plain(amount)} {unit} ya constan como gastados y no hay permiso: "
                "no lo repitas sin mirar `mcc budget status`."
            ) from None
        expires = (created + PERMIT_TTL).isoformat(timespec="seconds")
        data: dict[str, Any] = {
            "changed": True,
            "integration": integration,
            "tool": order.tool,
            "permit": {
                "permit_id": grant.reservation_id,
                "expires_at": expires,
                "counted": spend.plain(amount),
                "unit": unit,
            },
        }
        text = (
            f"Permitida una llamada a «{order.tool}» de «{integration}» hasta {expires}. "
            f"Cuentan {spend.plain(amount)} {unit} como gastados, se llame o no."
        )
        return CommandResult(data=data, text=text, executed=True)


def not_found(integration_id: str) -> CommandError:
    return CommandError(
        INTEGRATION_NOT_FOUND,
        f"No hay ninguna integración «{shown(integration_id)}».",
        "Mira cuáles hay con `mcc integrations list`.",
        details={"integration": shown(integration_id)},
    )


def invalid(integration_id: str, reason: str) -> CommandError:
    return CommandError(
        INTEGRATION_INVALID,
        f"No se puede permitir un MCP de «{shown(integration_id)}»: {reason}.",
        "Revisa su carpeta con `mcc integrations validate`.",
        details={"path": f"integrations/{shown(integration_id)}", "reason": reason},
    )


def _usage(message: str) -> CommandError:
    return CommandError(USAGE_ERROR, message, "Mira `mcc integrations allow-mcp --help`.")


def _unwritable(said: str) -> CommandError:
    return CommandError(
        WORK_DIR_NOT_USABLE,
        f"No se puede escribir el permiso en MCC_STATE_DIR. {said}",
        "Corrige MCC_STATE_DIR o los permisos de la carpeta.",
        details={"variable": "MCC_STATE_DIR"},
    )
