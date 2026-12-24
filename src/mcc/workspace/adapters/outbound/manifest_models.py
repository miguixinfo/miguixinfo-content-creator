"""Pydantic models of the manifests, the source of their files in `schemas/` (AD-8).

Unknown fields are accepted and kept. A new optional field keeps `schema_version`; any
other change raises it.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcc.workspace.domain.config import HOST_ID_SHAPE
from mcc.workspace.domain.project import PROJECT_ID_LENGTH, PROJECT_ID_PATTERN

# RFC 3339 with its offset: a date without a zone is forbidden.
TIMESTAMP_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"


class _Model(BaseModel):
    # Strict: `"1"` is not a number and `"no"` is not a boolean.
    model_config = ConfigDict(extra="allow", strict=True)


class StoreModel(_Model):
    """`store.json`: what identifies the content store."""

    schema_version: Literal[1]
    store_id: str = Field(min_length=1)
    revision: int = Field(ge=1)
    created_at: str = Field(pattern=TIMESTAMP_PATTERN)


class DefaultsModel(_Model):
    format: str | None
    voice: str | None
    engine: str | None
    output_profile: str | None


class SyncModel(_Model):
    backend: Literal["rclone"]
    remote: str | None
    include_raw: bool


class ProjectModel(_Model):
    """`project.yaml`: state, permissions and budgets of a project."""

    schema_version: Literal[1]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN, max_length=PROJECT_ID_LENGTH)
    name: str = Field(min_length=1)
    kind: Literal["generated", "footage", "mixed"]
    location: Literal["any", "local_only"]
    niche: str | None
    language: str = Field(min_length=1)
    status: Literal["active", "paused", "archived"]
    accounts: list[str]
    authorizations: list[dict[str, Any]]
    excluded_topics: list[str]
    defaults: DefaultsModel
    budgets: list[dict[str, Any]]
    sync: SyncModel


class EventModel(_Model):
    """One line of `events/<yyyymmdd>-<host_id>.jsonl`."""

    schema_version: Literal[1]
    event_id: str = Field(pattern=r"^evt_[0-9A-HJKMNP-TV-Z]{26}$")
    at: str = Field(pattern=TIMESTAMP_PATTERN)
    host_id: str = Field(pattern=f"^{HOST_ID_SHAPE.pattern}$")
    actor: Literal["agent", "owner", "schedule", "migration"]
    type: str = Field(pattern=r"^[a-z_]+\.[a-z_]+$")
    subject_id: str = Field(min_length=1)
    from_state: str = Field(alias="from")
    to_state: str = Field(alias="to")
    request_id: str = Field(min_length=1)
    reason: str | None
