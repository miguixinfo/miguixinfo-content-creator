"""Builds the migration use case. Only `cli` calls this."""

from collections.abc import Callable
from pathlib import Path

import typer

from mcc.migration.adapters.inbound.commands import migrate_app
from mcc.migration.adapters.outbound.legacy_folder import LegacyFolder
from mcc.migration.adapters.outbound.store import RepositoryBrain, WorkspaceStore
from mcc.migration.application.import_legacy import ImportLegacy
from mcc.shared.api import CommandResult

__all__ = ["migrate_commands"]


def migrate_commands(repository: Callable[[], Path]) -> typer.Typer:
    """`repository` is the one whose `brain/` takes the general cards."""

    def import_legacy(
        folder: str, request_id: str, dry_run: bool, with_general: bool
    ) -> CommandResult:
        use_case = ImportLegacy(LegacyFolder, WorkspaceStore(), RepositoryBrain(repository))
        return use_case.run(folder, request_id, dry_run, with_general)

    return migrate_app(import_legacy)
