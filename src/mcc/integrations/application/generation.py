"""`mcc integrations generate` without `--execute` (E09-REQ-05 and 06): what it would cost and
what is left. Nothing is sent or written, and no credential is looked at. With it, see `jobs`."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final, Protocol

from mcc.integrations.application.gate import BLOCK_REASONS, LEDGER_UNREADABLE
from mcc.integrations.application.registry import DeclarationFolders
from mcc.integrations.domain import spend
from mcc.integrations.domain.credentials import Credential
from mcc.integrations.domain.declaration import Declaration
from mcc.integrations.domain.generation import (
    Answer,
    Estimate,
    GenerationRequest,
    OutboundRequest,
    Progress,
    price_is_old,
)
from mcc.integrations.domain.jobs import DEFAULT_WAIT_S, MAX_WAIT_S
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
    """The port of a generation service, implemented by its `adapter.py`.

    Every method is pure: it builds a request or understands an answer, and the core sends.
    """

    def estimate(self, request: GenerationRequest) -> Estimate:
        """Pure: no network and no files."""
        ...

    def submit(self, request: GenerationRequest, credential: Credential) -> OutboundRequest:
        """The paid request; the core sends it once, against a grant."""
        ...

    def submitted(self, answer: Answer) -> str:
        """The number the provider gave an accepted request; raises if it gave none."""
        ...

    def charged(self, answer: Answer) -> Decimal | None:
        """What a refusal says it cost all the same; None if it says nothing."""
        ...

    def status(self, remote_id: str, credential: Credential) -> OutboundRequest:
        """The free query of an accepted job: a `GET` with no body. The number of the
        provider is data: encode it."""
        ...

    def progress(self, answer: Answer) -> Progress:
        """What the answer to that query says; raises for one it does not understand."""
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
    execute: bool = False
    again: bool = False
    # Seconds to follow the job after asking for it.
    wait_s: int = DEFAULT_WAIT_S
    # The one of this run, for the history of the project.
    request_id: str = ""


@dataclass(frozen=True)
class Prepared:
    """An order that makes sense, before anything is looked at of the money."""

    declaration: Declaration
    generator: MediaGenerator
    request: GenerationRequest
    # None when nobody can tell before asking.
    estimated: Decimal | None
    priced_on: date | None
    max_cost: Decimal | None
    unit: str

    @property
    def amount(self) -> Decimal | None:
        """What is reserved: the cap when one is given, and never less than the estimate."""
        given = [v for v in (self.estimated, self.max_cost) if v is not None]
        return max(given) if given else None

    @property
    def over_max_cost(self) -> bool:
        over = self.estimated is not None and self.max_cost is not None
        return over and self.estimated > self.max_cost  # type: ignore[operator]


@dataclass(frozen=True)
class Planner:
    folders: DeclarationFolders
    load: Callable[[Declaration], MediaGenerator]
    read_prompt: Callable[[str], str]
    # What is left (None if unknown), and why that amount would not go through now.
    balance: Callable[[str, str, str, Decimal | None], tuple[dict[str, Any] | None, str | None]]
    today: Callable[[], date]

    def prepare(self, order: PlanOrder) -> Prepared:
        require_wait(order.wait_s)  # the same with and without `--execute`
        declaration = self.declaration(order.integration_id)
        declared = declaration.declared
        cost = declared["cost"]
        if declared["kind"] != "generation" or cost["kind"] != "metered":
            raise not_runnable("no es un servicio de generación de pago")
        if order.capability not in declared["capabilities"]:
            raise _invalid("capability", "El servicio no declara esa operación.")
        max_cost = None
        if order.max_cost is not None:
            max_cost = spend.as_amount(order.max_cost)
            if max_cost is None or max_cost <= 0:
                raise _invalid("max_cost", "El tope debe ser una cantidad mayor que cero.")
        request = self._request(order)
        generator = self.load(declaration)
        estimate = self._estimate(generator, request)
        amount = None if cost["estimate"] == "unknown" else estimate.amount
        return Prepared(
            declaration, generator, request, amount, estimate.priced_on, max_cost, cost["unit"]
        )

    def plan(self, order: PlanOrder) -> CommandResult:
        prepared = self.prepare(order)
        request, max_cost, unit = prepared.request, prepared.max_cost, prepared.unit
        amount, asked = prepared.estimated, prepared.amount
        balance, reason = self.balance(order.project_id, order.integration_id, unit, asked)
        plan: dict[str, Any] = {
            "estimated": None if amount is None else spend.plain(amount),
            "unit": unit,
            "max_cost": None if max_cost is None else spend.plain(max_cost),
            "reserve": None if asked is None else spend.plain(asked),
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
        if prepared.over_max_cost:
            reasons.append("over_max_cost")
        if amount is not None:
            assert prepared.priced_on is not None  # checked in `_estimate`
            plan["priced_on"] = prepared.priced_on.isoformat()
        warnings += self.price_warnings(prepared)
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
        if amount is not None and asked != amount:
            cost_text += f" Se reservaría el tope, {spend.plain(asked)} {unit}."
        fits_text = "Cabe."
        if reasons:
            fits_text = f"No cabe: {'; '.join(_why(r, plan, unit) for r in reasons)}."
        approval_text = (
            "Necesita el sí de Miguel." if plan["approval_required"] else "No necesita aprobación."
        )
        text = f"{cost_text} {fits_text} {approval_text} {_left(balance)} No se ha pedido nada."
        return CommandResult(data=data, text=text, warnings=tuple(warnings))

    def price_warnings(self, prepared: Prepared) -> list[WarningInfo]:
        """E09-REQ-05.3, for the plan and for the order that pays."""
        priced_on = prepared.priced_on
        if prepared.estimated is None or priced_on is None:
            return []
        if not price_is_old(priced_on, self.today()):
            return []
        message = (
            f"El precio de «{prepared.request.integration}» se leyó el "
            f"{priced_on.isoformat()}: compruébalo antes de gastar."
        )
        return [WarningInfo(PRICE_STALE, message)]

    def declaration(self, integration_id: str) -> Declaration:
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

    def _estimate(self, generator: MediaGenerator, request: GenerationRequest) -> Estimate:
        try:
            estimate = generator.estimate(request)
            amount, priced_on = estimate.amount, estimate.priced_on
        except Exception:
            # What it says is not repeated: it could echo the request.
            raise not_runnable("su adaptador no sabe estimar esta petición") from None
        if amount is None:
            return Estimate(None)
        value = spend.as_amount(amount) if isinstance(amount, Decimal) else None
        if value is None or value <= 0 or type(priced_on) is not date:
            raise not_runnable("su estimación no es una cantidad con la fecha de su precio")
        # A date still to come would never grow old.
        if priced_on > self.today():
            raise not_runnable("la fecha de su precio es posterior a hoy")
        return Estimate(value, priced_on)


def require_wait(seconds: int) -> None:
    if not 0 <= seconds <= MAX_WAIT_S:
        raise CommandError(
            USAGE_ERROR,
            f"`--wait` va de 0 a {MAX_WAIT_S} segundos.",
            "Para esperar más, repite `resume`.",
        )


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


def not_runnable(why: str) -> CommandError:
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
