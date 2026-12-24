"""`mcc account`."""

from collections.abc import Callable
from typing import Annotated

import typer

from mcc.shared.api import CommandResult
from mcc.workspace.domain.permissions import NewAccount, Platform, Runner

AccountId = Annotated[str, typer.Argument(help="Identificador en kebab-case.")]


def account_app(
    create: Callable[[NewAccount, bool], CommandResult],
    show: Callable[[str], CommandResult],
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

    return app
