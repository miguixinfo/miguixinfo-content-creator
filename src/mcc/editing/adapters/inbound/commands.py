"""`mcc media`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def media_app(ingest: Callable[[str, str, str | None], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Material real.")

    @app.callback()
    def group() -> None:
        """Material real."""

    @app.command("ingest")
    def ingest_command(
        folder: Annotated[str, typer.Argument(help="Carpeta de los clips; solo se lee.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto de los clips.")],
        batch: Annotated[
            str | None,
            typer.Option("--batch", help="Nombre de la tanda; si no, el de la carpeta."),
        ] = None,
    ) -> CommandResult:
        """Enseña qué clips hay, cuánto ocupan y qué queda fuera, sin escribir nada."""
        return ingest(project_id, folder, batch)

    return app
