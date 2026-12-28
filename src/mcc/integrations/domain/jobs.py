"""A paid job kept in its project, and what an answer of its provider means (story 9.4). Pure."""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from mcc.integrations.domain.generation import GenerationRequest
from mcc.shared.domain.secrets import shown

SCHEMA_VERSION: Final = 1
JOB_ID_PATTERN: Final = r"^gen_[0-9A-HJKMNP-TV-Z]{26}$"
# The number a provider gives a job, such as `operations/abc`: visible ASCII, with no spaces
# or control characters. It is data for `job.json` and messages, never part of a file path.
REMOTE_ID_PATTERN: Final = r"^[!-~]{1,512}$"
# The provider answers these without doing the work: nothing is charged.
REFUSED: Final = frozenset({400, 401, 402, 403, 404, 413, 422, 429})
# Seconds of `--wait`, and between the free queries it makes.
DEFAULT_WAIT_S: Final = 600
MAX_WAIT_S: Final = 1800
FIRST_PAUSE_S: Final = 5.0
LAST_PAUSE_S: Final = 30.0


class JobStatus(StrEnum):
    # Written before reserving: nothing was sent.
    PREPARED = "prepared"
    # Written with its reservation before sending: with no answer, it is `unknown`.
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


FINAL: Final = (JobStatus.SUCCEEDED, JobStatus.FAILED)


@dataclass(frozen=True)
class Job:
    """What `job.json` holds. Its figures are for reading: what counts is in the ledger."""

    job_id: str
    revision: int
    integration: str
    capability: str
    model: str
    prompt: str
    params: Mapping[str, str]
    request_sha256: str
    status: JobStatus
    unit: str
    estimated: float | None
    max_cost: float | None
    reserved: float
    # What the provider said it charged.
    cost: float | None
    reservation_id: str | None
    remote_id: str | None
    host_id: str
    created_at: str
    updated_at: str

    def request(self) -> GenerationRequest:
        return GenerationRequest(
            self.integration, self.capability, self.model, self.prompt, dict(self.params)
        )


def subject_of(fingerprint: str) -> str:
    """The `subject_id` of the spend comes from the request, not from its job: an approval
    holds for the order repeated."""
    return f"gen:{fingerprint}"


def number_mark(remote_id: str) -> str:
    """What the history keeps of the number given at acceptance, outside `job.json`."""
    return f"remote_sha256:{hashlib.sha256(remote_id.encode()).hexdigest()}"


def is_job_id(value: str) -> bool:
    return re.fullmatch(JOB_ID_PATTERN, value) is not None


def is_remote_id(value: object) -> bool:
    """Only its form: a number that looks like a key is kept all the same, or what was paid
    could not be followed. `hides_number` says whether it may be said."""
    return isinstance(value, str) and re.fullmatch(REMOTE_ID_PATTERN, value) is not None


def hides_number(remote_id: str | None) -> bool:
    return remote_id is not None and shown(remote_id) != remote_id
