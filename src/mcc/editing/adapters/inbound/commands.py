"""`mcc media`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.editing.application.ingest import Order
from mcc.shared.api import Actor, CommandResult

Project = Annotated[str, typer.Option("--project", help="Proyecto de los clips.")]


def media_app(
    ingest: Callable[[Order, bool], CommandResult], verify: Callable[[str], CommandResult]
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Material real.")

    @app.callback()
    def group() -> None:
        """Material real."""

    @app.command("ingest")
    def ingest_command(
        context: typer.Context,
        folder: Annotated[str, typer.Argument(help="Carpeta de los clips; solo se lee.")],
        project_id: Project,
        batch: Annotated[
            str | None,
            typer.Option("--batch", help="Nombre de la tanda; si no, el de la carpeta."),
        ] = None,
        execute: Annotated[
            bool, typer.Option("--execute", help="Copia, comprueba y registra los clips.")
        ] = False,
        reference: Annotated[
            str | None,
            typer.Option("--reference", help="Volumen donde se quedan: se registran sin copiar."),
        ] = None,
        actor: Annotated[Actor, typer.Option("--actor", help="Quién lo pide.")] = Actor.AGENT,
    ) -> CommandResult:
        """Enseña qué clips hay y qué queda fuera; con `--execute`, los registra."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return ingest(Order(project_id, folder, batch, reference, actor, request_id), execute)

    @app.command("verify")
    def verify_command(project_id: Project) -> CommandResult:
        """Comprueba que ningún original registrado falte ni haya cambiado; no escribe nada."""
        return verify(project_id)

    return app
