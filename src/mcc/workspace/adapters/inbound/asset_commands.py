"""`mcc asset`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def asset_app(resolve: Callable[[str, str], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Archivos de un proyecto.")

    @app.callback()
    def group() -> None:
        """Archivos de un proyecto."""

    @app.command("resolve")
    def resolve_command(
        render_id: Annotated[str, typer.Argument(help="Identificador `rnd_…` del render.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del render.")],
    ) -> CommandResult:
        """Da la ruta del archivo de un render."""
        return resolve(project_id, render_id)

    return app
