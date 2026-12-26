"""`mcc integrations generate` without `--execute` (E09-REQ-05 and 06): what it would cost and
what is left. Nothing is sent or written, and no credential is looked at."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final, Protocol

from mcc.integrations.application.gate import BLOCK_REASONS, LEDGER_UNREADABLE
from mcc.integrations.application.registry import DeclarationFolders
from mcc.integrations.domain import spend
from mcc.integrations.domain.declaration import Declaration
from mcc.integrations.domain.generation import Estimate, GenerationRequest, price_is_old
from mcc.shared.api import (
    COST_CAP_REQUIRED,
    INTEGRATION_NOT_FOUND,
    INTEGRATION_NOT_RUNNABLE,
    MANIFEST_INVALID,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    WarningInfo,
    has_secret_prefix,
    looks_secret,
    shown,
)

PRICE_STALE: Final = "PRICE_STALE"
MAX_PROMPT: Final = 10_000
MAX_PARAMS: Final = 32
MAX_VALUE: Final = 500


class MediaGenerator(Protocol):
    """The port of a generation service, implemented by its `adapter.py`."""

    def estimate(self, request: GenerationRequest) -> Estimate:
        """Pure: no network and no files."""
        ...


@dataclass(frozen=True)
class PlanOrder:
    project_id: str
    integration_id: str
    capability: str
    model: str
    prompt_file: str
    # Each as `key=value`.
    params: Sequence[str]
    max_cost: float | None


@dataclass(frozen=True)
class Planner:
    folders: DeclarationFolders
    load: Callable[[Declaration], MediaGenerator]
    read_prompt: Callable[[str], str]
    # What is left (None if unknown), and why that amount would not go through now.
    balance: Callable[[str, str, str, Decimal | None], tuple[dict[str, Any] | None, str | None]]
    today: Callable[[], date]

    def plan(self, order: PlanOrder) -> CommandResult:
        declaration = self._declaration(order.integration_id)
        declared = declaration.declared
        cost = declared["cost"]
        if declared["kind"] != "generation" or cost["kind"] != "metered":
            raise _not_runnable("no es un servicio de generación de pago")
        if order.capability not in declared["capabilities"]:
            raise _invalid("capability", "El servicio no declara esa operación.")
        max_cost = None
        if order.max_cost is not None:
            max_cost = spend.as_amount(order.max_cost)
            if max_cost is None or max_cost <= 0:
                raise _invalid("max_cost", "El tope debe ser una cantidad mayor que cero.")
        request = self._request(order)
        estimate = self._estimate(declaration, request)
        amount = estimate.amount
        if cost["estimate"] == "unknown":
            amount = None
        unit = cost["unit"]
        asked = max_cost if amount is None else amount
        balance, reason = self.balance(order.project_id, order.integration_id, unit, asked)
        plan: dict[str, Any] = {
            "estimated": None if amount is None else spend.plain(amount),
            "unit": unit,
            "max_cost": None if max_cost is None else spend.plain(max_cost),
            "priced_on": None,
            "budget": balance,
        }
        warnings: list[WarningInfo] = []
        if balance is None:
            warnings.append(
                WarningInfo(
                    LEDGER_UNREADABLE,
                    "No se puede leer el libro de gasto (ledger_unreadable): el saldo no se "
                    "conoce. Míralo con `mcc budget status`.",
                )
            )
        data = {
            "changed": False,
            "integration": order.integration_id,
            "capability": order.capability,
            "model": order.model,
            "request_sha256": request.fingerprint(),
            "plan": plan,
        }
        if asked is None:
            raise CommandError(
                COST_CAP_REQUIRED,
                f"No se puede estimar lo que cuesta en «{order.integration_id}».",
                "Di lo máximo que puede costar con `--max-cost`; necesitará el sí de Miguel.",
                details={"integration": order.integration_id, "unit": unit},
                data=data,
                text=" ".join(
                    [
                        "Coste desconocido: hace falta `--max-cost`, y ese tope necesita el sí "
                        "de Miguel.",
                        *([f"No se puede pedir ahora: {_why(reason)}."] if reason else []),
                        _left(balance),
                        "No se ha pedido nada.",
                    ]
                ),
            )
        reasons = [] if reason is None else [reason]
        if amount is not None and max_cost is not None and amount > max_cost:
            reasons.append("over_max_cost")
        if amount is not None:
            assert estimate.priced_on is not None  # checked in `_estimate`
            plan["priced_on"] = estimate.priced_on.isoformat()
            if price_is_old(estimate.priced_on, self.today()):
                warnings.append(
                    WarningInfo(
                        PRICE_STALE,
                        f"El precio de «{order.integration_id}» se leyó el "
                        f"{estimate.priced_on.isoformat()}: compruébalo antes de gastar.",
                    )
                )
        plan["fits"] = not reasons
        plan["reason"] = reasons[0] if reasons else None
        plan["reasons"] = reasons
        # A cost nobody can estimate needs a yes even under the cap (E09-REQ-06.1).
        plan["approval_required"] = amount is None or reason in ("no_budget", "daily", "monthly")
        cost_text = (
            f"Coste desconocido, tope {spend.plain(asked)} {unit}."
            if amount is None
            else f"Coste estimado {spend.plain(amount)} {unit} (precio del {plan['priced_on']})."
        )
        fits_text = "Cabe."
        if reasons:
            fits_text = f"No cabe: {'; '.join(_why(r, plan, unit) for r in reasons)}."
        approval_text = (
            "Necesita el sí de Miguel." if plan["approval_required"] else "No necesita aprobación."
        )
        text = f"{cost_text} {fits_text} {approval_text} {_left(balance)} No se ha pedido nada."
        return CommandResult(data=data, text=text, warnings=tuple(warnings))

    def _declaration(self, integration_id: str) -> Declaration:
        for declaration in self.folders.read()[0]:
            if declaration.declared["id"] == integration_id:
                return declaration
        raise CommandError(
            INTEGRATION_NOT_FOUND,
            f"No hay ninguna integración válida «{shown(integration_id)}».",
            "Mira cuáles hay, y por qué se deja fuera alguna, con `mcc integrations list`.",
            details={"integration": shown(integration_id)},
        )

    def _request(self, order: PlanOrder) -> GenerationRequest:
        """INV-2.11: nothing shaped like a credential is sent, and it is not repeated."""
        model = order.model.strip()
        if not model or len(model) > MAX_VALUE or _secret(model):
            raise _invalid("model", "El modelo no sirve.")
        params: dict[str, str] = {}
        if len(order.params) > MAX_PARAMS:
            raise _usage(f"Como mucho {MAX_PARAMS} `--param`.")
        for pair in order.params:
            key, separator, value = pair.partition("=")
            if not separator or not key.strip() or key in params:
                raise _usage("Cada `--param` es `clave=valor`, con cada clave una sola vez.")
            if len(pair) > MAX_VALUE or _secret(pair) or _secret(value):
                raise _invalid("param", "Un parámetro es demasiado largo o lleva una credencial.")
            params[key] = value
        prompt = self.read_prompt(order.prompt_file).strip()
        if not prompt or len(prompt) > MAX_PROMPT or _secret(prompt):
            raise _invalid(
                "prompt",
                f"El texto está vacío, pasa de {MAX_PROMPT} caracteres o lleva una credencial.",
            )
        return GenerationRequest(order.integration_id, order.capability, model, prompt, params)

    def _estimate(self, declaration: Declaration, request: GenerationRequest) -> Estimate:
        generator = self.load(declaration)
        try:
            estimate = generator.estimate(request)
            amount, priced_on = estimate.amount, estimate.priced_on
        except Exception:
            # What it says is not repeated: it could echo the request.
            raise _not_runnable("su adaptador no sabe estimar esta petición") from None
        if amount is None:
            return Estimate(None)
        value = spend.as_amount(amount) if isinstance(amount, Decimal) else None
        if value is None or value <= 0 or type(priced_on) is not date:
            raise _not_runnable("su estimación no es una cantidad con la fecha de su precio")
        # A date still to come would never grow old.
        if priced_on > self.today():
            raise _not_runnable("la fecha de su precio es posterior a hoy")
        return Estimate(value, priced_on)


def _why(reason: str, plan: dict[str, Any] | None = None, unit: str = "") -> str:
    if reason == "over_max_cost":
        assert plan is not None
        return f"pasa del `--max-cost` dado ({plan['max_cost']} {unit})"
    words = {
        "no_budget": "no hay un tope confirmado",
        "daily": "pasa del tope de hoy",
        "monthly": "pasa del tope de este mes",
        "ledger_unreadable": "no se puede leer el libro de gasto",
    } | BLOCK_REASONS
    return words[reason]


def _left(balance: dict[str, Any] | None) -> str:
    if balance is None:
        return "No se sabe cuánto queda: saldo desconocido."
    day, month = balance["day"]["remaining"], balance["month"]["remaining"]
    return f"Para este servicio quedan {day} hoy y {month} este mes."


def _secret(value: str) -> bool:
    return looks_secret(value) or has_secret_prefix(value)


def _not_runnable(why: str) -> CommandError:
    return CommandError(
        INTEGRATION_NOT_RUNNABLE,
        f"Esa integración no se puede usar: {why}.",
        "Revisa su carpeta en `integrations/`.",
    )


def _invalid(field: str, message: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID, message, "Corrige la orden y repítela.", details={"field": field}
    )


def _usage(message: str) -> CommandError:
    return CommandError(USAGE_ERROR, message, "Mira `mcc integrations generate --help`.")
