"""Public facade of mcc.shared."""

from mcc.shared.domain.envelope import CommandResult, Envelope, ErrorInfo, Meta
from mcc.shared.domain.errors import (
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE,
    INTERNAL_ERROR,
    USAGE_ERROR,
    CommandError,
    exit_code_for,
)

__all__ = [
    "EXIT_INTERNAL",
    "EXIT_OK",
    "EXIT_USAGE",
    "INTERNAL_ERROR",
    "USAGE_ERROR",
    "CommandError",
    "CommandResult",
    "Envelope",
    "ErrorInfo",
    "Meta",
    "exit_code_for",
]
