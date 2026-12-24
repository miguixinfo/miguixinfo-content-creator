"""`mcc config`."""

from collections.abc import Callable, Mapping
from typing import Annotated

import typer

from mcc.shared.api import CommandResult

Option = str | None


def _option(name: str, help_text: str) -> typer.models.OptionInfo:
    option: typer.models.OptionInfo = typer.Option(name, help=help_text)
    return option


def config_app(show: Callable[[Mapping[str, str]], CommandResult]) -> typer.Typer:
    app = typer.Typer(rich_markup_mode=None, help="Configuración de mcc.")

    @app.callback()
    def group() -> None:
        """Configuración de mcc."""

    @app.command("show")
    def show_command(
        content_root: Annotated[Option, _option("--content-root", "Almacén.")] = None,
        host_role: Annotated[Option, _option("--host-role", "cloud o local.")] = None,
        host_id: Annotated[Option, _option("--host-id", "Nombre de la máquina.")] = None,
        credentials_mode: Annotated[
            Option, _option("--credentials-mode", "keychain o proxy.")
        ] = None,
        state_dir: Annotated[Option, _option("--state-dir", "Índice y bloqueos.")] = None,
        cache_dir: Annotated[Option, _option("--cache-dir", "Modelos y segmentos.")] = None,
        scratch_dir: Annotated[Option, _option("--scratch-dir", "Trabajo temporal.")] = None,
        chrome_path: Annotated[Option, _option("--chrome-path", "Navegador.")] = None,
    ) -> CommandResult:
        """Muestra cada valor y de dónde sale, y comprueba el almacén."""
        given = {
            "content_root": content_root,
            "host_role": host_role,
            "host_id": host_id,
            "credentials_mode": credentials_mode,
            "state_dir": state_dir,
            "cache_dir": cache_dir,
            "scratch_dir": scratch_dir,
            "chrome_path": chrome_path,
        }
        return show({key: value for key, value in given.items() if value is not None})

    return app
