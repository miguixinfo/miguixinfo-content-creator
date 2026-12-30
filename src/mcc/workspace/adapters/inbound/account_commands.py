"""`mcc account`."""

from collections.abc import Callable, Mapping
from typing import Annotated

import typer

from mcc.shared.api import Actor, CommandResult
from mcc.workspace.application.accounts import LimitsOrder
from mcc.workspace.domain.permissions import NewAccount, Platform, Runner

AccountId = Annotated[str, typer.Argument(help="Identificador en kebab-case.")]


def account_app(
    create: Callable[[NewAccount, bool], CommandResult],
    show: Callable[[str], CommandResult],
    # Only the limits given; None empties one.
    set_limits: Callable[[LimitsOrder, Mapping[str, int | str | None]], CommandResult],
) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Cuentas del almacén.")

    @app.callback()
    def group() -> None:
        """Cuentas del almacén."""

    @app.command("create")
    def create_command(
        account_id: AccountId,
        platform: Annotated[Platform, typer.Option("--platform", help="Red.")],
        handle: Annotated[str, typer.Option("--handle", help="Nombre del perfil.")],
        timezone: Annotated[str, typer.Option("--timezone", help="Zona, como Europe/Madrid.")],
        credential_ref: Annotated[
            str,
            typer.Option("--credential-ref", help="Nombre de la credencial, nunca su valor."),
        ],
        runner: Annotated[
            Runner, typer.Option("--runner", help="Máquina que publicará.")
        ] = Runner.LOCAL,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra lo que crearía sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Crea una cuenta, con la publicación apagada."""
        new = NewAccount(account_id, platform.value, handle, timezone, credential_ref, runner.value)
        return create(new, dry_run)

    @app.command("show")
    def show_command(account_id: AccountId) -> CommandResult:
        """Muestra una cuenta."""
        return show(account_id)

    @app.command("set-limits")
    def set_limits_command(
        context: typer.Context,
        account_id: AccountId,
        max_per_day: Annotated[
            str | None, typer.Option("--max-per-day", help="Envíos al día, o `none` (1).")
        ] = None,
        stale_after_h: Annotated[
            str | None,
            typer.Option("--stale-after-h", help="Horas de retraso admitidas, o `none` (20)."),
        ] = None,
        reserve_after: Annotated[
            str | None,
            typer.Option(
                "--reserve-after", help="Hora local de la reserva, `HH:MM`, o `none`: sin reserva."
            ),
        ] = None,
        actor: Annotated[
            Actor, typer.Option("--actor", help="Quién pide el cambio.")
        ] = Actor.AGENT,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Muestra el cambio sin escribir.")
        ] = False,
    ) -> CommandResult:
        """Cambia los límites de una cuenta. No enciende la publicación ni la autoriza."""
        limits: dict[str, int | str | None] = {}
        for name, value in (("max_per_day", max_per_day), ("stale_after_h", stale_after_h)):
            if value is not None:
                limits[name] = None if value == "none" else _number(name, value)
        if reserve_after is not None:
            limits["reserve_after"] = None if reserve_after == "none" else reserve_after
        request_id = context.find_root().obj
        assert isinstance(request_id, str)
        return set_limits(LimitsOrder(account_id, actor, request_id, dry_run), limits)

    return app


def _number(name: str, value: str) -> int:
    if not (value.isascii() and value.isdigit() and len(value) <= 6):
        option = name.replace("_", "-")
        raise typer.BadParameter(f"--{option} admite un número entero o `none`")
    return int(value)
