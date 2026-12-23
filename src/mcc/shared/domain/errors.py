"""Stable error codes and their exit codes.

The catalogue is a contract: a message may change, a code may not. Exported to
`schemas/error-codes.json` with `mcc schema export`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

EXIT_OK: Final = 0
EXIT_INTERNAL: Final = 1
EXIT_USAGE: Final = 2
EXIT_INVALID: Final = 3
EXIT_ENVIRONMENT: Final = 7

EXIT_MEANINGS: Final[Mapping[int, str]] = {
    EXIT_OK: "Correcto, también cuando no había nada que hacer",
    EXIT_INTERNAL: "Error interno",
    EXIT_USAGE: "Uso incorrecto",
    EXIT_INVALID: "Validación o configuración",
    4: "No existe",
    5: "Conflicto: revisión, transición, sincronización o ejecutor",
    6: "Falta autorización o presupuesto",
    EXIT_ENVIRONMENT: "Falta una herramienta o el sitio no es el adecuado",
    8: "Falló un servicio externo",
    9: "Resultado externo desconocido",
}

INTERNAL_ERROR: Final = "INTERNAL_ERROR"
USAGE_ERROR: Final = "USAGE_ERROR"
OUTPUT_PATH_INVALID: Final = "OUTPUT_PATH_INVALID"
TOOL_MISSING: Final = "TOOL_MISSING"
SKILL_INVALID: Final = "SKILL_INVALID"


@dataclass(frozen=True)
class CatalogEntry:
    code: str
    exit_code: int


CATALOG: Final = (
    CatalogEntry(INTERNAL_ERROR, EXIT_INTERNAL),
    CatalogEntry(USAGE_ERROR, EXIT_USAGE),
    CatalogEntry(OUTPUT_PATH_INVALID, EXIT_INVALID),
    CatalogEntry(TOOL_MISSING, EXIT_ENVIRONMENT),
    CatalogEntry(SKILL_INVALID, EXIT_INVALID),
)


def exit_code_for(code: str) -> int:
    """Raise `LookupError` for a code that is not in the catalogue."""
    for entry in CATALOG:
        if entry.code == code:
            return entry.exit_code
    raise LookupError(f"error code not in the catalogue: {code}")


class CommandError(Exception):
    """An expected failure of a command, reported with a catalogued code."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str,
        *,
        retryable: bool = False,
        details: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        text: str | None = None,
    ) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.hint = hint
        self.retryable = retryable
        self.details = dict(details or {})
        # A partial result: `data` of the failed envelope and its text for people.
        self.data = data
        self.text = text
