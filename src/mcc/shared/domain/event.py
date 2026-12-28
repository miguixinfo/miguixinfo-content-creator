"""One line of the history of a project (E02-REQ-06)."""

from dataclasses import dataclass
from enum import StrEnum


class Actor(StrEnum):
    """Who asked for a change."""

    AGENT = "agent"
    OWNER = "owner"
    SCHEDULE = "schedule"
    MIGRATION = "migration"


@dataclass(frozen=True)
class Event:
    event_id: str
    at: str
    host_id: str
    actor: Actor
    # `<entity>.<past participle>`, such as `project.paused`.
    type: str
    subject_id: str
    from_state: str
    to_state: str
    request_id: str
    reason: str | None = None
    # Where the decision came from, for a change of permissions.
    source: str | None = None
    # The cloud folder that the event speaks of, for the marks of a cleanup.
    remote: str | None = None
