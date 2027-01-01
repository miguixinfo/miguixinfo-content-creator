"""`mcc publish` and `mcc queue`."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import typer

from mcc.publishing.application.draft import Order
from mcc.publishing.application.switch import EnableOrder
from mcc.publishing.domain.publication import Draft, Privacy
from mcc.shared.api import USAGE_ERROR, Actor, CommandError, CommandResult

Video = Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")]
Project = Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")]
Account = Annotated[str, typer.Option("--account", help="Cuenta de destino.")]
By = Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")]


@dataclass(frozen=True)
class Operations:
    draft: Callable[[Order, Draft], CommandResult]
    # The time with its offset, and where the confirmation for another account came from.
    schedule: Callable[[Order, str, str | None], CommandResult]
    unschedule: Callable[[Order], CommandResult]
    preflight: Callable[[str, str, str], CommandResult]
    # A dry run is the lack of `--execute`.
    rehearse: Callable[[Order], CommandResult]
    # Whether somebody confirms that it did not go out, and where.
    reconcile: Callable[[Order, bool, str | None], CommandResult]
    enable: Callable[[EnableOrder], CommandResult]
    disable: Callable[[str, Actor, str], CommandResult]


def _order(
    context: typer.Context,
    project_id: str,
    video_id: str,
    account_id: str,
    actor: Actor,
    dry_run: bool,
) -> Order:
    return Order(project_id, video_id, account_id, actor, _request(context), dry_run)


def _request(context: typer.Context) -> str:
    request_id = context.find_root().obj
    assert isinstance(request_id, str)
    return request_id


def publish_app(operations: Operations) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Publicaciones de un vídeo.")

    @app.callback()
    def group() -> None:
        """Publicaciones de un vídeo."""

    @app.command("draft")
    def draft_command(
        context: typer.Context,
        video_id: Video,
        project_id: Project,
        account_id: Account,
        caption: Annotated[str, typer.Option("--caption", help="Texto de la publicación.")],
        title: Annotated[str | None, typer.Option("--title", help="Título.")] = None,
        privacy: Annotated[Privacy | None, typer.Option("--privacy", help="Privacidad.")] = None,
        cover_at_s: Annotated[
            float | None, typer.Option("--cover-at", help="Segundo de la portada.")
        ] = None,
        ai_label: Annotated[
            bool | None,
            typer.Option("--ai-label/--no-ai-label", help="Etiqueta de contenido de IA."),
        ] = None,
        actor: By = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Guarda el texto y las opciones de un vídeo aprobado para una cuenta."""
        order = _order(context, project_id, video_id, account_id, actor, dry_run)
        value = None if privacy is None else privacy.value
        return operations.draft(order, Draft(caption, title, value, ai_label, cover_at_s))

    @app.command("schedule")
    def schedule_command(
        context: typer.Context,
        video_id: Video,
        project_id: Project,
        account_id: Account,
        at: Annotated[str, typer.Option("--at", help="Hora con desfase horario.")],
        source: Annotated[
            str | None,
            typer.Option("--source", help="Confirmación de usar el archivo en otra cuenta."),
        ] = None,
        actor: By = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Fija la hora de una publicación que cumple las reglas. No la envía."""
        order = _order(context, project_id, video_id, account_id, actor, dry_run)
        return operations.schedule(order, at, source)

    @app.command("unschedule")
    def unschedule_command(
        context: typer.Context,
        video_id: Video,
        project_id: Project,
        account_id: Account,
        actor: By = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Retira la hora: la publicación vuelve a borrador."""
        order = _order(context, project_id, video_id, account_id, actor, dry_run)
        return operations.unschedule(order)

    @app.command("preflight")
    def preflight_command(
        context: typer.Context,
        video_id: Video,
        project_id: Project,
        account_id: Account,
        upload: Annotated[
            bool, typer.Option("--upload", help="Ensaya también la subida, sin publicar.")
        ] = False,
        execute: Annotated[
            bool, typer.Option("--execute", help="Con `--upload`: sube el archivo de verdad.")
        ] = False,
        actor: By = Actor.AGENT,
    ) -> CommandResult:
        """Enseña todo lo que impediría enviar. Solo usa la red con `--upload --execute`."""
        if execute and not upload:
            raise CommandError(
                USAGE_ERROR, "`--execute` solo vale con `--upload`.", "Añade `--upload`."
            )
        if upload:
            order = _order(context, project_id, video_id, account_id, actor, not execute)
            return operations.rehearse(order)
        return operations.preflight(project_id, video_id, account_id)

    @app.command("enable")
    def enable_command(
        context: typer.Context,
        account_id: Annotated[str, typer.Option("--account", help="Cuenta que se enciende.")],
        source: Annotated[
            str | None, typer.Option("--source", help="Mensaje en el que Miguel lo decide.")
        ] = None,
        execute: Annotated[
            bool, typer.Option("--execute", help="La enciende; sin ella, solo dice qué falta.")
        ] = False,
        actor: By = Actor.AGENT,
    ) -> CommandResult:
        """Hace que mcc publique en una cuenta. Solo con la decisión de Miguel."""
        order = EnableOrder(account_id, source, actor, _request(context), execute)
        return operations.enable(order)

    @app.command("disable")
    def disable_command(
        context: typer.Context,
        account_id: Annotated[str, typer.Option("--account", help="Cuenta que se apaga.")],
        actor: By = Actor.AGENT,
    ) -> CommandResult:
        """Apaga una cuenta en el acto, sin pedir ni comprobar nada."""
        return operations.disable(account_id, actor, _request(context))

    @app.command("reconcile")
    def reconcile_command(
        context: typer.Context,
        video_id: Video,
        project_id: Project,
        account_id: Account,
        execute: Annotated[
            bool, typer.Option("--execute", help="Mira en la cuenta y escribe el resultado.")
        ] = False,
        not_published: Annotated[
            bool, typer.Option("--not-published", help="Alguien ha comprobado que no salió.")
        ] = False,
        source: Annotated[
            str | None, typer.Option("--source", help="Mensaje en el que lo confirma.")
        ] = None,
        actor: By = Actor.AGENT,
    ) -> CommandResult:
        """Cierra un envío dudoso mirando si está en la cuenta. Nunca publica."""
        order = _order(context, project_id, video_id, account_id, actor, not execute)
        return operations.reconcile(order, not_published, source)

    return app


def queue_app(
    list_queue: Callable[[str], CommandResult],
    plan: Callable[[str], CommandResult],
    send: Callable[[str, Actor, str], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Cola de una cuenta.")

    @app.callback()
    def group() -> None:
        """Cola de una cuenta."""

    @app.command("list")
    def list_command(account_id: Account) -> CommandResult:
        """Enseña lo programado, por orden, y lo que está sin confirmar."""
        return list_queue(account_id)

    @app.command("tick")
    def tick_command(
        context: typer.Context,
        account_id: Account,
        execute: Annotated[
            bool,
            typer.Option("--execute", help="Publica de verdad. Puede tardar más de 10 minutos."),
        ] = False,
        actor: By = Actor.AGENT,
    ) -> CommandResult:
        """Publica como mucho una publicación vencida. Sin `--execute` solo enseña cuál."""
        if not execute:
            return plan(account_id)
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return send(account_id, actor, request_id)

    return app
