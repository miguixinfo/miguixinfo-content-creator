"""`mcc brain`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.brain.application.new_card import NewCard
from mcc.brain.domain.cards import GENERAL_TYPES, PROJECT_TYPES, CardType
from mcc.shared.api import CommandResult

Project = Annotated[str | None, typer.Option("--project", help="Fichas de un proyecto.")]
General = Annotated[bool, typer.Option("--general", help="Fichas generales, en brain/.")]


def brain_app(
    create: Callable[[NewCard, bool], CommandResult],
    index: Callable[[str | None, bool], CommandResult],
    context: Callable[[str, str | None], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Fichas de conocimiento.")

    @app.callback()
    def group() -> None:
        """Fichas de conocimiento."""

    @app.command("new")
    def new_command(
        card_type: Annotated[CardType, typer.Argument(help="Tipo de ficha.")],
        card_id: Annotated[str, typer.Argument(help="Identificador en kebab-case.")],
        summary: Annotated[str, typer.Option("--summary", help="Resumen en una línea.")],
        name: Annotated[
            str | None, typer.Option("--name", help="Nombre; si falta, el identificador.")
        ] = None,
        platform: Annotated[
            str | None, typer.Option("--platform", help="Red de un aprendizaje.")
        ] = None,
        niche: Annotated[
            str | None, typer.Option("--niche", help="Nicho de un aprendizaje.")
        ] = None,
        project: Project = None,
        general: General = False,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra lo que crearía sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Crea una ficha desde su plantilla."""
        _require_one_scope(project, general)
        types = GENERAL_TYPES if general else PROJECT_TYPES
        if card_type not in types:
            raise typer.BadParameter(f"This scope takes: {', '.join(types)}.")
        if card_type != CardType.LEARNING and (platform is not None or niche is not None):
            raise typer.BadParameter("--platform and --niche are only for a learning.")
        new = NewCard(
            card_type,
            card_id,
            card_id if name is None else name,
            summary,
            project,
            platform,
            niche,
        )
        return create(new, dry_run)

    @app.command("index")
    def index_command(
        project: Project = None,
        general: General = False,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra lo que escribiría sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Comprueba las fichas de un ámbito, las lista y escribe su INDEX.md."""
        _require_one_scope(project, general)
        return index(project, dry_run)

    @app.command("context")
    def context_command(
        project: Annotated[str, typer.Option("--project", help="Proyecto del que se pide.")],
        platform: Annotated[
            str | None,
            typer.Option("--platform", help="Red; si falta, las de las cuentas del proyecto."),
        ] = None,
    ) -> CommandResult:
        """Devuelve lo que se sabe para trabajar en un proyecto; no escribe nada."""
        return context(project, platform)

    return app


def _require_one_scope(project: str | None, general: bool) -> None:
    if (project is None) is not general:
        raise typer.BadParameter("Exactly one of --project or --general.")
