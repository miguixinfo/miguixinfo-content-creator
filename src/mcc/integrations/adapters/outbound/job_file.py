"""`library/generated/<job_id>/job.json` and its contract (AD-8)."""

import json
from dataclasses import asdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcc.integrations.domain import jobs
from mcc.integrations.domain.jobs import Job, JobStatus
from mcc.shared.api import SchemaDocument

SCHEMA_NAME = "generation-job.schema.json"


class JobModel(BaseModel):
    """One paid job of a project. It never holds a credential."""

    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    job_id: str = Field(pattern=jobs.JOB_ID_PATTERN)
    revision: int = Field(ge=1)
    integration: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    params: dict[str, str]
    request_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    status: Literal["prepared", "submitting", "submitted", "succeeded", "failed", "unknown"]
    unit: str = Field(min_length=1)
    estimated: float | None = Field(ge=0, allow_inf_nan=False)
    max_cost: float | None = Field(ge=0, allow_inf_nan=False)
    reserved: float = Field(ge=0, allow_inf_nan=False)
    cost: float | None = Field(ge=0, allow_inf_nan=False)
    reservation_id: str | None
    remote_id: str | None = Field(pattern=jobs.REMOTE_ID_PATTERN)
    host_id: str = Field(min_length=1)
    created_at: str
    updated_at: str


def job_bytes(job: Job) -> bytes:
    document: dict[str, Any] = {"schema_version": jobs.SCHEMA_VERSION} | asdict(job)
    document |= {"status": job.status.value, "params": dict(job.params)}
    model = JobModel.model_validate(document)
    text = json.dumps(model.model_dump(), ensure_ascii=False, indent=2) + "\n"
    return text.encode("utf-8")


def read_job(content: bytes) -> Job:
    """Raises `ValueError` for anything but a whole, valid job."""
    model = JobModel.model_validate(json.loads(content.decode("utf-8")))
    fields: dict[str, Any] = model.model_dump(exclude={"schema_version"})
    fields["status"] = JobStatus(model.status)
    job = Job(**fields)
    if job.request().fingerprint() != job.request_sha256:
        raise ValueError("the fingerprint is not that of the request")
    # It goes back to the provider in a query: an edited one is not sent.
    if job.remote_id is not None and not jobs.is_remote_id(job.remote_id):
        raise ValueError("not a number of a provider")
    return job


def job_schema() -> SchemaDocument:
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    schema |= JobModel.model_json_schema()
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))
