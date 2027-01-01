"""The orders of the studio inside `mcc video`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import USAGE_ERROR, Actor, CommandError, CommandResult
from mcc.studio.domain.frames import Reviewer


def add_compose(app: typer.Typer, compose: Callable[[str, str, bool], CommandResult]) -> None:
    @app.command("compose")
    def compose_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Comprueba y da la huella sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Monta la composición en la carpeta de trabajo y devuelve su huella."""
        return compose(project_id, video_id, dry_run)


def add_frames(
    app: typer.Typer,
    sheet: Callable[[str, str, list[float], bool], CommandResult],
    review: Callable[[str, str, list[str], Reviewer, bool], CommandResult],
) -> None:
    @app.command("frames")
    def frames_command(
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        at: Annotated[
            list[float] | None,
            typer.Option("--at", help="Segundo que mirar, repetible; sin él, uno por frase."),
        ] = None,
        reviewed_by: Annotated[
            Reviewer | None, typer.Option("--reviewed-by", help="Anota quién ha mirado la hoja.")
        ] = None,
        sheet_files: Annotated[
            list[str] | None,
            typer.Option("--sheet", help="La hoja mirada, como `qa/sheet-v001.jpg`; repetible."),
        ] = None,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Comprueba sin dibujar ni escribir.")
        ] = False,
    ) -> CommandResult:
        """Hace la hoja de fotogramas de la composición, o anota que se ha revisado."""
        if reviewed_by is None and not sheet_files:
            return sheet(project_id, video_id, at or [], dry_run)
        if reviewed_by is None or not sheet_files or at:
            reason = "`--reviewed-by` y `--sheet` van juntos y sin `--at`."
            raise CommandError(
                USAGE_ERROR,
                "Uso incorrecto de la orden.",
                reason,
                details={"reason": reason},
            )
        return review(project_id, video_id, sheet_files, reviewed_by, dry_run)


def add_render(
    app: typer.Typer, render: Callable[[str, str, str, Actor, bool, bool], CommandResult]
) -> None:
    @app.command("render")
    def render_command(
        context: typer.Context,
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        preview: Annotated[
            bool,
            typer.Option("--preview", help="Vista previa rápida: sin hoja y sin mover el estado."),
        ] = False,
        actor: Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")] = (
            Actor.AGENT
        ),
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Comprueba sin renderizar ni escribir.")
        ] = False,
    ) -> CommandResult:
        """Renderiza el vídeo, lo comprueba y lo guarda como una versión nueva."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return render(project_id, video_id, request_id, actor, preview, dry_run)


def add_trim(
    app: typer.Typer,
    trim: Callable[[str, str, str, Actor, str, float, float, bool], CommandResult],
) -> None:
    @app.command("trim")
    def trim_command(
        context: typer.Context,
        video_id: Annotated[str, typer.Argument(help="Identificador `vid_…` del vídeo.")],
        project_id: Annotated[str, typer.Option("--project", help="Proyecto del vídeo.")],
        render_id: Annotated[
            str, typer.Option("--render", help="La última versión final, `rnd_…`.")
        ],
        in_s: Annotated[float, typer.Option("--in", help="Segundo en que empieza.")],
        out_s: Annotated[float, typer.Option("--out", help="Segundo en que acaba.")],
        actor: Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")] = (
            Actor.AGENT
        ),
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Comprueba sin recortar ni escribir.")
        ] = False,
    ) -> CommandResult:
        """Guarda un tramo de la última versión final como otra versión."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return trim(project_id, video_id, request_id, actor, render_id, in_s, out_s, dry_run)
