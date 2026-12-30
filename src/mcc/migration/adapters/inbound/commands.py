"""`mcc migrate`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.migration.application.shadow import ShadowOrder
from mcc.shared.api import CommandResult


def migrate_app(
    import_legacy: Callable[[str, str, bool, bool], CommandResult],
    import_studio: Callable[[str, str, str, bool], CommandResult],
    shadow_run: Callable[[ShadowOrder], CommandResult],
) -> typer.Typer:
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
        with_general: Annotated[
            bool,
            typer.Option("--with-general", help="Escribe las fichas generales en brain/."),
        ] = False,
    ) -> CommandResult:
        """Importa el proyecto, la cuenta, los permisos, los vídeos y las fichas."""
        return import_legacy(source, context.obj, dry_run, with_general)

    @app.command("studio")
    def studio_command(
        context: typer.Context,
        source: Annotated[str, typer.Option("--from", help="Estudio antiguo; solo se lee.")],
        project: Annotated[str, typer.Option("--project", help="Proyecto que lo recibe.")],
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra el informe sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Importa guiones, escenas, tipografía y voces guardadas del estudio antiguo."""
        return import_studio(source, project, context.obj, dry_run)

    @app.command("shadow-run")
    def shadow_run_command(
        context: typer.Context,
        source: Annotated[str, typer.Option("--from", help="Carpeta antigua; solo se lee.")],
        project: Annotated[str, typer.Option("--project", help="Proyecto de esa carpeta.")],
        account: Annotated[str, typer.Option("--account", help="Cuenta, apagada en mcc.")],
        at: Annotated[str, typer.Option("--at", help="Hora de la rutina, hoy: `20:48`.")],
    ) -> CommandResult:
        """Importa y anota qué publicaría mcc a la hora de la rutina. No publica ni usa la red."""
        return shadow_run(ShadowOrder(source, project, account, at, context.obj))

    return app
