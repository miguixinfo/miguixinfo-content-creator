"""`mcc sync`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult

DEFAULT_LIMIT = 200
MAX_LIMIT = 1000


def sync_app(status: Callable[[str, bool, str | None, int], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="La copia de un proyecto en la nube.")

    @app.callback()
    def group() -> None:
        """La copia de un proyecto en la nube."""

    @app.command("status")
    def status_command(
        project_id: Annotated[str, typer.Option("--project", help="Proyecto que se mira.")],
        common: Annotated[
            bool, typer.Option("--common", help="Compara `accounts/` y `shared/`.")
        ] = False,
        limit: Annotated[
            int, typer.Option("--limit", min=1, max=MAX_LIMIT, help="Archivos por página.")
        ] = DEFAULT_LIMIT,
        cursor: Annotated[
            str | None, typer.Option("--cursor", help="`next_cursor` de la página anterior.")
        ] = None,
    ) -> CommandResult:
        """Dice qué falta en cada lado. No copia ni escribe nada."""
        return status(project_id, common, cursor, limit)

    return app
