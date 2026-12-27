"""`mcc project`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import Actor, CommandResult
from mcc.workspace.application.permissions import Order
from mcc.workspace.domain.permissions import Mode
from mcc.workspace.domain.project import DEFAULT_LANGUAGE, Kind, NewProject, Status

ProjectId = Annotated[str, typer.Argument(help="Identificador en kebab-case.")]
# The options that every change of state takes.
Author = Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")]
AccountId = Annotated[str, typer.Argument(help="Identificador de la cuenta.")]
Source = Annotated[str, typer.Option("--source", help="Mensaje de Miguel que lo decide.")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")]


def project_app(
    create: Callable[[NewProject, bool], CommandResult],
    list_all: Callable[[], CommandResult],
    show: Callable[[str], CommandResult],
    validate: Callable[[str | None], CommandResult],
    change: Callable[[str, Status, Actor, str, bool], CommandResult],
    add_account: Callable[[Order, str], CommandResult],
    authorize: Callable[[Order, str, Mode | None, list[str], bool, str], CommandResult],
    set_budget: Callable[[Order, str, str, float, float, str], CommandResult],
    set_sync: Callable[[Order, str | None, bool, bool, str | None], CommandResult],
    set_cleanup: Callable[[Order, str], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Proyectos del almacén.")

    @app.callback()
    def group() -> None:
        """Proyectos del almacén."""

    @app.command("create")
    def create_command(
        project_id: ProjectId,
        kind: Annotated[Kind, typer.Option("--kind", help="Tipo de material.")],
        name: Annotated[
            str | None, typer.Option("--name", help="Nombre; si falta, el identificador.")
        ] = None,
        niche: Annotated[str | None, typer.Option("--niche", help="Nicho.")] = None,
        language: Annotated[str, typer.Option("--language", help="Idioma.")] = DEFAULT_LANGUAGE,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra lo que crearía sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Crea un proyecto y, la primera vez, identifica el almacén."""
        new = NewProject(
            project_id, project_id if name is None else name, kind.value, niche, language
        )
        return create(new, dry_run)

    @app.command("list")
    def list_command() -> CommandResult:
        """Lista los proyectos."""
        return list_all()

    @app.command("show")
    def show_command(project_id: ProjectId) -> CommandResult:
        """Muestra la configuración de un proyecto."""
        return show(project_id)

    @app.command("validate")
    def validate_command(
        project_id: Annotated[
            str | None, typer.Argument(help="Un proyecto; si falta, todos.")
        ] = None,
    ) -> CommandResult:
        """Comprueba los manifiestos sin modificarlos."""
        return validate(project_id)

    @app.command("pause")
    def pause_command(
        context: typer.Context,
        project_id: ProjectId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Pausa un proyecto: no podrá enviar nada."""
        return change(project_id, Status.PAUSED, actor, _request_id(context), dry_run)

    @app.command("resume")
    def resume_command(
        context: typer.Context,
        project_id: ProjectId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Reactiva un proyecto en pausa."""
        return change(project_id, Status.ACTIVE, actor, _request_id(context), dry_run)

    @app.command("archive")
    def archive_command(
        context: typer.Context,
        project_id: ProjectId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Archiva un proyecto sin borrar nada; no se puede deshacer."""
        return change(project_id, Status.ARCHIVED, actor, _request_id(context), dry_run)

    @app.command("add-account")
    def add_account_command(
        context: typer.Context,
        project_id: ProjectId,
        account_id: AccountId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Asocia una cuenta en la que el proyecto publica."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return add_account(order, account_id)

    @app.command("authorize")
    def authorize_command(
        context: typer.Context,
        project_id: ProjectId,
        account_id: AccountId,
        source: Source,
        mode: Annotated[Mode | None, typer.Option("--mode", help="Alcance del permiso.")] = None,
        formats: Annotated[
            list[str] | None,
            typer.Option("--format", help="Formato que cubre; repetible. Si falta, todos."),
        ] = None,
        revoking: Annotated[
            bool, typer.Option("--revoke", help="Retira la autorización vigente.")
        ] = False,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Registra o retira la autorización de Miguel para publicar en una cuenta."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return authorize(order, account_id, mode, formats or [], revoking, source)

    @app.command("set-budget")
    def set_budget_command(
        context: typer.Context,
        project_id: ProjectId,
        provider: Annotated[str, typer.Option("--provider", help="Servicio.")],
        unit: Annotated[str, typer.Option("--unit", help="Unidad, como credits o usd.")],
        daily: Annotated[float, typer.Option("--daily", help="Tope al día.")],
        monthly: Annotated[float, typer.Option("--monthly", help="Tope al mes.")],
        source: Source,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Registra el tope de gasto de un servicio."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return set_budget(order, provider, unit, daily, monthly, source)

    @app.command("set-sync")
    def set_sync_command(
        context: typer.Context,
        project_id: ProjectId,
        remote: Annotated[
            str | None, typer.Option("--remote", help="Remoto y carpeta: <nombre>:<carpeta>.")
        ] = None,
        include_raw: Annotated[
            bool, typer.Option("--include-raw", help="Sube también los originales.")
        ] = False,
        source: Annotated[
            str | None,
            typer.Option("--source", help="Mensaje de Miguel que decide subir los originales."),
        ] = None,
        off: Annotated[bool, typer.Option("--off", help="Desconecta el proyecto.")] = False,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Conecta un proyecto con su copia en la nube, o lo desconecta."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return set_sync(order, remote, include_raw, off, source)

    @app.command("set-cleanup")
    def set_cleanup_command(
        context: typer.Context,
        project_id: ProjectId,
        after_days: Annotated[
            str,
            typer.Option("--after-days", help="Días tras publicar, 1 o más (por defecto 14)."),
        ],
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Cambia a los cuántos días se recomienda quitar de la nube un vídeo publicado."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return set_cleanup(order, after_days)

    return app


def _request_id(context: typer.Context) -> str:
    """The one of the envelope, which the runner leaves in the context."""
    request_id = context.find_root().obj
    assert isinstance(request_id, str)
    return request_id
