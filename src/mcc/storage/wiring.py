"""Builds the storage adapters. Only `cli` calls this."""

from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import typer

from mcc.shared.api import (
    SYNC_NOT_CONFIGURED,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    HealthCheck,
    InstallHint,
    SchemaDocument,
    WarningInfo,
)
from mcc.storage.adapters.inbound.sync_commands import sync_app
from mcc.storage.adapters.outbound.base_models import sync_base_schema
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.adapters.outbound.rclone import RcloneCloud, RcloneTool
from mcc.storage.application import report
from mcc.storage.application.health import RcloneConfigCheck, RcloneVersionCheck, RemotesCheck
from mcc.storage.application.push import Order, push
from mcc.storage.application.status import (
    COMMON,
    COMMON_PARTS,
    VOICE_PARTS,
    CloudBackend,
    LocalFiles,
    look,
    missing_voices,
    project_parts,
)
from mcc.workspace.api import (
    SyncSettings,
    configured_store,
    inheritable_store_lock,
    project_hold,
    project_ids,
    sync_settings,
)

# Another push of the same project may be copying a render.
_PUSH_TURN_S = 5.0
_PAUSE = WarningInfo(
    "PAUSE_IS_LOCAL",
    "El almacén está en pausa, pero `PAUSE` no se copia: las demás máquinas no la ven.",
)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (sync_base_schema(),)


def _offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not (cursor.isascii() and cursor.isdigit() and len(cursor) < 12):
        raise CommandError(
            USAGE_ERROR,
            "El valor de `--cursor` no es un cursor de esta lista.",
            "Usa el `next_cursor` de la página anterior.",
        )
    return int(cursor)


def sync_commands(env: Mapping[str, str]) -> typer.Typer:
    def status(project_id: str, common: bool, cursor: str | None, limit: int) -> CommandResult:
        offset = _offset(cursor)
        settings = sync_settings(project_id)
        if settings.remote is None:
            return CommandResult(
                data={"configured": False},
                text=f"«{project_id}» no tiene nube: no hay nada que comparar.",
            )
        cloud = RcloneCloud(RcloneTool(env), settings.remote)
        cloud.check_type()
        local = LocalTree(settings.store)
        looked = look(
            COMMON_PARTS if common else project_parts(project_id),
            COMMON if common else project_id,
            cloud=cloud,
            local=local,
            remote=settings.remote,
            include_raw=settings.include_raw and not common,
        )
        notes = report.warnings(looked)
        if not common:
            notes += _project_notes(project_id, settings, cloud, local)
        elif settings.paused:
            notes.append(_PAUSE)
        result = report.report(looked, COMMON if common else project_id, offset, limit)
        return replace(result, warnings=tuple(notes))

    def push_command(
        project_id: str, execute: bool, new_folder: bool, request_id: str
    ) -> CommandResult:
        settings = sync_settings(project_id)
        if settings.remote is None:
            raise CommandError(
                SYNC_NOT_CONFIGURED,
                f"«{project_id}» no tiene nube: no hay adonde subir.",
                "Conéctalo con `mcc project set-sync`.",
                details={"project_id": project_id},
            )
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, settings.remote)
        local = LocalTree(settings.store)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        order = Order(
            project_id,
            project_parts(project_id)[0],
            settings.remote,
            settings.include_raw,
            execute,
            new_folder,
            f"{stamp}-{request_id}",
        )
        # One push of a project at a time on this machine; rclone inherits the lock, so one
        # left running after `mcc` was killed still holds it. A plan takes no turn: it
        # writes nothing, not even a lock.
        lock = (
            inheritable_store_lock(project_id, f"sync/{project_id}", timeout=_PUSH_TURN_S)
            if execute
            else nullcontext()
        )
        cloud.check_type()
        with lock as handle:
            if handle is not None:
                tool.inherit(handle)
            # Looked before anything is copied: a failure here must not hide what was.
            notes = _project_notes(project_id, settings, cloud, local)
            result = push(order, cloud, local, lambda: project_hold(project_id))
        return replace(result, warnings=(*result.warnings, *notes))

    return sync_app(status, push_command)


def _project_notes(
    project_id: str, settings: SyncSettings, cloud: CloudBackend, local: LocalFiles
) -> list[WarningInfo]:
    """What an order about one project does not carry to the other machines."""
    assert settings.remote is not None
    notes = []
    voices = look(
        VOICE_PARTS, COMMON, cloud=cloud, local=local, remote=settings.remote, include_raw=False
    )
    if missing_voices(voices):
        notes.append(
            WarningInfo(
                "COMMON_NOT_SYNCED",
                "Hay voces pagadas que solo están en un lado: míralas con "
                "`mcc sync status --common` antes de pedir una voz.",
            )
        )
    if settings.paused:
        notes.append(_PAUSE)
    return notes


def health_checks(
    repository: Callable[[], Path], env: Mapping[str, str]
) -> tuple[HealthCheck, ...]:
    """Profile `sync`."""
    rclone = RcloneTool(env)
    install = InstallHint(
        "descarga rclone 1.76.1 de https://downloads.rclone.org/v1.76.1/ y ponlo en .venv/bin",
        "brew install rclone",
    )
    configure = InstallHint("rclone config", "rclone config")

    def connected() -> Mapping[str, str]:
        remotes = {}
        for project_id in project_ids():
            settings = sync_settings(project_id)
            if settings.remote is not None:
                remotes[project_id] = settings.remote
        return remotes

    def forbidden() -> Mapping[str, str]:
        folders = {"repositorio": str(repository().resolve())}
        # From the settings alone: a project that cannot be read does not hide the store,
        # and a store in doubt fails the check.
        if store := configured_store():
            folders["almacén"] = store
        return folders

    return (
        RcloneVersionCheck(rclone, install),
        RcloneConfigCheck(rclone, forbidden, configure),
        RemotesCheck(rclone, connected, configure),
    )
