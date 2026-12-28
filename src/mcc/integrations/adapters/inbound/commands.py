"""`mcc budget` and `mcc integrations`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.integrations.application.generation import PlanOrder
from mcc.integrations.application.permits import PermitOrder
from mcc.integrations.domain.jobs import DEFAULT_WAIT_S
from mcc.shared.api import Actor, CommandResult

ProjectId = Annotated[str, typer.Option("--project", help="Proyecto.")]


def budget_app(
    status: Callable[[str], CommandResult],
    approve: Callable[[str, str, str, Actor, str, bool], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Gasto de los servicios de pago.")

    @app.callback()
    def group() -> None:
        """Gasto de los servicios de pago."""

    @app.command("status")
    def status_command(project: ProjectId) -> CommandResult:
        """Tope, gastado, reservado y lo que queda, del día y del mes."""
        return status(project)

    @app.command("approve")
    def approve_command(
        context: typer.Context,
        quote_id: Annotated[str, typer.Argument(help="Presupuesto `quo_…`.")],
        project: ProjectId,
        source: Annotated[str, typer.Option("--source", help="Mensaje de Miguel que lo decide.")],
        actor: Annotated[Actor, typer.Option("--actor", help="Quién lo registra.")] = Actor.AGENT,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Autoriza una sola operación de un presupuesto durante 24 horas."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return approve(project, quote_id, source, actor, request_id, dry_run)

    return app


Wait = Annotated[int, typer.Option("--wait", help="Segundos de espera a que termine, de 0 a 1800.")]


def integrations_app(
    list_all: Callable[[], CommandResult],
    validate: Callable[[], CommandResult],
    generate: Callable[[PlanOrder], CommandResult],
    resume: Callable[[str, str, int, bool, str], CommandResult],
    jobs: Callable[[str], CommandResult],
    allow_mcp: Callable[[PermitOrder], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Servicios declarados en `integrations/`.")

    @app.callback()
    def group() -> None:
        """Servicios declarados en `integrations/`."""

    @app.command("list")
    def list_command() -> CommandResult:
        """Qué declara cada carpeta y si se puede usar en esta máquina."""
        return list_all()

    @app.command("validate")
    def validate_command() -> CommandResult:
        """Comprueba cada carpeta: declaración, adaptador y tests, sin ejecutar su código."""
        return validate()

    @app.command("generate")
    def generate_command(
        context: typer.Context,
        integration_id: Annotated[str, typer.Argument(help="Carpeta de `integrations/`.")],
        project: ProjectId,
        capability: Annotated[str, typer.Option("--capability", help="Operación declarada.")],
        model: Annotated[str, typer.Option("--model", help="Modelo del servicio.")],
        prompt_file: Annotated[str, typer.Option("--prompt-file", help="Texto de la petición.")],
        param: Annotated[
            list[str] | None, typer.Option("--param", help="`clave=valor`; se puede repetir.")
        ] = None,
        max_cost: Annotated[
            float | None,
            typer.Option("--max-cost", help="Lo máximo que puede costar, en su unidad."),
        ] = None,
        again: Annotated[
            bool, typer.Option("--again", help="Pedir otra vez lo ya pedido, pagando.")
        ] = False,
        wait: Wait = DEFAULT_WAIT_S,
        execute: Annotated[bool, typer.Option("--execute", help="Pide y paga.")] = False,
    ) -> CommandResult:
        """Cuánto costaría y cuánto queda del presupuesto; con `--execute`, lo pide una vez."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return generate(
            PlanOrder(
                project,
                integration_id,
                capability,
                model,
                prompt_file,
                param or [],
                max_cost,
                execute,
                again,
                wait,
                request_id,
            )
        )

    @app.command("resume")
    def resume_command(
        context: typer.Context,
        job_id: Annotated[str, typer.Argument(help="Trabajo `gen_…`.")],
        project: ProjectId,
        wait: Wait = DEFAULT_WAIT_S,
        execute: Annotated[
            bool, typer.Option("--execute", help="Pregunta al proveedor y anota.")
        ] = False,
    ) -> CommandResult:
        """Sigue un trabajo ya pedido, sin volver a pagarlo."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return resume(project, job_id, wait, execute, request_id)

    @app.command("jobs")
    def jobs_command(project: ProjectId) -> CommandResult:
        """Los trabajos de pago de un proyecto y lo que ha costado cada uno."""
        return jobs(project)

    @app.command("allow-mcp")
    def allow_mcp_command(
        context: typer.Context,
        integration_id: Annotated[str, typer.Argument(help="Carpeta de `integrations/`.")],
        project: ProjectId,
        tool: Annotated[str, typer.Option("--tool", help="Herramienta, sin `mcp__…__`.")],
        max_cost: Annotated[
            float,
            typer.Option("--max-cost", help="Lo que se cuenta como gastado, en su unidad."),
        ],
        execute: Annotated[bool, typer.Option("--execute", help="Gasta y permite.")] = False,
    ) -> CommandResult:
        """Permite una sola llamada a un MCP de pago durante 15 minutos."""
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return allow_mcp(PermitOrder(project, integration_id, tool, max_cost, execute, request_id))

    return app
