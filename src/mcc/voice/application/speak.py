"""Credential, estimate, grant, call, keep and close, in that order (E04-REQ-03, INV-5)."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from mcc.integrations.api import (
    BudgetGrant,
    Credential,
    ProxyInjected,
    estimate_credits,
    variable_of,
)
from mcc.shared.api import MANIFEST_INVALID, CommandError, WarningInfo
from mcc.voice.application.ports import SpeechSynthesizer, SynthesisFailed
from mcc.voice.domain.speech import (
    CREDENTIAL_REF,
    PROVIDER,
    UNIT,
    Speech,
    SpeechRequest,
    wrong_field,
)

CREDENTIAL_PROXY = "CREDENTIAL_PROXY"
SPEND_ASSUMED = "SPEND_ASSUMED"
SPEND_NOT_SETTLED = "SPEND_NOT_SETTLED"


@dataclass(frozen=True)
class SpeechOrder:
    project_id: str
    # What the voice is for, such as a video.
    subject_id: str
    # The key of this operation: the same one is never charged twice.
    request_id: str
    request: SpeechRequest


@dataclass(frozen=True)
class Spoken:
    speech: Speech
    reserved: Decimal
    reservation_id: str
    warnings: tuple[WarningInfo, ...]


@dataclass(frozen=True)
class Speaker:
    resolve: Callable[[str], Credential]
    reserve: Callable[[str, str, str, Decimal, str, str], BudgetGrant]
    synthesizer: SpeechSynthesizer
    settle: Callable[[BudgetGrant, Decimal | None], tuple[WarningInfo, ...]]
    release: Callable[[BudgetGrant], None]

    def speak(self, order: SpeechOrder, keep: Callable[[Speech], None] | None = None) -> Spoken:
        """`keep` stores what was paid; it runs before anything else can fail."""
        if (field := wrong_field(order.request)) is not None:
            # The value is not repeated: it could be a secret.
            raise CommandError(
                MANIFEST_INVALID,
                f"El valor de `{field}` no sirve para pedir una voz.",
                "Revisa el texto, la voz, el modelo y los ajustes; sin credenciales.",
                details={"field": field},
            )
        # Before reserving: without one nothing is written (INV-2.6).
        credential = self.resolve(CREDENTIAL_REF)
        estimate = Decimal(estimate_credits(order.request.text))
        grant = self.reserve(
            order.project_id, PROVIDER, UNIT, estimate, order.subject_id, order.request_id
        )
        answer = self._call(order, credential, grant)
        if isinstance(answer, SynthesisFailed):
            error = _flagged(answer.error, self._close_failed(grant, answer))
            # Raised out of any `except`, so that no earlier exception goes along.
            raise error
        speech = answer
        unkept: CommandError | None = None
        try:
            if keep is not None:
                keep(speech)
        except CommandError as error:
            unkept = error
        finally:
            warnings = list(self._close(grant, speech.cost))
        if unkept is not None:
            # What closing its cost says goes with why it was not kept.
            raise _flagged(unkept, tuple(warnings))
        if isinstance(credential, ProxyInjected):
            warnings.append(
                WarningInfo(
                    CREDENTIAL_PROXY,
                    f"No hay `{variable_of(credential.ref)}` ni entrada en el llavero: la "
                    "credencial la pone el proxy.",
                )
            )
        return Spoken(speech, grant.amount, grant.reservation_id, tuple(warnings))

    def _call(
        self, order: SpeechOrder, credential: Credential, grant: BudgetGrant
    ) -> Speech | SynthesisFailed:
        try:
            return self.synthesizer.synthesize(order.project_id, order.request, credential, grant)
        except SynthesisFailed as failure:
            return failure

    def _close_failed(
        self, grant: BudgetGrant, failure: SynthesisFailed
    ) -> tuple[WarningInfo, ...]:
        cost = failure.cost
        if failure.charged:
            # No less than what was reserved, and more if the provider says so.
            return self.settle(grant, cost if cost is not None and cost > grant.amount else None)
        if cost:
            return self.settle(grant, cost)
        self.release(grant)
        return ()

    def _close(self, grant: BudgetGrant, cost: Decimal | None) -> tuple[WarningInfo, ...]:
        try:
            warnings = self.settle(grant, cost)
        except CommandError as error:
            # The voice is paid: it is handed over, and the reservation stays counted.
            return (WarningInfo(SPEND_NOT_SETTLED, f"{error.message} {error.hint}"),)
        if cost is None:
            message = (
                f"La respuesta no dice su coste: cuentan los {grant.amount} {grant.unit} "
                "reservados."
            )
            return (*warnings, WarningInfo(SPEND_ASSUMED, message))
        return warnings


def _flagged(error: CommandError, warnings: tuple[WarningInfo, ...]) -> CommandError:
    """A failed envelope carries no warnings of its own: they go in the error."""
    if not warnings:
        return error
    return CommandError(
        error.code,
        error.message,
        " ".join([error.hint, *(warning.message for warning in warnings)]),
        retryable=error.retryable,
        details=error.details | {"warnings": [warning.code for warning in warnings]},
    )
