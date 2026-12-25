"""The adoption facade: only `mcc.migration` may import it (import-linter enforces it).

What is here grants permissions and sets videos to `approved` without a review (INV-6), so
it is not part of `mcc.workspace.api`.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from mcc.workspace.domain.adoption import (
    AccountSeed,
    AddedFile,
    AdoptedMeasurements,
    AdoptedProject,
    AdoptedVideo,
    BudgetSeed,
    GrantSeed,
    ProjectSeed,
    StoredVideo,
    VideoFile,
    VideoSeed,
)
from mcc.workspace.wiring import adoption

__all__ = [
    "AccountSeed",
    "AddedFile",
    "AdoptedMeasurements",
    "AdoptedProject",
    "AdoptedVideo",
    "BudgetSeed",
    "GrantSeed",
    "ProjectSeed",
    "StoredVideo",
    "VideoFile",
    "VideoSeed",
    "adopt_file",
    "adopt_measurements",
    "adopt_project",
    "adopt_video",
    "project_videos",
    "record_knowledge",
    "record_publication",
    "write_roots",
]


def write_roots() -> tuple[str, tuple[str, ...]]:
    return adoption().write_roots()


def project_videos(project_id: str, *, writes: bool) -> tuple[StoredVideo, ...]:
    return adoption().videos(project_id, writes)


def adopt_file(project_id: str, path: str, content: bytes, *, dry_run: bool) -> AddedFile:
    return adoption().file(project_id, path, content, dry_run)


def adopt_project(seed: ProjectSeed, *, request_id: str, dry_run: bool) -> AdoptedProject:
    return adoption().project(seed, request_id, dry_run)


def adopt_video(seed: VideoSeed, *, request_id: str, dry_run: bool) -> AdoptedVideo:
    return adoption().video(seed, request_id, dry_run)


def adopt_measurements(
    project_id: str,
    account_id: str,
    date: str,
    slug: str,
    source: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    request_id: str,
    dry_run: bool,
) -> AdoptedMeasurements | None:
    return adoption().measurements(
        project_id, account_id, date, slug, source, rows, request_id, dry_run
    )


def record_knowledge(
    project_id: str, path: str, status: str, *, source: str, request_id: str
) -> bool:
    return adoption().knowledge(project_id, path, status, source, request_id)


def record_publication(
    project_id: str,
    date: str,
    slug: str,
    facts: Mapping[str, Any],
    *,
    request_id: str,
    dry_run: bool,
) -> AdoptedVideo | None:
    return adoption().publication(project_id, date, slug, facts, request_id, dry_run)
