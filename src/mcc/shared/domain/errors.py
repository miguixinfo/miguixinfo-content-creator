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
EXIT_NOT_FOUND: Final = 4
EXIT_CONFLICT: Final = 5
EXIT_UNAUTHORIZED: Final = 6
EXIT_ENVIRONMENT: Final = 7
EXIT_EXTERNAL: Final = 8

EXIT_MEANINGS: Final[Mapping[int, str]] = {
    EXIT_OK: "Correcto, también cuando no había nada que hacer",
    EXIT_INTERNAL: "Error interno",
    EXIT_USAGE: "Uso incorrecto",
    EXIT_INVALID: "Validación o configuración",
    EXIT_NOT_FOUND: "No existe",
    EXIT_CONFLICT: "Conflicto: revisión, transición, sincronización o ejecutor",
    EXIT_UNAUTHORIZED: "Falta autorización o presupuesto",
    EXIT_ENVIRONMENT: "Falta una herramienta o el sitio no es el adecuado",
    EXIT_EXTERNAL: "Falló un servicio externo",
    9: "Resultado externo desconocido",
}

INTERNAL_ERROR: Final = "INTERNAL_ERROR"
USAGE_ERROR: Final = "USAGE_ERROR"
OUTPUT_PATH_INVALID: Final = "OUTPUT_PATH_INVALID"
TOOL_MISSING: Final = "TOOL_MISSING"
SKILL_INVALID: Final = "SKILL_INVALID"
CONFIG_INVALID: Final = "CONFIG_INVALID"
CONTENT_ROOT_MISSING: Final = "CONTENT_ROOT_MISSING"
CONTENT_ROOT_NOT_FOUND: Final = "CONTENT_ROOT_NOT_FOUND"
CONTENT_ROOT_NOT_WRITABLE: Final = "CONTENT_ROOT_NOT_WRITABLE"
CONTENT_ROOT_IN_GIT: Final = "CONTENT_ROOT_IN_GIT"
WORK_DIR_NOT_USABLE: Final = "WORK_DIR_NOT_USABLE"
INVALID_IDENTIFIER: Final = "INVALID_IDENTIFIER"
MANIFEST_INVALID: Final = "MANIFEST_INVALID"
SCHEMA_TOO_NEW: Final = "SCHEMA_TOO_NEW"
PATH_OUTSIDE_PROJECT: Final = "PATH_OUTSIDE_PROJECT"
PROJECT_NOT_FOUND: Final = "PROJECT_NOT_FOUND"
ALREADY_EXISTS: Final = "ALREADY_EXISTS"
INVALID_TRANSITION: Final = "INVALID_TRANSITION"
REVISION_CONFLICT: Final = "REVISION_CONFLICT"
WRITE_LOCKED: Final = "WRITE_LOCKED"
ACCOUNT_NOT_FOUND: Final = "ACCOUNT_NOT_FOUND"
ACCOUNT_NOT_LINKED: Final = "ACCOUNT_NOT_LINKED"
INVALID_TIMEZONE: Final = "INVALID_TIMEZONE"
INVALID_CREDENTIAL_REF: Final = "INVALID_CREDENTIAL_REF"
VIDEO_NOT_FOUND: Final = "VIDEO_NOT_FOUND"
EVIDENCE_MISSING: Final = "EVIDENCE_MISSING"
INVALID_FACT: Final = "INVALID_FACT"
AUTHORIZATION_REQUIRED: Final = "AUTHORIZATION_REQUIRED"
RENDER_NOT_FOUND: Final = "RENDER_NOT_FOUND"
RENDER_UNREADABLE: Final = "RENDER_UNREADABLE"
RENDER_CHANGED: Final = "RENDER_CHANGED"
RENDER_SUPERSEDED: Final = "RENDER_SUPERSEDED"
PUBLICATION_INVALID: Final = "PUBLICATION_INVALID"
PUBLICATION_NOT_FOUND: Final = "PUBLICATION_NOT_FOUND"
ALREADY_PUBLISHED: Final = "ALREADY_PUBLISHED"
DUPLICATE_CONTENT: Final = "DUPLICATE_CONTENT"
LEGACY_SOURCE_INVALID: Final = "LEGACY_SOURCE_INVALID"
SOURCE_OVERLAPS_STORE: Final = "SOURCE_OVERLAPS_STORE"
SOURCE_FOLDER_INVALID: Final = "SOURCE_FOLDER_INVALID"
LOCAL_ONLY: Final = "LOCAL_ONLY"
VOLUME_UNKNOWN: Final = "VOLUME_UNKNOWN"
NOT_ENOUGH_SPACE: Final = "NOT_ENOUGH_SPACE"
ORIGINAL_MISSING: Final = "ORIGINAL_MISSING"
ORIGINAL_CHANGED: Final = "ORIGINAL_CHANGED"
CARD_INVALID: Final = "CARD_INVALID"
BRAIN_NOT_FOUND: Final = "BRAIN_NOT_FOUND"
LEARNING_NOT_FOUND: Final = "LEARNING_NOT_FOUND"
THRESHOLD_NOT_MET: Final = "THRESHOLD_NOT_MET"
BUDGET_REQUIRED: Final = "BUDGET_REQUIRED"
SPENDING_BLOCKED: Final = "SPENDING_BLOCKED"
GRANT_REJECTED: Final = "GRANT_REJECTED"
QUOTE_NOT_FOUND: Final = "QUOTE_NOT_FOUND"
CREDENTIAL_MISSING: Final = "CREDENTIAL_MISSING"
AUTH_REJECTED: Final = "AUTH_REJECTED"
PROVIDER_UNAVAILABLE: Final = "PROVIDER_UNAVAILABLE"
SCRIPT_INVALID: Final = "SCRIPT_INVALID"
SYNC_REMOTE_INVALID: Final = "SYNC_REMOTE_INVALID"
VOICE_CACHE_INVALID: Final = "VOICE_CACHE_INVALID"
AUDIO_TOOL_FAILED: Final = "AUDIO_TOOL_FAILED"
REVIEW_UNAVAILABLE: Final = "REVIEW_UNAVAILABLE"
TAKE_REJECTED: Final = "TAKE_REJECTED"
TAKE_NOT_FOUND: Final = "TAKE_NOT_FOUND"
COMPOSITION_INVALID: Final = "COMPOSITION_INVALID"
FRAMES_FAILED: Final = "FRAMES_FAILED"
SAMPLER_FAILED: Final = "SAMPLER_FAILED"
QUALITY_FAILED: Final = "QUALITY_FAILED"
RENDER_FAILED: Final = "RENDER_FAILED"
SHEET_NOT_FOUND: Final = "SHEET_NOT_FOUND"
SHEET_CHANGED: Final = "SHEET_CHANGED"
SHEET_STALE: Final = "SHEET_STALE"
SHEET_INCOMPLETE: Final = "SHEET_INCOMPLETE"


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
    CatalogEntry(CONFIG_INVALID, EXIT_INVALID),
    CatalogEntry(CONTENT_ROOT_MISSING, EXIT_INVALID),
    CatalogEntry(CONTENT_ROOT_NOT_FOUND, EXIT_INVALID),
    CatalogEntry(CONTENT_ROOT_NOT_WRITABLE, EXIT_INVALID),
    CatalogEntry(CONTENT_ROOT_IN_GIT, EXIT_INVALID),
    CatalogEntry(WORK_DIR_NOT_USABLE, EXIT_INVALID),
    CatalogEntry(INVALID_IDENTIFIER, EXIT_INVALID),
    CatalogEntry(MANIFEST_INVALID, EXIT_INVALID),
    CatalogEntry(SCHEMA_TOO_NEW, EXIT_INVALID),
    CatalogEntry(PATH_OUTSIDE_PROJECT, EXIT_INVALID),
    CatalogEntry(PROJECT_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(ALREADY_EXISTS, EXIT_CONFLICT),
    CatalogEntry(INVALID_TRANSITION, EXIT_CONFLICT),
    CatalogEntry(REVISION_CONFLICT, EXIT_CONFLICT),
    CatalogEntry(WRITE_LOCKED, EXIT_CONFLICT),
    CatalogEntry(ACCOUNT_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(ACCOUNT_NOT_LINKED, EXIT_NOT_FOUND),
    CatalogEntry(INVALID_TIMEZONE, EXIT_INVALID),
    CatalogEntry(INVALID_CREDENTIAL_REF, EXIT_INVALID),
    CatalogEntry(VIDEO_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(EVIDENCE_MISSING, EXIT_INVALID),
    CatalogEntry(INVALID_FACT, EXIT_INVALID),
    CatalogEntry(AUTHORIZATION_REQUIRED, EXIT_UNAUTHORIZED),
    CatalogEntry(RENDER_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(RENDER_UNREADABLE, EXIT_INVALID),
    CatalogEntry(RENDER_CHANGED, EXIT_CONFLICT),
    CatalogEntry(RENDER_SUPERSEDED, EXIT_CONFLICT),
    CatalogEntry(PUBLICATION_INVALID, EXIT_INVALID),
    CatalogEntry(PUBLICATION_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(ALREADY_PUBLISHED, EXIT_CONFLICT),
    CatalogEntry(DUPLICATE_CONTENT, EXIT_CONFLICT),
    CatalogEntry(LEGACY_SOURCE_INVALID, EXIT_INVALID),
    CatalogEntry(SOURCE_OVERLAPS_STORE, EXIT_INVALID),
    CatalogEntry(SOURCE_FOLDER_INVALID, EXIT_INVALID),
    CatalogEntry(LOCAL_ONLY, EXIT_ENVIRONMENT),
    CatalogEntry(VOLUME_UNKNOWN, EXIT_INVALID),
    CatalogEntry(NOT_ENOUGH_SPACE, EXIT_INVALID),
    CatalogEntry(ORIGINAL_MISSING, EXIT_NOT_FOUND),
    CatalogEntry(ORIGINAL_CHANGED, EXIT_CONFLICT),
    CatalogEntry(CARD_INVALID, EXIT_INVALID),
    CatalogEntry(BRAIN_NOT_FOUND, EXIT_INVALID),
    CatalogEntry(LEARNING_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(THRESHOLD_NOT_MET, EXIT_INVALID),
    CatalogEntry(BUDGET_REQUIRED, EXIT_UNAUTHORIZED),
    CatalogEntry(SPENDING_BLOCKED, EXIT_UNAUTHORIZED),
    CatalogEntry(GRANT_REJECTED, EXIT_UNAUTHORIZED),
    CatalogEntry(QUOTE_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(CREDENTIAL_MISSING, EXIT_INVALID),
    CatalogEntry(AUTH_REJECTED, EXIT_EXTERNAL),
    CatalogEntry(PROVIDER_UNAVAILABLE, EXIT_EXTERNAL),
    CatalogEntry(SCRIPT_INVALID, EXIT_INVALID),
    CatalogEntry(VOICE_CACHE_INVALID, EXIT_INVALID),
    CatalogEntry(AUDIO_TOOL_FAILED, EXIT_ENVIRONMENT),
    CatalogEntry(REVIEW_UNAVAILABLE, EXIT_ENVIRONMENT),
    CatalogEntry(TAKE_REJECTED, EXIT_INVALID),
    CatalogEntry(TAKE_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(COMPOSITION_INVALID, EXIT_INVALID),
    CatalogEntry(FRAMES_FAILED, EXIT_INVALID),
    CatalogEntry(SAMPLER_FAILED, EXIT_ENVIRONMENT),
    CatalogEntry(QUALITY_FAILED, EXIT_INVALID),
    CatalogEntry(RENDER_FAILED, EXIT_INVALID),
    CatalogEntry(SHEET_NOT_FOUND, EXIT_NOT_FOUND),
    CatalogEntry(SHEET_CHANGED, EXIT_CONFLICT),
    CatalogEntry(SHEET_STALE, EXIT_CONFLICT),
    CatalogEntry(SHEET_INCOMPLETE, EXIT_INVALID),
    CatalogEntry(SYNC_REMOTE_INVALID, EXIT_INVALID),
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
