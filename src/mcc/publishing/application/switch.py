"""`mcc publish enable` and `disable`: who publishes the account (story 5.10, part c).

Only Miguel decides to switch one on, and the order says where he did. To switch it off nothing
is asked nor checked (INV-8.4).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from mcc.publishing.application.sent import SentPublication
from mcc.publishing.domain.publication import RELIEF_READY, text_problem
from mcc.shared.api import (
    AUTHORIZATION_REQUIRED,
    PUBLICATION_UNKNOWN,
    RELIEF_REQUIRED,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import (
    PUBLISHING_DISABLED,
    PUBLISHING_ENABLED,
    AccountPublishing,
    SwitchOrder,
)

# How long a check of the relief holds (INV-7.12).
RELIEF_LIFE: Final = timedelta(minutes=60)
# How far ahead the clock of the machine that made it may be.
SLACK: Final = timedelta(minutes=5)
_OFF: Final = "mcc publish disable"


@dataclass(frozen=True)
class EnableOrder:
    account_id: str
    source: str | None
    actor: Actor
    request_id: str
    execute: bool


@dataclass(frozen=True)
class Switching:
    account: Callable[[str], AccountPublishing]
    # Whether a standing authorization of the account is in force.
    authorized: Callable[[str], bool]
    # When the last event of those types about the account was.
    last: Callable[..., datetime | None]
    sent: Callable[[str], tuple[SentPublication, ...]]
    # Whether the account has publications of the old system.
    relieved: Callable[[str], bool]
    turn: Callable[
        [SwitchOrder, Callable[[AccountPublishing], None] | None],
        tuple[bool, tuple[WarningInfo, ...]],
    ]
    now: Callable[[], datetime]

    def enable(self, order: EnableOrder) -> CommandResult:
        source = (order.source or "").strip()
        if not source or text_problem(source):
            raise CommandError(
                USAGE_ERROR,
                "Falta en `--source` el mensaje en el que Miguel lo decide, o no se puede guardar.",
                "Nadie más puede decidirlo. Indica la referencia a su mensaje.",
            )
        account = self.account(order.account_id)
        if not order.execute:
            found = [] if account.enabled else self._impediments(order.account_id, account)
            return _planned(order.account_id, account.enabled, found)

        def check(held: AccountPublishing) -> None:
            if found := self._impediments(order.account_id, held):
                codes = [code for code, _ in found]
                first = found[0][1]
                raise CommandError(
                    first.code, first.message, first.hint, details={"impediments": codes}
                )

        switch = SwitchOrder(order.account_id, True, source, order.actor, order.request_id)
        changed, warnings = self.turn(switch, check)
        said = "ya publicaba desde mcc" if not changed else "publica desde ahora con mcc"
        return _done(order.account_id, True, changed, said, warnings)

    def disable(self, account_id: str, actor: Actor, request_id: str) -> CommandResult:
        switch = SwitchOrder(account_id, False, _OFF, actor, request_id)
        changed, warnings = self.turn(switch, None)
        said = "ya estaba apagada" if not changed else "apagada: mcc no publica nada más en ella"
        return _done(account_id, False, changed, said, warnings)

    def _impediments(
        self, account_id: str, account: AccountPublishing
    ) -> list[tuple[str, CommandError]]:
        found = []
        if not self.authorized(account_id):
            error = CommandError(
                AUTHORIZATION_REQUIRED,
                f"«{account_id}» no tiene una autorización permanente vigente.",
                "Encender no autoriza. Pide el permiso a Miguel y usa `mcc project authorize`.",
            )
            found.append(("no_standing_authorization", error))
        if account.platform != "instagram":
            error = CommandError(
                AUTHORIZATION_REQUIRED,
                f"mcc todavía no publica en la red de «{account_id}».",
                "Solo se puede encender una cuenta de Instagram.",
            )
            found.append(("platform_unsupported", error))
        if account.credential_status != "valid":
            error = CommandError(
                AUTHORIZATION_REQUIRED,
                f"No consta que la credencial de «{account_id}» sea válida.",
                f"Compruébala con `mcc doctor --online --account {account_id} --execute`.",
            )
            found.append(("credential_not_valid", error))
        if doubts := [s.publication_id for s in self.sent(account_id) if not s.certain]:
            error = CommandError(
                PUBLICATION_UNKNOWN,
                f"No se sabe cómo acabó algún envío: {', '.join(doubts)}.",
                "Ciérralo antes con `mcc publish reconcile`.",
            )
            found.append(("doubtful_send", error))
        if self.relieved(account_id) and not self._is_ready(account_id):
            error = CommandError(
                RELIEF_REQUIRED,
                f"«{account_id}» viene del sistema antiguo y no consta un relevo listo en la "
                "última hora.",
                "Ejecuta `mcc migrate relief-check` y enciéndela antes de 60 minutos.",
            )
            found.append(("relief_not_ready", error))
        return found

    def _is_ready(self, account_id: str) -> bool:
        ready = self.last(account_id, RELIEF_READY)
        if ready is None or not -SLACK <= self.now() - ready <= RELIEF_LIFE:
            return False
        # Since it was last on or off, the other system may have published.
        switched = self.last(account_id, PUBLISHING_ENABLED, PUBLISHING_DISABLED)
        return switched is None or ready > switched


def _planned(
    account_id: str, enabled: bool, found: Sequence[tuple[str, CommandError]]
) -> CommandResult:
    impediments = [{"code": code, "detail": error.message} for code, error in found]
    plan = {"changes": not enabled and not found, "impediments": impediments}
    lines = [f"- {error.message} {error.hint}" for _, error in found]
    if enabled:
        lines = [f"«{account_id}» ya publica desde mcc."]
    elif not found:
        lines = [f"«{account_id}» se puede encender. No se ha cambiado nada: falta `--execute`."]
    data = {"changed": False, "account_id": account_id, "enabled": enabled, "plan": plan}
    return CommandResult(data, "\n".join(lines))


def _done(
    account_id: str, enabled: bool, changed: bool, said: str, warnings: tuple[WarningInfo, ...]
) -> CommandResult:
    data: dict[str, Any] = {"changed": changed, "account_id": account_id, "enabled": enabled}
    return CommandResult(data, f"«{account_id}»: {said}.", warnings=warnings, executed=changed)
