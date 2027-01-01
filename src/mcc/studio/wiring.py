"""Builds the studio adapters. Only `cli` calls this."""

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any, Final

import typer

from mcc.media.api import video_tool
from mcc.shared.api import (
    Actor,
    CommandResult,
    HealthCheck,
    InstallHint,
    ProcessRunner,
    SchemaDocument,
)
from mcc.studio.adapters.inbound.commands import add_compose, add_frames, add_render, add_trim
from mcc.studio.adapters.outbound.files import VideoFiles
from mcc.studio.adapters.outbound.packages import differences
from mcc.studio.adapters.outbound.qa import QaFiles
from mcc.studio.adapters.outbound.qa import contract_documents as qa_documents
from mcc.studio.adapters.outbound.render_files import RenderRecords, RenderWork
from mcc.studio.adapters.outbound.render_files import contract_documents as render_documents
from mcc.studio.adapters.outbound.renderer import HyperframesRenderer, isolation
from mcc.studio.adapters.outbound.sampler import NodeSampler
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.adapters.outbound.studio_folder import StudioFolder
from mcc.studio.application.compose import Composer
from mcc.studio.application.frames import Frames
from mcc.studio.application.health import (
    CHROME_VARIABLE,
    ChromeCheck,
    NamespaceCheck,
    NodeCheck,
    PackagesCheck,
)
from mcc.studio.application.render import Order, Renderer, passed_control
from mcc.studio.application.trim import Trimmer
from mcc.studio.domain.frames import Reviewer
from mcc.workspace.api import (
    NewRender,
    Proofs,
    VideoSheet,
    VideoStatus,
    scratch_folder,
    store_lock,
    store_render,
    sweep_renders,
    transition_video,
    video_document,
    video_folder,
    video_sheet,
)

# How long a second render of a video waits before giving up.
RENDER_TURN_S: Final = 5.0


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

    def render(
        project_id: str,
        video_id: str,
        request_id: str,
        actor: Actor,
        preview: bool,
        dry_run: bool,
    ) -> CommandResult:
        order = Order(project_id, video_id, request_id, actor)
        renders = _renderer(runner, repository, environment)
        return renders.render(order, preview=preview, dry_run=dry_run)

    def trim(
        project_id: str,
        video_id: str,
        request_id: str,
        actor: Actor,
        render_id: str,
        in_s: float,
        out_s: float,
        dry_run: bool,
    ) -> CommandResult:
        order = Order(project_id, video_id, request_id, actor)
        trimmer = Trimmer(
            video_sheet,
            video_document,
            video_tool,
            _work,
            RenderRecords(),
            _Videos(proofs(lambda folder: False, runner, repository, environment)),
            _turn,
            _now,
            version("miguixinfo-content-creator"),
        )
        return trimmer.trim(order, render_id, in_s, out_s, dry_run=dry_run)

    add_compose(app, compose)
    add_frames(app, sheet, review)
    add_render(app, render)
    add_trim(app, trim)


def proofs(
    valid_script: Callable[[str], bool],
    runner: ProcessRunner,
    repository: Callable[[], Path],
    environment: Mapping[str, str],
) -> Proofs:
    """What the states of a video ask of the studio: the script (given by `voice`), the
    review of the composition as it is now, and the quality control."""

    def reviewed(video: VideoSheet) -> bool:
        return _frames(runner, repository, environment).reviewed(video)

    def passed(video: VideoSheet, document: dict[str, Any]) -> bool:
        return _renderer(runner, repository, environment).passed(video, document)

    def failed(video: VideoSheet, document: dict[str, Any]) -> bool:
        return _renderer(runner, repository, environment).failed(video, document)

    return Proofs(valid_script, reviewed, passed, failed)


def render_control(folder: str, render: Mapping[str, Any]) -> bool:
    """What publishing asks of a render; see `workspace.api.RenderControl`."""
    return passed_control(RenderRecords(), folder, render)


class _Videos:
    """What the render asks `workspace` to write, with the proofs of the studio."""

    def __init__(self, proofs: Proofs) -> None:
        self._proofs = proofs

    def writable(self, project_id: str, video_id: str) -> str:
        return video_folder(project_id, video_id, writes=True)

    def sweep(self, order: Order) -> None:
        sweep_renders(order.project_id, order.video_id)

    def move(self, order: Order, target: VideoStatus) -> None:
        transition_video(
            order.project_id,
            order.video_id,
            target,
            self._proofs,
            request_id=order.request_id,
            actor=Actor(order.actor),
        )

    def store(self, order: Order, new: NewRender, statuses: tuple[str, ...]) -> CommandResult:
        return store_render(
            order.project_id,
            order.video_id,
            new,
            statuses,
            request_id=order.request_id,
            actor=Actor(order.actor),
        )


def _renderer(
    runner: ProcessRunner, repository: Callable[[], Path], environment: Mapping[str, str]
) -> Renderer:
    def renderer() -> HyperframesRenderer:
        return HyperframesRenderer(repository, runner, environment.get(CHROME_VARIABLE, ""))

    def reviewed(video: VideoSheet) -> bool:
        return _frames(runner, repository, environment).reviewed(video)

    # The steps of the render ask for no script.
    asked = proofs(lambda folder: False, runner, repository, environment)
    return Renderer(
        _composer(repository),
        reviewed,
        renderer,
        video_tool,
        _work,
        RenderRecords(),
        _Videos(asked),
        _turn,
        _now,
        version("miguixinfo-content-creator"),
    )


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (*qa_documents(), *render_documents())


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


def _work(project_id: str) -> RenderWork:
    return RenderWork(scratch_folder(project_id))


def _turn(project_id: str, video_id: str) -> AbstractContextManager[None]:
    return store_lock(project_id, f"render-{video_id}", timeout=RENDER_TURN_S)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def health_checks(
    runner: ProcessRunner, repository: Callable[[], Path], environment: Mapping[str, str]
) -> tuple[HealthCheck, ...]:
    """Profile `studio`: what it takes to draw a composition."""
    node = InstallHint("nvm install 22", "brew install node@22")
    chrome = InstallHint("sudo apt-get install -y chromium", "brew install --cask google-chrome")
    packages = InstallHint("scripts/bootstrap.sh", "scripts/bootstrap.sh")
    unshare = InstallHint("sudo apt-get install -y util-linux", "no existe en macOS")
    return (
        NodeCheck(node, runner),
        ChromeCheck(chrome, runner, environment.get(CHROME_VARIABLE, "")),
        PackagesCheck(packages, lambda: differences(repository() / "studio")),
        NamespaceCheck(unshare, lambda: bool(isolation(runner))),
    )
