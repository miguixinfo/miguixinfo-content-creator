"""`mcc migrate`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult


def migrate_app(import_legacy: Callable[[str, str, bool], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Migración desde el sistema antiguo.")

    @app.callback()
    def group() -> None:
        """Migración desde el sistema antiguo."""

    @app.command("legacy")
    def legacy_command(
        context: typer.Context,
        source: Annotated[str, typer.Option("--from", help="Carpeta antigua; solo se lee.")],
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra el informe sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Importa el proyecto, la cuenta, los permisos y las fichas de vídeo."""
        return import_legacy(source, context.obj, dry_run)

    return app
