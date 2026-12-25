"""`mcc sync`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult

DEFAULT_LIMIT = 200
MAX_LIMIT = 1000


def sync_app(
    status: Callable[[str, bool, str | None, int], CommandResult],
    push: Callable[[str, bool, bool, bool, str], CommandResult],
    pull: Callable[[str, bool, str | None, bool, str], CommandResult],
) -> typer.Typer:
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

    @app.command("push")
    def push_command(
        context: typer.Context,
        project_id: Annotated[str, typer.Option("--project", help="Proyecto que se sube.")],
        common: Annotated[
            bool, typer.Option("--common", help="Sube `accounts/` y `shared/`.")
        ] = False,
        execute: Annotated[
            bool, typer.Option("--execute", help="Copia; sin ella solo se ve el plan.")
        ] = False,
        new_folder: Annotated[
            bool,
            typer.Option("--new-folder", help="Confirma que la carpeta de la nube es nueva."),
        ] = False,
    ) -> CommandResult:
        """Sube lo que solo cambió aquí. Sin `--execute` enseña el plan y no copia."""
        return push(project_id, common, execute, new_folder, context.obj)

    @app.command("pull")
    def pull_command(
        context: typer.Context,
        project_id: Annotated[str, typer.Option("--project", help="Proyecto que se baja.")],
        common: Annotated[
            bool, typer.Option("--common", help="Baja `accounts/` y `shared/`.")
        ] = False,
        remote: Annotated[
            str | None,
            typer.Option("--remote", help="`<nombre>:<carpeta>`, para traerlo la primera vez."),
        ] = None,
        execute: Annotated[
            bool, typer.Option("--execute", help="Copia; sin ella solo se ve el plan.")
        ] = False,
    ) -> CommandResult:
        """Baja lo que solo cambió en la nube. Sin `--execute` enseña el plan y no copia."""
        return pull(project_id, common, remote, execute, context.obj)

    return app
