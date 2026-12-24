"""Builds the migration use case. Only `cli` calls this."""

import typer

from mcc.migration.adapters.inbound.commands import migrate_app
from mcc.migration.adapters.outbound.legacy_folder import LegacyFolder
from mcc.migration.adapters.outbound.store import WorkspaceStore
from mcc.migration.application.import_legacy import ImportLegacy
from mcc.shared.api import CommandResult

__all__ = ["migrate_commands"]


def migrate_commands() -> typer.Typer:
    def import_legacy(folder: str, request_id: str, dry_run: bool) -> CommandResult:
        return ImportLegacy(LegacyFolder, WorkspaceStore()).run(folder, request_id, dry_run)

    return migrate_app(import_legacy)
