"""Builds the migration use case. Only `cli` calls this."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import typer

from mcc.migration.adapters.inbound.commands import migrate_app
from mcc.migration.adapters.outbound.contracts import NewContracts
from mcc.migration.adapters.outbound.legacy_folder import LegacyFolder
from mcc.migration.adapters.outbound.store import (
    PublicationRegister,
    RepositoryBrain,
    WorkspaceStore,
)
from mcc.migration.application.import_legacy import ImportLegacy
from mcc.migration.application.import_studio import ImportStudio
from mcc.migration.domain.legacy import TIMEZONE
from mcc.shared.api import CommandResult

__all__ = ["migrate_commands"]


def _today() -> date:
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def _now() -> datetime:
    return datetime.now(UTC)


def migrate_commands(repository: Callable[[], Path]) -> typer.Typer:
    """`repository` is the one whose `brain/` takes the general cards."""

    def import_legacy(
        folder: str, request_id: str, dry_run: bool, with_general: bool
    ) -> CommandResult:
        use_case = ImportLegacy(
            LegacyFolder,
            WorkspaceStore(),
            RepositoryBrain(repository),
            _today,
            PublicationRegister(),
            _now,
        )
        return use_case.run(folder, request_id, dry_run, with_general)

    def import_studio(folder: str, project: str, request_id: str, dry_run: bool) -> CommandResult:
        use_case = ImportStudio(LegacyFolder, WorkspaceStore(), NewContracts(repository), _today)
        return use_case.run(folder, project, request_id, dry_run)

    return migrate_app(import_legacy, import_studio)
