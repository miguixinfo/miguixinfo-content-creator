"""Builds the storage adapters. Only `cli` calls this."""

from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

import typer

from mcc.shared.api import (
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
from mcc.storage.application.status import (
    COMMON,
    COMMON_PARTS,
    VOICE_PARTS,
    look,
    missing_voices,
    project_parts,
)
from mcc.workspace.api import project_ids, sync_settings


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
            voices = look(
                VOICE_PARTS,
                COMMON,
                cloud=cloud,
                local=local,
                remote=settings.remote,
                include_raw=False,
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
            notes.append(
                WarningInfo(
                    "PAUSE_IS_LOCAL",
                    "El almacén está en pausa, pero `PAUSE` no se copia: las demás máquinas "
                    "no la ven.",
                )
            )
        result = report.report(looked, COMMON if common else project_id, offset, limit)
        return replace(result, warnings=tuple(notes))

    return sync_app(status)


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

    def connected() -> tuple[str, Mapping[str, str]]:
        store, remotes = "", {}
        for project_id in project_ids():
            settings = sync_settings(project_id)
            store = settings.store
            if settings.remote is not None:
                remotes[project_id] = settings.remote
        return store, remotes

    def forbidden() -> Mapping[str, str]:
        folders = {"repositorio": str(repository().resolve())}
        if store := env.get("MCC_CONTENT_ROOT"):
            folders["almacén"] = str(Path(store).resolve())
        else:
            # Without a store there is nothing to keep the configuration out of.
            with suppress(CommandError):
                if found := connected()[0]:
                    folders["almacén"] = found
        return folders

    return (
        RcloneVersionCheck(rclone, install),
        RcloneConfigCheck(rclone, forbidden, configure),
        RemotesCheck(rclone, connected, configure),
    )
