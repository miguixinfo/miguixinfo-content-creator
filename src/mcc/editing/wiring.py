"""Builds the editing adapters. Only `cli` calls this."""

from contextlib import AbstractContextManager

import typer

from mcc.editing.adapters.inbound.commands import media_app
from mcc.editing.adapters.outbound.inventory_models import inventory_schema
from mcc.editing.adapters.outbound.source_folder import OpenFolder, open_source
from mcc.editing.application.plan import Planning
from mcc.editing.domain.intake import excluded_reason
from mcc.media.api import video_tool
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import footage_site


def media_commands() -> typer.Typer:
    def ingest(project_id: str, folder: str, batch: str | None) -> CommandResult:
        planning = Planning(footage_site, _source, video_tool().inspect)
        return planning.plan(project_id, folder, batch)

    return media_app(ingest)


def _source(folder: str) -> AbstractContextManager[OpenFolder]:
    return open_source(folder, lambda name, is_folder: excluded_reason(name, is_folder=is_folder))


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (inventory_schema(),)
