"""The orders of the studio inside `mcc video`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def add_compose(app: typer.Typer, compose: Callable[[str, str, bool], CommandResult]) -> None:
    @app.command("compose")
    def compose_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Comprueba y da la huella sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Monta la composición en la carpeta de trabajo y devuelve su huella."""
        return compose(project_id, video_id, dry_run)
