"""Public facade of mcc.shared."""

from mcc.shared.application.health import (
    HealthCheck,
    ProcessResult,
    ProcessRunner,
    ToolCheck,
)
from mcc.shared.domain.envelope import CommandResult, Envelope, ErrorInfo, Meta
from mcc.shared.domain.errors import (
    CONFIG_INVALID,
    CONTENT_ROOT_IN_GIT,
    CONTENT_ROOT_MISSING,
    CONTENT_ROOT_NOT_FOUND,
    CONTENT_ROOT_NOT_WRITABLE,
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE,
    INTERNAL_ERROR,
    SKILL_INVALID,
    TOOL_MISSING,
    USAGE_ERROR,
    WORK_DIR_NOT_USABLE,
    CommandError,
    exit_code_for,
)
from mcc.shared.domain.health import InstallHint, Probe

__all__ = [
    "CONFIG_INVALID",
    "CONTENT_ROOT_IN_GIT",
    "CONTENT_ROOT_MISSING",
    "CONTENT_ROOT_NOT_FOUND",
    "CONTENT_ROOT_NOT_WRITABLE",
    "EXIT_INTERNAL",
    "EXIT_OK",
    "EXIT_USAGE",
    "INTERNAL_ERROR",
    "SKILL_INVALID",
    "TOOL_MISSING",
    "USAGE_ERROR",
    "WORK_DIR_NOT_USABLE",
    "CommandError",
    "CommandResult",
    "Envelope",
    "ErrorInfo",
    "HealthCheck",
    "InstallHint",
    "Meta",
    "Probe",
    "ProcessResult",
    "ProcessRunner",
    "ToolCheck",
    "exit_code_for",
]
