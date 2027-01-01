"""Builds the migration use case. Only `cli` calls this."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import typer

from mcc.migration.adapters.inbound.commands import migrate_app
from mcc.migration.adapters.outbound.contracts import NewContracts
from mcc.migration.adapters.outbound.legacy_folder import LegacyFolder
from mcc.migration.adapters.outbound.new_file import NewFile
from mcc.migration.adapters.outbound.shadow_file import ShadowLines, shadow_schema
from mcc.migration.adapters.outbound.store import (
    PublicationRegister,
    RepositoryBrain,
    WorkspaceStore,
)
from mcc.migration.application.export_registry import ExportOrder, ExportRegistry
from mcc.migration.application.import_legacy import ImportLegacy
from mcc.migration.application.import_studio import ImportStudio
from mcc.migration.application.relief_check import CheckOrder, ReliefCheck
from mcc.migration.application.shadow import ShadowOrder, ShadowRun
from mcc.migration.application.shadow_report import ReportOrder, ShadowReport
from mcc.migration.application.source import LegacySource
from mcc.migration.domain.legacy import TIMEZONE
from mcc.publishing.api import scheduled_times, sent_publications, shadow_decision
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import RenderControl, account_publishing, declared_host_role, note_change

__all__ = ["contract_documents", "migrate_commands"]


def _today() -> date:
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def _now() -> datetime:
    return datetime.now(UTC)


def store_root() -> str:
    return WorkspaceStore().write_roots()[0]


def open_source(folder: str) -> LegacySource:
    return LegacyFolder(folder, store_root())


def migrate_commands(repository: Callable[[], Path], control: RenderControl) -> typer.Typer:
    """`repository` is the one whose `brain/` takes the general cards; `control` proves that a
    render passed its quality control."""

    def import_legacy(
        folder: str,
        request_id: str,
        dry_run: bool,
        with_general: bool,
        only: tuple[str, str] | None = None,
    ) -> CommandResult:
        use_case = ImportLegacy(
            LegacyFolder,
            WorkspaceStore(),
            RepositoryBrain(repository),
            _today,
            PublicationRegister(),
            _now,
        )
        return use_case.run(folder, request_id, dry_run, with_general, only)

    def import_studio(folder: str, project: str, request_id: str, dry_run: bool) -> CommandResult:
        use_case = ImportStudio(LegacyFolder, WorkspaceStore(), NewContracts(repository), _today)
        return use_case.run(folder, project, request_id, dry_run)

    def shadow_run(order: ShadowOrder) -> CommandResult:
        rehearsal = ShadowRun(
            account_publishing,
            lambda order: import_legacy(
                order.folder, order.request_id, False, False, (order.project_id, order.account_id)
            ),
            lambda account_id, at: shadow_decision(account_id, at, control),
            ShadowLines(),
            _now,
        )
        return rehearsal.run(order)

    def shadow_report(order: ReportOrder) -> CommandResult:
        return ShadowReport(account_publishing, open_source, ShadowLines(), _now).run(order)

    def export_registry(order: ExportOrder) -> CommandResult:
        return ExportRegistry(
            account_publishing,
            open_source,
            store_root,
            sent_publications,
            NewFile(),
            declared_host_role,
        ).run(order)

    def relief_check(order: CheckOrder) -> CommandResult:
        check = ReliefCheck(
            account_publishing,
            open_source,
            shadow_report,
            lambda order: import_legacy(
                order.folder, order.request_id, True, False, (order.project_id, order.account_id)
            ),
            sent_publications,
            scheduled_times,
            note_change,
            _now,
        )
        return check.run(order)

    return migrate_app(
        import_legacy, import_studio, shadow_run, shadow_report, export_registry, relief_check
    )


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (shadow_schema(),)
