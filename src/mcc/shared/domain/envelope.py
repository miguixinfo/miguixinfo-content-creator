"""The single JSON document every `mcc` command writes to stdout."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Final

SCHEMA_VERSION: Final = 1


@dataclass(frozen=True)
class WarningInfo:
    """Something the caller should know about an order that succeeded."""

    code: str
    message: str


@dataclass(frozen=True)
class CommandResult:
    """What a command returns: the envelope data and its text for people."""

    data: Mapping[str, Any]
    text: str
    warnings: tuple[WarningInfo, ...] = ()
    # Whether an order that only acts with `--execute` acted (AD-4).
    executed: bool = False


@dataclass(frozen=True)
class ErrorInfo:
    code: str
    message: str
    hint: str
    retryable: bool = False
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Meta:
    request_id: str
    executed: bool
    duration_ms: int
    version: str


@dataclass(frozen=True)
class Envelope:
    command: str
    meta: Meta
    data: Mapping[str, Any] | None = None
    error: ErrorInfo | None = None
    warnings: tuple[WarningInfo, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "ok": self.error is None,
            "command": self.command,
            "data": None if self.data is None else dict(self.data),
            "warnings": [asdict(warning) for warning in self.warnings],
            "error": None if self.error is None else asdict(self.error),
            "meta": asdict(self.meta),
        }
