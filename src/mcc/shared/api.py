"""Public facade of mcc.shared."""

from mcc.shared.domain.envelope import CommandResult, Envelope, ErrorInfo, Meta
from mcc.shared.domain.errors import (
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE,
    INTERNAL_ERROR,
    USAGE_ERROR,
)

__all__ = [
    "EXIT_INTERNAL",
    "EXIT_OK",
    "EXIT_USAGE",
    "INTERNAL_ERROR",
    "USAGE_ERROR",
    "CommandResult",
    "Envelope",
    "ErrorInfo",
    "Meta",
]
