"""Builds the workspace adapters. Only `cli` calls this."""

import os
import platform
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import typer

from mcc.shared.api import Actor, CommandResult, HealthCheck, InstallHint, SchemaDocument
from mcc.workspace.adapters.inbound.config_commands import config_app
from mcc.workspace.adapters.inbound.project_commands import project_app
from mcc.workspace.adapters.outbound.events import FileEventLog
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.adapters.outbound.machine import (
    HostIdFile,
    LocalFolders,
    TomlConfigFile,
    repositories_of,
)
from mcc.workspace.adapters.outbound.manifests import FileManifests, manifest_schemas
from mcc.workspace.application.config import StoreCheck, Workspace, show_config
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.status import ProjectStatus, SendStatus
from mcc.workspace.domain.config import default_folders
from mcc.workspace.domain.project import NewProject, Status, store_document, ulid

CONFIG_FILE = Path(".config/mcc/config.toml")

__all__ = [
    "can_send",
    "config_commands",
    "contract_documents",
    "health_checks",
    "project_commands",
]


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


def _projects() -> Projects:
    return Projects(_workspace(), FileManifests, _new_store, FileLocks)


def _project_status() -> ProjectStatus:
    return ProjectStatus(_projects(), FileEventLog, _new_event_id, _now)


def can_send(project_id: str) -> SendStatus:
    return _project_status().can_send(project_id)


def project_commands() -> typer.Typer:

    def create(new: NewProject, dry_run: bool) -> CommandResult:
        return _projects().create(new, dry_run)

    def list_all() -> CommandResult:
        return _projects().list_all()

    def show(project_id: str) -> CommandResult:
        return _projects().show(project_id)

    def validate(project_id: str | None) -> CommandResult:
        return _projects().validate(project_id)

    def change(
        project_id: str, target: Status, actor: Actor, request_id: str, dry_run: bool
    ) -> CommandResult:
        return _project_status().change(project_id, target, actor, request_id, dry_run)

    return project_app(create, list_all, show, validate, change)


def _new_store() -> dict[str, Any]:
    return store_document(_identifier("sto"), _now())


def _new_event_id() -> str:
    return _identifier("evt")


def _identifier(prefix: str) -> str:
    return f"{prefix}_{ulid(time.time_ns() // 1_000_000, os.urandom(10))}"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def contract_documents() -> tuple[SchemaDocument, ...]:
    return manifest_schemas()


def health_checks() -> tuple[HealthCheck, ...]:
    order = "export MCC_CONTENT_ROOT=/ruta/fuera/de/git"
    return (StoreCheck(_workspace(), InstallHint(order, order)),)
