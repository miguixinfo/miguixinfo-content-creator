"""`mcc script`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import USAGE_ERROR, CommandError, CommandResult
from mcc.voice.domain.review import MAX_TAKES


def script_app(validate: Callable[[str, str], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Guion de un vídeo.")

    @app.callback()
    def group() -> None:
        """Guion de un vídeo."""

    @app.command("validate")
    def validate_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
    ) -> CommandResult:
        """Comprueba `script.json` y señala el campo que falla."""
        return validate(project_id, video_id)

    return app


def voice_app(
    take: Callable[[str, str, str, bool, int | None], CommandResult],
    review: Callable[[str, str, bool], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Voz de un vídeo.")

    @app.callback()
    def group() -> None:
        """Voz de un vídeo."""

    @app.command("take")
    def take_command(
        context: typer.Context,
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        execute: Annotated[
            bool, typer.Option("--execute", help="Pide lo que falta y escribe la voz.")
        ] = False,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Solo el plan, como sin `--execute`.")
        ] = False,
        max_takes: Annotated[
            int | None,
            typer.Option(
                "--max-takes",
                help="Tomas como mucho, de 1 a 3. Sin ella, 3 (1 en un vídeo importado).",
            ),
        ] = None,
    ) -> CommandResult:
        """Enseña qué hay guardado y el peor caso; con `--execute`, deja una voz revisada."""
        if execute and dry_run:
            reason = "`--execute` y `--dry-run` se contradicen."
            raise CommandError(
                USAGE_ERROR, reason, "Deja solo una de las dos.", details={"reason": reason}
            )
        if max_takes is not None and not 1 <= max_takes <= MAX_TAKES:
            reason = f"`--max-takes` va de 1 a {MAX_TAKES}."
            raise CommandError(
                USAGE_ERROR,
                reason,
                "Sin ella son tres, y una en un vídeo importado.",
                details={"reason": reason},
            )
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return take(project_id, video_id, request_id, execute, max_takes)

    @app.command("review")
    def review_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Revisa sin escribir `review.json`.")
        ] = False,
    ) -> CommandResult:
        """Escucha la toma que hay y señala lo que no coincide con sus frases."""
        return review(project_id, video_id, dry_run)

    return app
