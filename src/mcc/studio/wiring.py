"""Builds the studio adapters. Only `cli` calls this."""

from collections.abc import Callable
from pathlib import Path

import typer

from mcc.shared.api import CommandResult
from mcc.studio.adapters.inbound.commands import add_compose
from mcc.studio.adapters.outbound.files import VideoFiles
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.adapters.outbound.studio_folder import StudioFolder
from mcc.studio.application.compose import Composer
from mcc.workspace.api import scratch_folder, video_sheet


def add_video_commands(app: typer.Typer, repository: Callable[[], Path]) -> None:
    """Adds the orders of the studio to the `mcc video` group of `workspace`."""

    def compose(project_id: str, video_id: str, dry_run: bool) -> CommandResult:
        def compositions(project: str) -> ScratchCompositions:
            return ScratchCompositions(scratch_folder(project))

        use_case = Composer(video_sheet, VideoFiles(), StudioFolder(repository), compositions)
        return use_case.compose(project_id, video_id, dry_run=dry_run)

    add_compose(app, compose)
