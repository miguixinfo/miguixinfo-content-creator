"""`mcc video`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import Actor, CommandResult
from mcc.workspace.application.permissions import Order
from mcc.workspace.application.videos import Fact
from mcc.workspace.domain.approval import Approver
from mcc.workspace.domain.index import DEFAULT_LIMIT, MAX_LIMIT, Query
from mcc.workspace.domain.video import Aspect, LengthClass, NewVideo, VideoKind, VideoStatus

VideoId = Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")]
ProjectId = Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")]
Author = Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")]


def video_app(
    create: Callable[[Order, NewVideo], CommandResult],
    show: Callable[[str, str], CommandResult],
    transition: Callable[[Order, str, VideoStatus], CommandResult],
    add_fact: Callable[[Order, str, Fact], CommandResult],
    set_hypothesis: Callable[[Order, str, str, str], CommandResult],
    # Whether it is a reserve from now on.
    set_reserve: Callable[[Order, str, bool], CommandResult],
    approve: Callable[[Order, str, str, Approver, str | None], CommandResult],
    reject: Callable[[Order, str, str], CommandResult],
    list_videos: Callable[[Query, str | None], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Vídeos de un proyecto.")

    @app.callback()
    def group() -> None:
        """Vídeos de un proyecto."""

    @app.command("create")
    def create_command(
        context: typer.Context,
        slug: Annotated[str, typer.Argument(help="Nombre corto en kebab-case.")],
        project_id: ProjectId,
        date: Annotated[
            str | None,
            typer.Option("--date", help="Día de la carpeta, AAAAMMDD; si falta, hoy en Madrid."),
        ] = None,
        title: Annotated[
            str | None, typer.Option("--title", help="Título; si falta, el nombre corto.")
        ] = None,
        kind: Annotated[
            VideoKind | None, typer.Option("--kind", help="Obligatorio en un proyecto mixed.")
        ] = None,
        length_class: Annotated[
            LengthClass, typer.Option("--length-class", help="Duración.")
        ] = LengthClass.SHORT,
        aspect: Annotated[
            Aspect | None, typer.Option("--aspect", help="Formato; si falta, según la duración.")
        ] = None,
        learning_id: Annotated[
            str | None, typer.Option("--learning-id", help="Aprendizaje que se prueba.")
        ] = None,
        variable: Annotated[
            str | None, typer.Option("--variable", help="Lo único que cambia en la prueba.")
        ] = None,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Crea un vídeo como idea, en su carpeta."""
        new = NewVideo(
            project_id,
            slug,
            date,
            title,
            None if kind is None else kind.value,
            length_class.value,
            None if aspect is None else aspect.value,
            learning_id,
            variable,
        )
        return create(Order(project_id, actor, _request_id(context), dry_run), new)

    @app.command("list")
    def list_command(
        project_id: Annotated[
            str | None, typer.Option("--project", help="Solo los de este proyecto.")
        ] = None,
        account_id: Annotated[
            str | None, typer.Option("--account", help="Solo los que publica esta cuenta.")
        ] = None,
        status: Annotated[
            VideoStatus | None, typer.Option("--status", help="Solo los de este estado.")
        ] = None,
        limit: Annotated[
            int, typer.Option("--limit", min=1, max=MAX_LIMIT, help="Vídeos por página.")
        ] = DEFAULT_LIMIT,
        cursor: Annotated[
            str | None, typer.Option("--cursor", help="`next_cursor` de la página anterior.")
        ] = None,
    ) -> CommandResult:
        """Lista los vídeos que cumplen todos los filtros."""
        wanted = None if status is None else status.value
        return list_videos(Query(project_id, account_id, wanted, limit=limit), cursor)

    @app.command("show")
    def show_command(video_id: VideoId, project_id: ProjectId) -> CommandResult:
        """Muestra un vídeo."""
        return show(project_id, video_id)

    @app.command("transition")
    def transition_command(
        context: typer.Context,
        video_id: VideoId,
        status: Annotated[VideoStatus, typer.Argument(help="Estado de destino.")],
        project_id: ProjectId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Pasa un vídeo a otro estado, si la tabla lo permite."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return transition(order, video_id, status)

    @app.command("archive")
    def archive_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Archiva un vídeo aprobado o rechazado, sin borrar nada."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return transition(order, video_id, VideoStatus.ARCHIVED)

    @app.command("set-hypothesis")
    def set_hypothesis_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        learning_id: Annotated[
            str, typer.Option("--learning-id", help="Aprendizaje que se prueba.")
        ],
        variable: Annotated[str, typer.Option("--variable", help="Lo único que cambia.")],
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Registra la hipótesis de un vídeo que aún es una idea."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return set_hypothesis(order, video_id, learning_id, variable)

    @app.command("set-reserve")
    def set_reserve_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        off: Annotated[bool, typer.Option("--off", help="Deja de ser reserva.")] = False,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Marca un vídeo como reserva para un día sin publicación. No autoriza a publicarlo."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return set_reserve(order, video_id, not off)

    @app.command("add-fact")
    def add_fact_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        claim: Annotated[str, typer.Option("--claim", help="Lo que se afirma.")],
        url: Annotated[list[str] | None, typer.Option("--url", help="Fuente; repetible.")] = None,
        date: Annotated[
            list[str] | None,
            typer.Option("--date", help="Fecha con zona de cada fuente, en el mismo orden."),
        ] = None,
        checked_by: Annotated[
            str | None, typer.Option("--checked-by", help="Quién lo contrastó.")
        ] = None,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Registra un dato del guion con sus fuentes y fechas."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        fact = Fact(claim, tuple(url or ()), tuple(date or ()), checked_by)
        return add_fact(order, video_id, fact)

    @app.command("approve")
    def approve_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        render_id: Annotated[
            str, typer.Option("--render", help="`rnd_…` del render final que se ha visto.")
        ],
        approver: Annotated[Approver, typer.Option("--by", help="De quién es el permiso.")],
        source: Annotated[
            str | None, typer.Option("--source", help="Dónde lo dio Miguel; con `owner`.")
        ] = None,
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Aprueba el render final que se ha visto de un vídeo en revisión."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return approve(order, video_id, render_id, approver, source)

    @app.command("reject")
    def reject_command(
        context: typer.Context,
        video_id: VideoId,
        project_id: ProjectId,
        reason: Annotated[str, typer.Option("--reason", help="Por qué se rechaza.")],
        actor: Author = Actor.AGENT,
        dry_run: DryRun = False,
    ) -> CommandResult:
        """Rechaza un vídeo en revisión, con su motivo."""
        order = Order(project_id, actor, _request_id(context), dry_run)
        return reject(order, video_id, reason)

    return app


def _request_id(context: typer.Context) -> str:
    """The one of the envelope, which the runner leaves in the context."""
    request_id = context.find_root().obj
    assert isinstance(request_id, str)
    return request_id
