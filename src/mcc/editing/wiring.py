"""Builds the editing adapters. Only `cli` calls this."""

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path

import typer

from mcc.editing.adapters.inbound.commands import media_app
from mcc.editing.adapters.outbound.inventory_files import InventoryFiles
from mcc.editing.adapters.outbound.inventory_models import inventory_schema
from mcc.editing.adapters.outbound.library_files import LibraryFiles, VolumeFiles
from mcc.editing.adapters.outbound.source_folder import OpenFolder, open_source
from mcc.editing.application.ingest import Ingest, Order
from mcc.editing.application.library import ProjectLibrary
from mcc.editing.application.plan import Planning
from mcc.editing.application.verify import Verify
from mcc.editing.domain.intake import excluded_reason
from mcc.media.api import video_tool
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import (
    footage_library,
    footage_site,
    new_identifier,
    note_change,
    store_lock,
)


def media_commands() -> typer.Typer:
    def ingest(order: Order, execute: bool) -> CommandResult:
        planning = Planning(footage_site, _source, video_tool().inspect)
        use = Ingest(planning, _library, lambda: new_identifier("ast"), note_change)
        return use.execute(order) if execute else use.plan(order)

    def verify(project_id: str) -> CommandResult:
        return Verify(footage_site, _library, VolumeFiles).run(project_id)

    return media_app(ingest, verify)


@contextmanager
def _library(project_id: str, *, writes: bool) -> Iterator[ProjectLibrary]:
    folder = Path(footage_library(project_id, writes=writes))
    turn = store_lock(project_id, f"ingest:{project_id}", timeout=10) if writes else nullcontext()
    with turn:
        yield ProjectLibrary(LibraryFiles(folder), InventoryFiles(folder))


def _source(folder: str) -> AbstractContextManager[OpenFolder]:
    return open_source(folder, lambda name, is_folder: excluded_reason(name, is_folder=is_folder))


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (inventory_schema(),)
