"""Builds the workspace adapters. Only `cli` calls this."""

import os
import platform
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import typer

from mcc.shared.api import CommandResult, HealthCheck, InstallHint, SchemaDocument
from mcc.workspace.adapters.inbound.config_commands import config_app
from mcc.workspace.adapters.inbound.project_commands import project_app
from mcc.workspace.adapters.outbound.machine import (
    HostIdFile,
    LocalFolders,
    TomlConfigFile,
    repositories_of,
)
from mcc.workspace.adapters.outbound.manifests import FileManifests, manifest_schemas
from mcc.workspace.application.config import StoreCheck, Workspace, show_config
from mcc.workspace.application.projects import Projects
from mcc.workspace.domain.config import default_folders
from mcc.workspace.domain.project import NewProject, store_document, ulid

CONFIG_FILE = Path(".config/mcc/config.toml")

__all__ = ["config_commands", "contract_documents", "health_checks", "project_commands"]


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


def project_commands() -> typer.Typer:
    def projects() -> Projects:
        return Projects(_workspace(), FileManifests, _new_store)

    def create(new: NewProject, dry_run: bool) -> CommandResult:
        return projects().create(new, dry_run)

    def list_all() -> CommandResult:
        return projects().list_all()

    def show(project_id: str) -> CommandResult:
        return projects().show(project_id)

    def validate(project_id: str | None) -> CommandResult:
        return projects().validate(project_id)

    return project_app(create, list_all, show, validate)


def _new_store() -> dict[str, Any]:
    identifier = f"sto_{ulid(time.time_ns() // 1_000_000, os.urandom(10))}"
    return store_document(identifier, datetime.now(UTC).isoformat(timespec="seconds"))


def contract_documents() -> tuple[SchemaDocument, ...]:
    return manifest_schemas()


def health_checks() -> tuple[HealthCheck, ...]:
    order = "export MCC_CONTENT_ROOT=/ruta/fuera/de/git"
    return (StoreCheck(_workspace(), InstallHint(order, order)),)
