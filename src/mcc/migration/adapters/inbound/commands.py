"""`mcc migrate`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.migration.application.export_registry import ExportOrder
from mcc.migration.application.relief_check import CheckOrder
from mcc.migration.application.shadow import ShadowOrder
from mcc.migration.application.shadow_report import ReportOrder
from mcc.shared.api import Actor, CommandResult


def migrate_app(
    import_legacy: Callable[[str, str, bool, bool], CommandResult],
    import_studio: Callable[[str, str, str, bool], CommandResult],
    shadow_run: Callable[[ShadowOrder], CommandResult],
    shadow_report: Callable[[ReportOrder], CommandResult],
    export_registry: Callable[[ExportOrder], CommandResult],
    relief_check: Callable[[CheckOrder], CommandResult],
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

    @app.command("shadow-report")
    def shadow_report_command(
        source: Annotated[str, typer.Option("--from", help="Carpeta antigua; solo se lee.")],
        project: Annotated[str, typer.Option("--project", help="Proyecto de esa carpeta.")],
        account: Annotated[str, typer.Option("--account", help="Cuenta que se ensaya.")],
        at: Annotated[
            list[str],
            typer.Option("--at", help="Hora de la rutina; repetible, una por cada ensayo del día."),
        ],
        since: Annotated[
            str | None, typer.Option("--since", help="Primer día; si falta, el primer ensayo.")
        ] = None,
        explain: Annotated[
            str | None, typer.Option("--explain", help="`id` de la diferencia que se explica.")
        ] = None,
        reason: Annotated[
            str | None, typer.Option("--reason", help="Por qué esa diferencia está bien.")
        ] = None,
        actor: Annotated[Actor, typer.Option("--actor", help="Quién la explica.")] = Actor.AGENT,
    ) -> CommandResult:
        """Compara cada día ensayado, hasta ayer, con lo que publicó la rutina antigua."""
        order = ReportOrder(source, project, account, tuple(at), since, explain, reason, actor)
        return shadow_report(order)

    @app.command("export-registry")
    def export_registry_command(
        source: Annotated[str, typer.Option("--from", help="Carpeta antigua; solo se lee.")],
        project: Annotated[str, typer.Option("--project", help="Proyecto de esa carpeta.")],
        account: Annotated[str, typer.Option("--account", help="Cuenta que vuelve atrás.")],
        target: Annotated[
            str, typer.Option("--to", help="Archivo nuevo, fuera de la carpeta antigua.")
        ],
    ) -> CommandResult:
        """Escribe el registro antiguo con todo lo que mcc envió o pudo enviar."""
        return export_registry(ExportOrder(source, project, account, target))

    @app.command("relief-check")
    def relief_check_command(
        context: typer.Context,
        source: Annotated[str, typer.Option("--from", help="Carpeta antigua; solo se lee.")],
        project: Annotated[str, typer.Option("--project", help="Proyecto de esa carpeta.")],
        account: Annotated[str, typer.Option("--account", help="Cuenta, apagada en mcc.")],
        at: Annotated[
            list[str], typer.Option("--at", help="Hora de la rutina; repetible, como en el ensayo.")
        ],
        done: Annotated[
            list[str] | None,
            typer.Option("--done", help="`criterio=referencia` de lo que mcc no mide; repetible."),
        ] = None,
        actor: Annotated[Actor, typer.Option("--actor", help="Quién lo comprueba.")] = Actor.AGENT,
    ) -> CommandResult:
        """Dice, criterio a criterio, si la cuenta puede pasar a mcc. No enciende nada."""
        order = CheckOrder(
            source, project, account, tuple(at), tuple(done or ()), actor, context.obj
        )
        return relief_check(order)

    return app
