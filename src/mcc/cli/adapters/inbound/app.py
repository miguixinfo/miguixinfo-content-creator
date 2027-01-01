"""The root Typer application."""

from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Annotated

import typer
from typer.main import get_command

from mcc.cli.application.doctor import DEFAULT_PROFILE
from mcc.shared.api import CommandResult


def build_app(
    report_version: Callable[[], CommandResult],
    export_schemas: Callable[[Path], CommandResult],
    doctor: Callable[[str], CommandResult],
    status: Callable[[str], CommandResult],
    diagnose_integration: Callable[[str, bool], CommandResult],
    # The account, and whether to use the network.
    diagnose_account: Callable[[str, bool], CommandResult],
    lint_skills: Callable[[], CommandResult],
    modules: Mapping[str, typer.Typer],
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
            str | None,
            typer.Option("--profile", help=f"Perfil de comprobaciones ({DEFAULT_PROFILE})."),
        ] = None,
        integration: Annotated[
            str | None,
            typer.Option("--integration", help="Comprueba solo este servicio de `integrations/`."),
        ] = None,
        online: Annotated[
            bool,
            typer.Option(
                "--online",
                help="Con `--integration`: prueba si se llega a sus sitios. Con `--account`: "
                "prueba su credencial.",
            ),
        ] = False,
        account: Annotated[
            str | None,
            typer.Option("--account", help="Con `--online`: la cuenta cuya credencial se prueba."),
        ] = None,
        execute: Annotated[
            bool,
            typer.Option(
                "--execute", help="Con `--account`: hace la lectura y guarda lo que dice."
            ),
        ] = False,
    ) -> CommandResult:
        """Comprueba el entorno y dice cómo instalar lo que falte."""
        if account is not None:
            if not online or integration is not None or profile is not None:
                raise typer.BadParameter("--account necesita --online y no admite otro perfil")
            return diagnose_account(account, execute)
        if execute:
            raise typer.BadParameter("--execute necesita --account")
        if integration is None:
            if online:
                raise typer.BadParameter("--online necesita --integration o --account")
            return doctor(DEFAULT_PROFILE if profile is None else profile)
        if profile is not None:
            raise typer.BadParameter("--profile no se combina con --integration")
        return diagnose_integration(integration, online)

    @app.command("status")
    def project_status(
        project: Annotated[str, typer.Option("--project", help="Proyecto que se resume.")],
    ) -> CommandResult:
        """Resume la cola, las mediciones y el gasto de un proyecto, y lo que está en rojo."""
        return status(project)

    skills = typer.Typer(rich_markup_mode=None, help="Skills propias (mcc-*).")
    app.add_typer(skills, name="skills")

    @skills.callback()
    def skills_group() -> None:
        """Skills propias (mcc-*)."""

    @skills.command("lint")
    def lint() -> CommandResult:
        """Comprueba las skills propias y que las de terceros estén fijadas a un commit."""
        return lint_skills()

    # The command groups that each module brings.
    for name, group in modules.items():
        app.add_typer(group, name=name)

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


def command_paths(app: typer.Typer) -> frozenset[tuple[str, ...]]:
    """Every group and command of the application, as the words that name it."""

    def walk(node: object, path: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
        for name, child in getattr(node, "commands", {}).items():
            yield (*path, name)
            yield from walk(child, (*path, name))

    return frozenset(walk(get_command(app), ()))
