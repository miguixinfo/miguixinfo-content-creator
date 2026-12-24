"""`mcc index`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def index_app(rebuild: Callable[[bool], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Índice local de las consultas.")

    @app.callback()
    def group() -> None:
        """Índice local de las consultas."""

    @app.command("rebuild")
    def rebuild_command(
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra lo que haría sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Rehace el índice de esta máquina desde los archivos del almacén."""
        return rebuild(dry_run)

    return app
