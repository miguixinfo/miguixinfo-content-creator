"""AD-10: the variable `MCC_SECRET_<REF>`, then the keychain, then the proxy mode."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from mcc.integrations.domain.credentials import (
    Credential,
    ProxyInjected,
    Secret,
    fits_a_header,
    variable_of,
)
from mcc.shared.api import CREDENTIAL_MISSING, INVALID_CREDENTIAL_REF, CommandError
from mcc.workspace.api import is_credential_ref

PROXY = "proxy"


@dataclass(frozen=True)
class CredentialResolver:
    env: Mapping[str, str]
    # None if the keychain has no such entry, or there is no keychain.
    keychain: Callable[[str], str | None]
    # `credentials_mode`, asked only when it matters.
    mode: Callable[[], str]

    def resolve(self, ref: str) -> Credential:
        """The value is never part of an error: only the name it goes under."""
        if not is_credential_ref(ref):
            raise CommandError(
                INVALID_CREDENTIAL_REF,
                "El nombre de la credencial no es válido.",
                "Es un nombre en mayúsculas, como `ELEVENLABS`, nunca el valor.",
            )
        variable = variable_of(ref)
        value = (self.env.get(variable) or "").strip()
        where = f"`{variable}`"
        if not value:
            value = (self.keychain(ref) or "").strip()
            where = f"la entrada «{ref}» del llavero"
        if value:
            if not fits_a_header(value):
                raise _missing(ref, f"El valor de {where} no es una credencial válida.")
            return Secret(value)
        if self.mode() == PROXY:
            return ProxyInjected(ref)
        raise _missing(ref, f"No hay credencial «{ref}».")


def _missing(ref: str, message: str) -> CommandError:
    return CommandError(
        CREDENTIAL_MISSING,
        message,
        f"Define `{variable_of(ref)}`, guárdala en el llavero (servicio `mcc`, cuenta `{ref}`) "
        "o, en la nube, usa `MCC_CREDENTIALS_MODE=proxy`.",
        details={"credential_ref": ref},
    )
