"""Builds the studio adapters. Only `cli` calls this."""

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path

import typer

from mcc.shared.api import CommandResult, HealthCheck, InstallHint, ProcessRunner, SchemaDocument
from mcc.studio.adapters.inbound.commands import add_compose, add_frames
from mcc.studio.adapters.outbound.files import VideoFiles
from mcc.studio.adapters.outbound.packages import differences
from mcc.studio.adapters.outbound.qa import QaFiles
from mcc.studio.adapters.outbound.qa import contract_documents as qa_documents
from mcc.studio.adapters.outbound.sampler import NodeSampler
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.adapters.outbound.studio_folder import StudioFolder
from mcc.studio.application.compose import Composer
from mcc.studio.application.frames import Frames
from mcc.studio.application.health import CHROME_VARIABLE, ChromeCheck, NodeCheck, PackagesCheck
from mcc.studio.domain.frames import Reviewer
from mcc.workspace.api import VideoSheet, scratch_folder, store_lock, video_folder, video_sheet


def add_video_commands(
    app: typer.Typer,
    runner: ProcessRunner,
    repository: Callable[[], Path],
    environment: Mapping[str, str],
) -> None:
    """Adds the orders of the studio to the `mcc video` group of `workspace`."""

    def compose(project_id: str, video_id: str, dry_run: bool) -> CommandResult:
        return _composer(repository).compose(project_id, video_id, dry_run=dry_run)

    def sheet(project_id: str, video_id: str, at: list[float], dry_run: bool) -> CommandResult:
        frames = _frames(runner, repository, environment)
        return frames.sheet(project_id, video_id, at, dry_run=dry_run)

    def review(
        project_id: str, video_id: str, files: list[str], reviewed_by: Reviewer, dry_run: bool
    ) -> CommandResult:
        frames = _frames(runner, repository, environment)
        return frames.review(project_id, video_id, files, reviewed_by, dry_run=dry_run)

    add_compose(app, compose)
    add_frames(app, sheet, review)


def frames_proof(
    runner: ProcessRunner, repository: Callable[[], Path], environment: Mapping[str, str]
) -> Callable[[VideoSheet], bool]:
    """What `production` to `render` asks for: a review of the composition as it is now."""

    def reviewed(video: VideoSheet) -> bool:
        return _frames(runner, repository, environment).reviewed(video)

    return reviewed


def contract_documents() -> tuple[SchemaDocument, ...]:
    return qa_documents()


def _composer(repository: Callable[[], Path]) -> Composer:
    def compositions(project: str) -> ScratchCompositions:
        return ScratchCompositions(scratch_folder(project))

    return Composer(video_sheet, VideoFiles(), StudioFolder(repository), compositions)


def _frames(
    runner: ProcessRunner, repository: Callable[[], Path], environment: Mapping[str, str]
) -> Frames:
    def sampler(project_id: str) -> NodeSampler:
        return NodeSampler(
            scratch_folder(project_id),
            project_id,
            repository,
            runner,
            environment.get(CHROME_VARIABLE, ""),
        )

    def writable(project_id: str, video_id: str) -> str:
        return video_folder(project_id, video_id, writes=True)

    def turn(project_id: str, video_id: str) -> AbstractContextManager[None]:
        return store_lock(project_id, f"qa-{video_id}", timeout=30)

    return Frames(_composer(repository), sampler, QaFiles(), writable, turn, _now)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def health_checks(
    runner: ProcessRunner, repository: Callable[[], Path], environment: Mapping[str, str]
) -> tuple[HealthCheck, ...]:
    """Profile `studio`: what it takes to draw a composition."""
    node = InstallHint("nvm install 22", "brew install node@22")
    chrome = InstallHint("sudo apt-get install -y chromium", "brew install --cask google-chrome")
    packages = InstallHint("scripts/bootstrap.sh", "scripts/bootstrap.sh")
    return (
        NodeCheck(node, runner),
        ChromeCheck(chrome, runner, environment.get(CHROME_VARIABLE, "")),
        PackagesCheck(packages, lambda: differences(repository() / "studio")),
    )
