"""Builds the studio adapters. Only `cli` calls this."""

from collections.abc import Callable, Mapping
from pathlib import Path

import typer

from mcc.shared.api import CommandResult, HealthCheck, InstallHint, ProcessRunner
from mcc.studio.adapters.inbound.commands import add_compose
from mcc.studio.adapters.outbound.files import VideoFiles
from mcc.studio.adapters.outbound.packages import differences
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.adapters.outbound.studio_folder import StudioFolder
from mcc.studio.application.compose import Composer
from mcc.studio.application.health import CHROME_VARIABLE, ChromeCheck, NodeCheck, PackagesCheck
from mcc.workspace.api import scratch_folder, video_sheet


def add_video_commands(app: typer.Typer, repository: Callable[[], Path]) -> None:
    """Adds the orders of the studio to the `mcc video` group of `workspace`."""

    def compose(project_id: str, video_id: str, dry_run: bool) -> CommandResult:
        def compositions(project: str) -> ScratchCompositions:
            return ScratchCompositions(scratch_folder(project))

        use_case = Composer(video_sheet, VideoFiles(), StudioFolder(repository), compositions)
        return use_case.compose(project_id, video_id, dry_run=dry_run)

    add_compose(app, compose)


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
