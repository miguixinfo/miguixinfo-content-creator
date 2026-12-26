"""Whether the network lets this machine get to a site (E09-REQ-04.4)."""

from dataclasses import dataclass
from enum import StrEnum


class HostStatus(StrEnum):
    # The site answered, whatever it said.
    REACHABLE = "reachable"
    # The network of the cloud, or a proxy, does not allow it.
    BLOCKED = "blocked"
    UNREACHABLE = "unreachable"
    NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class HostResult:
    status: HostStatus
    # `proxy`, `dns`, `timeout`, `tls` or `connection`; None if there is nothing to explain.
    reason: str | None = None
