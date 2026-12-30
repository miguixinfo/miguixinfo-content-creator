"""What a network says of the credential of an account (story 5.5, E05-REQ-12)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from mcc.publishing.application.ports import Publisher, Target, UploadFailed
from mcc.shared.api import (
    AUTH_REJECTED,
    NOT_THE_RUNNER,
    PUBLICATION_INVALID,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import AccountPublishing, CredentialChange, ProjectChange

INSTAGRAM: Final = "instagram"
REJECTED: Final = "account.credential_rejected"
VALID: Final = "valid"
INVALID: Final = "invalid"


@dataclass(frozen=True)
class Use:
    """For which send the credential was used."""

    target: Target
    account_id: str
    project_id: str
    actor: Actor
    request_id: str


Rejected = Callable[[CommandError, Use], CommandError]


def target_of(account: AccountPublishing) -> Target:
    """Raises for another network: its credential must not reach this one."""
    if account.platform != INSTAGRAM:
        raise CommandError(
            PUBLICATION_INVALID,
            f"Todavía no se publica en `{account.platform}`.",
            "De momento solo se puede en Instagram.",
            details={"impediments": ["platform_unsupported"]},
        )
    return Target(account.handle, account.credential_ref)


@dataclass(frozen=True)
class Credentials:
    account: Callable[[str], AccountPublishing]
    # Writes `credential_status` of the account, if it still has that credential:
    # (account, status, credential).
    set_status: Callable[[str, str, str], CredentialChange]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    host_role: Callable[[], str | None]
    publisher: Publisher

    def rejected(self, error: CommandError, use: Use) -> CommandError:
        """E05-REQ-12.1 and 12.3: the account stops. The same error, saying how to go on."""
        if error.code != AUTH_REJECTED:
            return error
        told, change = self._stopped(error, use.account_id, use.target.credential_ref)
        if change is None or not change.changed:
            return told
        event = ProjectChange(
            REJECTED,
            use.account_id,
            change.previous,
            INVALID,
            use.actor,
            use.request_id,
            reason=error.message,
        )
        try:
            warnings = self.note(use.project_id, event)
        except CommandError as failure:
            warnings = (WarningInfo("EVENT_NOT_RECORDED", failure.message),)
        return with_warnings(told, (*change.warnings, *warnings))

    def _stopped(
        self, error: CommandError, account_id: str, reference: str
    ) -> tuple[CommandError, CredentialChange | None]:
        """The rejection is what is told, also when the account cannot be stopped."""
        try:
            change = self.set_status(account_id, INVALID, reference)
            hint = f"{error.hint} Credencial: `{reference}`. {_again(account_id)}"
        except CommandError as failure:
            change = None
            hint = f"{error.hint} No se ha podido parar la cuenta: {failure.message}"
        told = CommandError(
            error.code, error.message, hint, details=error.details, data=error.data, text=error.text
        )
        return told, change

    def diagnose(self, account_id: str, execute: bool) -> CommandResult:
        """`mcc doctor --online --account`: one read, and the account goes on or stops."""
        account = self.account(account_id)
        target = target_of(account)
        data: dict[str, Any] = {
            "changed": False,
            "account_id": account_id,
            "credential_ref": account.credential_ref,
            "credential_status": account.credential_status,
            "enabled": account.enabled,
            "plan": None,
        }
        if not execute:
            data["plan"] = {"reads": "assigned_accounts"}
            text = "Se haría una lectura en la red. Repite con `--execute`."
            return CommandResult(data=data, text=text)
        role = self.host_role()
        if role != account.runner:
            # The credential of another machine says nothing of the one that sends.
            raise CommandError(
                NOT_THE_RUNNER,
                f"La credencial de «{account_id}» la usa la máquina `{account.runner}`.",
                "Repite la orden en ella, con `MCC_HOST_ROLE` declarado.",
                details={"runner": account.runner, "host_role": role},
                data=data,
            )
        try:
            self.publisher.check(target)
        except UploadFailed as failure:
            error = failure.error
            warnings: tuple[WarningInfo, ...] = ()
            if error.code == AUTH_REJECTED:
                error, change = self._stopped(error, account_id, target.credential_ref)
                if change is not None:
                    data |= {"changed": change.changed, "credential_status": INVALID}
                    warnings = change.warnings
            raise with_warnings(
                CommandError(
                    error.code, error.message, error.hint, details=error.details, data=data
                ),
                warnings,
            ) from None
        change = self.set_status(account_id, VALID, target.credential_ref)
        data |= {"changed": change.changed, "credential_status": VALID}
        text = f"La credencial de «{account_id}» funciona."
        if not account.enabled:
            text += " La publicación sigue apagada."
        return CommandResult(data=data, text=text, warnings=change.warnings, executed=True)


def stopped(account_id: str, account: AccountPublishing) -> CommandError | None:
    """E05-REQ-12.4: why nothing of the account goes to the network, if so."""
    if account.credential_status != INVALID:
        return None
    return CommandError(
        AUTH_REJECTED,
        f"La red rechazó la credencial `{account.credential_ref}` de «{account_id}».",
        "Miguel tiene que mirar en el panel de Meta si rechaza la clave o ha bloqueado la "
        "aplicación; el motivo está en el historial del proyecto, en "
        f"`{REJECTED}`. {_again(account_id)}",
        details={"impediments": ["credential_invalid"]},
    )


def with_warnings(error: CommandError, warnings: tuple[WarningInfo, ...]) -> CommandError:
    """An error carries no warnings of its own: their codes go in its details."""
    if not warnings:
        return error
    details = dict(error.details or {})
    details["warnings"] = [*(w.code for w in warnings), *details.get("warnings", [])]
    return CommandError(
        error.code,
        error.message,
        error.hint,
        details=details,
        data=error.data,
        text=error.text,
        retryable=error.retryable,
    )


def _again(account_id: str) -> str:
    return (
        "Los envíos de la cuenta están parados hasta que la dé por buena "
        f"`mcc doctor --online --account {account_id} --execute`."
    )
