"""What a declared service is, and whether this machine can use it (E09-REQ-04)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

CREDENTIAL_MISSING_REASON: Final = "credential_missing"
WRONG_HOST: Final = "wrong_host"


class CredentialStatus(StrEnum):
    PRESENT = "present"
    MISSING = "missing"
    # The proxy of the cloud may add it: only a request tells.
    UNKNOWN = "unknown"
    NOT_NEEDED = "not_needed"


@dataclass(frozen=True)
class Declaration:
    """A valid `integration.yaml`."""

    declared: Mapping[str, Any]
    required_refs: tuple[str, ...]
    hosts: tuple[str, ...]


@dataclass(frozen=True)
class Skipped:
    """A folder that is left out, and why. It never repeats what the file says."""

    path: str
    reason: str
    # (field, what is wrong) of each breach that the reason sums up.
    problems: tuple[tuple[str, str], ...] = ()


def overall_status(statuses: Sequence[CredentialStatus]) -> CredentialStatus:
    """That of all the required credentials together: the worst one."""
    for status in (CredentialStatus.MISSING, CredentialStatus.UNKNOWN, CredentialStatus.PRESENT):
        if status in statuses:
            return status
    return CredentialStatus.NOT_NEEDED


def unavailable_reasons(status: CredentialStatus, hosts: Sequence[str], role: str) -> list[str]:
    reasons = [CREDENTIAL_MISSING_REASON] if status is CredentialStatus.MISSING else []
    return reasons if role in hosts else [*reasons, WRONG_HOST]


@dataclass(frozen=True)
class Problem:
    """One breach of the contract of a folder of `integrations/`."""

    folder: str
    field: str
    path: str
    message: str
