"""Public facade of mcc.shared."""

from mcc.shared.application.health import HealthCheck
from mcc.shared.domain.envelope import CommandResult, Envelope, ErrorInfo, Meta
from mcc.shared.domain.errors import (
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE,
    INTERNAL_ERROR,
    TOOL_MISSING,
    USAGE_ERROR,
    CommandError,
    exit_code_for,
)

__all__ = [
    "EXIT_INTERNAL",
    "EXIT_OK",
    "EXIT_USAGE",
    "INTERNAL_ERROR",
    "TOOL_MISSING",
    "USAGE_ERROR",
    "CommandError",
    "CommandResult",
    "Envelope",
    "ErrorInfo",
    "HealthCheck",
    "Meta",
    "exit_code_for",
]
