"""`mcc publish`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.publishing.application.draft import Order
from mcc.publishing.domain.publication import Draft, Privacy
from mcc.shared.api import Actor, CommandResult


def publish_app(draft: Callable[[Order, Draft], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Publicaciones de un vídeo.")

    @app.callback()
    def group() -> None:
        """Publicaciones de un vídeo."""

    @app.command("draft")
    def draft_command(
        context: typer.Context,
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        account_id: Annotated[str, typer.Option("--account", help="Cuenta de destino.")],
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
        actor: Annotated[
            Actor, typer.Option("--actor", help="Quién pide el cambio.")
        ] = Actor.AGENT,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Guarda el texto y las opciones de un vídeo aprobado para una cuenta."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        order = Order(project_id, video_id, account_id, actor, request_id, dry_run)
        value = None if privacy is None else privacy.value
        return draft(order, Draft(caption, title, value, ai_label, cover_at_s))

    return app
