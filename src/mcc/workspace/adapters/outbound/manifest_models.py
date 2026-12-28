"""Pydantic models of the manifests, the source of their files in `schemas/` (AD-8).

Unknown fields are accepted and kept. A new optional field keeps `schema_version`; any
other change raises it.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
)

from mcc.workspace.domain.config import HOST_ID_SHAPE
from mcc.workspace.domain.permissions import (
    CREDENTIAL_REF_PATTERN,
    NAME_LENGTH,
    SERVICE_NAME_PATTERN,
    is_credential_ref,
    is_service_name,
    is_text,
)
from mcc.workspace.domain.project import PROJECT_ID_LENGTH, PROJECT_ID_PATTERN
from mcc.workspace.domain.sync import CLEANUP_AFTER_DAYS
from mcc.workspace.domain.video import CLOCK_SKEW, VIDEO_ID_PATTERN, is_source_url
from mcc.workspace.domain.video import INSTANT_PATTERN as TIMESTAMP_PATTERN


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
    cleanup_after_days: int = Field(default=CLEANUP_AFTER_DAYS, ge=1)


class _Permission(BaseModel):
    """An entry that grants something: a field this version does not know might narrow it."""

    model_config = ConfigDict(extra="forbid", strict=True)


Text = Annotated[str, Field(min_length=1)]
Identifier = Annotated[str, Field(pattern=PROJECT_ID_PATTERN, max_length=PROJECT_ID_LENGTH)]
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]


def _says_something(value: str) -> str:
    if not is_text(value):
        raise ValueError("está en blanco")
    return value


def _exists(value: str) -> str:
    # The pattern alone accepts a month 99.
    datetime.fromisoformat(value)
    return value


def _has_happened(value: str) -> str:
    if datetime.fromisoformat(value) > datetime.now(UTC) + CLOCK_SKEW:
        raise ValueError("es una fecha futura")
    return value


def _service_name(value: str) -> str:
    if not is_service_name(value):
        raise ValueError("no es un nombre de servicio o unidad")
    return value


Source = Annotated[Text, AfterValidator(_says_something)]
Instant = Annotated[str, Field(pattern=TIMESTAMP_PATTERN), AfterValidator(_exists)]
PastInstant = Annotated[Instant, AfterValidator(_has_happened)]
ServiceName = Annotated[
    str,
    Field(pattern=SERVICE_NAME_PATTERN, max_length=NAME_LENGTH),
    AfterValidator(_service_name),
]


class AuthorizationModel(_Permission):
    account_id: Identifier
    mode: Literal["per_video", "standing"]
    scope: list[Text] = Field(min_length=1)
    granted_by: Literal["owner"]
    granted_at: PastInstant
    source: Source
    revoked_at: Instant | None


class BudgetModel(_Permission):
    provider: ServiceName
    unit: ServiceName
    daily: Amount
    monthly: Amount
    authorized_by: Literal["owner"]
    authorized_at: PastInstant
    source: Source


class PublishingModel(_Model):
    enabled: bool
    runner: Literal["cloud", "local"]
    max_per_day: int | None = Field(ge=0)
    stale_after_h: int | None = Field(ge=0)
    slots: list[str]
    reserve_after: str | None


class AccountModel(_Model):
    """`account.yaml`: a profile on a network and the name of its credential."""

    schema_version: Literal[1]
    account_id: Identifier
    platform: Literal["instagram", "youtube"]
    handle: Text
    timezone: Text
    credential_ref: str = Field(pattern=CREDENTIAL_REF_PATTERN, max_length=NAME_LENGTH)
    credential_status: Literal["valid", "invalid", "unknown"]
    publishing: PublishingModel

    @field_validator("credential_ref")
    @classmethod
    def names_a_credential(cls, value: str) -> str:
        if not is_credential_ref(value):
            raise ValueError("no tiene forma de nombre de credencial")
        return value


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
    accounts: list[Identifier]
    authorizations: list[AuthorizationModel]
    excluded_topics: list[str]
    defaults: DefaultsModel
    budgets: list[BudgetModel]
    sync: SyncModel

    @field_validator("budgets")
    @classmethod
    def one_per_service_and_unit(cls, budgets: list[BudgetModel]) -> list[BudgetModel]:
        if len({(b.provider.casefold(), b.unit.casefold()) for b in budgets}) != len(budgets):
            raise ValueError("hay dos topes para el mismo servicio y unidad")
        return budgets


def _web_address(value: str) -> str:
    if not is_source_url(value):
        raise ValueError("no es una dirección web sin credenciales")
    return value


class SourceModel(_Model):
    url: Annotated[str, AfterValidator(_web_address)]
    date: PastInstant


class FactModel(_Model):
    """A piece of external data: it needs a source and its date (INV-9)."""

    claim: Source
    sources: list[SourceModel] = Field(min_length=1)
    checked_by: Identifier | None


class ExperimentModel(_Model):
    learning_id: Identifier
    variable: Identifier
    format: str | None
    hook: str | None


class RenderModel(_Model):
    render_id: Text
    kind: Literal["preview", "final"]
    version: int = Field(ge=1)
    path: Text
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_s: float = Field(ge=0, allow_inf_nan=False)


class GrantModel(_Permission):
    """The authorization behind a `standing` approval."""

    account_id: Identifier
    granted_at: Instant
    number: int = Field(ge=1)


class ApprovalModel(_Permission):
    render_id: Source
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_by: Literal["owner", "standing"]
    approved_at: PastInstant
    source: Source
    authorization: GrantModel | None = None


class DecisionModel(_Model):
    """One approval or rejection, kept for good."""

    decision: Literal["approved", "rejected"]
    at: PastInstant
    actor: Literal["agent", "owner", "schedule", "migration"] | None
    render_id: str | None
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    approved_by: Literal["owner", "standing"] | None
    source: str | None
    reason: str | None
    authorization: GrantModel | None = None


class VideoModel(_Model):
    """`video.json`: one video, its state and what it claims."""

    schema_version: Literal[1]
    id: str = Field(pattern=VIDEO_ID_PATTERN)
    revision: int = Field(ge=1)
    project_id: Identifier
    slug: Identifier
    title: Source
    kind: Literal["generated", "footage"]
    status: Literal[
        "idea",
        "script",
        "production",
        "render",
        "review",
        "approved",
        "rejected",
        "archived",
    ]
    length_class: Literal["short", "largo"]
    aspect: Literal["9:16", "16:9"]
    rationale: list[str]
    experiment: ExperimentModel | None
    facts: list[FactModel]
    renders: list[RenderModel]
    approval: ApprovalModel | None
    reserve: bool
    ai_generated: bool
    legacy: dict[str, object] | None = None
    decisions: list[DecisionModel] = Field(default_factory=list)

    @field_validator("renders")
    @classmethod
    def renders_are_told_apart(cls, renders: list[RenderModel]) -> list[RenderModel]:
        for key in ("render_id", "version"):
            if len({getattr(render, key) for render in renders}) != len(renders):
                raise ValueError(f"hay dos renders con el mismo `{key}`")
        return renders

    @field_validator("approval")
    @classmethod
    def approved_has_an_approval(
        cls, approval: ApprovalModel | None, info: ValidationInfo
    ) -> ApprovalModel | None:
        if approval is None and info.data.get("status") == "approved":
            raise ValueError("un vídeo aprobado necesita su aprobación")
        return approval

    @field_validator("ai_generated")
    @classmethod
    def generated_is_labelled(cls, value: bool, info: ValidationInfo) -> bool:
        kind = info.data.get("kind")
        if kind is not None and value != (kind == "generated"):
            raise ValueError("solo un vídeo generado es contenido de IA, y siempre lo es")
        return value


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
    source: str | None = None
    remote: str | None = None
