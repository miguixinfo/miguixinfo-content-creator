"""`mcc script`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def script_app(validate: Callable[[str, str], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Guion de un vídeo.")

    @app.callback()
    def group() -> None:
        """Guion de un vídeo."""

    @app.command("validate")
    def validate_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
    ) -> CommandResult:
        """Comprueba `script.json` y señala el campo que falla."""
        return validate(project_id, video_id)

    return app
