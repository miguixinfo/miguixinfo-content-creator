"""`mcc metrics`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.metrics.application.collect import Order
from mcc.shared.api import Actor, CommandResult


def metrics_app(
    plan: Callable[[str], CommandResult], collect: Callable[[Order], CommandResult]
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Resultados de lo publicado.")

    @app.callback()
    def group() -> None:
        """Resultados de lo publicado."""

    @app.command("collect")
    def collect_command(
        context: typer.Context,
        account_id: Annotated[str, typer.Option("--account", help="Cuenta que se mide.")],
        execute: Annotated[
            bool, typer.Option("--execute", help="Pregunta a la red y anota las mediciones.")
        ] = False,
        actor: Annotated[Actor, typer.Option("--actor", help="Quién pide el cambio.")] = (
            Actor.AGENT
        ),
    ) -> CommandResult:
        """Mide lo publicado hace 2, 7 y 28 días. Sin `--execute` solo enseña qué mediría."""
        if not execute:
            return plan(account_id)
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return collect(Order(account_id, actor, request_id))

    return app
