"""Builds the publishing adapters. Only `cli` calls this."""

import typer

from mcc.publishing.adapters.inbound.commands import publish_app
from mcc.publishing.adapters.outbound.documents import JsonPublications, publication_schema
from mcc.publishing.application.draft import Drafting, Order
from mcc.publishing.domain.publication import Draft
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import (
    RenderControl,
    SendPermission,
    TextStore,
    account_publications,
    new_identifier,
    note_change,
    publication_folder,
    send_permission,
)


def publish_commands(control: RenderControl) -> typer.Typer:
    """`control` proves that a render passed its quality control."""

    def folder(project_id: str, video_id: str, writes: bool) -> TextStore:
        return publication_folder(project_id, video_id, writes=writes)

    def permission(project_id: str, video_id: str, account_id: str) -> SendPermission:
        return send_permission(project_id, video_id, account_id, control)

    def draft(order: Order, new: Draft) -> CommandResult:
        drafting = Drafting(
            folder,
            permission,
            account_publications,
            note_change,
            JsonPublications(),
            lambda: new_identifier("pub"),
        )
        return drafting.draft(order, new)

    return publish_app(draft)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (publication_schema(),)
