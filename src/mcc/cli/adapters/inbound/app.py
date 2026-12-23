"""The root Typer application."""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from mcc.cli.application.doctor import DEFAULT_PROFILE
from mcc.shared.api import CommandResult


def build_app(
    report_version: Callable[[], CommandResult],
    export_schemas: Callable[[Path], CommandResult],
    doctor: Callable[[str], CommandResult],
) -> typer.Typer:
    app = typer.Typer(
        add_completion=False,
        pretty_exceptions_enable=False,
        rich_markup_mode=None,
    )

    @app.callback(invoke_without_command=True)
    def root(
        context: typer.Context,
        version: Annotated[
            bool, typer.Option("--version", help="Muestra la versión instalada.")
        ] = False,
        human: Annotated[
            bool, typer.Option("--human", help="Escribe texto en lugar del sobre JSON.")
        ] = False,
    ) -> CommandResult | None:
        """Orden única de miguixinfo-content-creator."""
        # `human` is read by the runner before parsing; it is declared here for --help.
        if version and context.invoked_subcommand is None:
            return report_version()
        if version or context.invoked_subcommand is None:
            raise typer.BadParameter("expected either --version or a command")
        return None

    @app.command("doctor")
    def check_environment(
        profile: Annotated[
            str, typer.Option("--profile", help="Perfil de comprobaciones.")
        ] = DEFAULT_PROFILE,
    ) -> CommandResult:
        """Comprueba el entorno y dice cómo instalar lo que falte."""
        return doctor(profile)

    schema = typer.Typer(rich_markup_mode=None, help="Contratos versionados de la CLI.")
    app.add_typer(schema, name="schema")

    @schema.callback()
    def schema_group() -> None:
        """Contratos versionados de la CLI."""

    @schema.command()
    def export(
        directory: Annotated[
            Path, typer.Option("--dir", help="Carpeta de destino de los esquemas.")
        ] = Path("schemas"),
    ) -> CommandResult:
        """Genera el esquema del sobre y el catálogo de errores."""
        return export_schemas(directory)

    return app
