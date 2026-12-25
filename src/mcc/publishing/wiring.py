"""Builds the publishing adapters. Only `cli` calls this."""

from datetime import UTC, datetime

import typer

from mcc.media.api import video_tool
from mcc.publishing.adapters.inbound.commands import Operations, publish_app
from mcc.publishing.adapters.outbound.documents import JsonPublications, publication_schema
from mcc.publishing.application.checks import Files
from mcc.publishing.application.draft import Drafting, Order
from mcc.publishing.application.preflight import Preflight
from mcc.publishing.application.schedule import Publications, Scheduling, Unscheduling
from mcc.publishing.domain.publication import Draft
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import (
    RenderControl,
    SendPermission,
    TextStore,
    account_publications,
    every_publication,
    new_identifier,
    note_change,
    publication_folder,
    render_file,
    require_account_identifier,
    send_permission,
)


def publish_commands(control: RenderControl) -> typer.Typer:
    """`control` proves that a render passed its quality control."""

    def folder(project_id: str, video_id: str, writes: bool) -> TextStore:
        return publication_folder(project_id, video_id, writes=writes)

    def permission(project_id: str, video_id: str, account_id: str) -> SendPermission:
        return send_permission(project_id, video_id, account_id, control)

    codec = JsonPublications()
    publications = Publications(folder, note_change, codec)
    files = Files(render_file, video_tool().probe)

    def draft(order: Order, new: Draft) -> CommandResult:
        drafting = Drafting(
            folder,
            permission,
            account_publications,
            note_change,
            codec,
            lambda: new_identifier("pub"),
        )
        return drafting.draft(order, new)

    def schedule(order: Order, at: str, source: str | None) -> CommandResult:
        scheduling = Scheduling(publications, permission, files, every_publication, _now)
        return scheduling.schedule(order, at, source)

    def unschedule(order: Order) -> CommandResult:
        return Unscheduling(publications, require_account_identifier).unschedule(order)

    def preflight(project_id: str, video_id: str, account_id: str) -> CommandResult:
        checking = Preflight(folder, permission, files, every_publication, codec, _now)
        return checking.preflight(project_id, video_id, account_id)

    return publish_app(Operations(draft, schedule, unschedule, preflight))


def _now() -> datetime:
    return datetime.now(UTC)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (publication_schema(),)
