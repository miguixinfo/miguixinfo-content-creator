"""Builds the workspace adapters. Only `cli` calls this."""

import os
import platform
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

import typer

from mcc.shared.api import CommandResult, HealthCheck, InstallHint
from mcc.workspace.adapters.inbound.config_commands import config_app
from mcc.workspace.adapters.outbound.machine import (
    HostIdFile,
    LocalFolders,
    TomlConfigFile,
    repositories_of,
)
from mcc.workspace.application.config import StoreCheck, Workspace, show_config
from mcc.workspace.domain.config import default_folders

CONFIG_FILE = Path(".config/mcc/config.toml")

__all__ = ["config_commands", "health_checks"]


def _workspace() -> Workspace:
    """The workspace of this process: its environment, HOME and repository."""
    env = dict(os.environ)
    home = Path.home()
    # Not `tempfile.gettempdir()`: it writes a probe file, before the guard has run.
    temp = PurePosixPath(env.get("TMPDIR") or "/tmp")
    return Workspace(
        env=env,
        file=TomlConfigFile(home / CONFIG_FILE),
        folder_defaults=default_folders(platform.system(), PurePosixPath(home), env, temp),
        # The repository that this code runs from.
        inspector=LocalFolders(repositories_of(Path(__file__))),
        host_ids=HostIdFile(),
    )


def config_commands() -> typer.Typer:
    def show(options: Mapping[str, str]) -> CommandResult:
        return show_config(_workspace(), options)

    return config_app(show)


def health_checks() -> tuple[HealthCheck, ...]:
    order = "export MCC_CONTENT_ROOT=/ruta/fuera/de/git"
    return (StoreCheck(_workspace(), InstallHint(order, order)),)
