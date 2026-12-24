"""Builds the brain adapters. Only `cli` calls this."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import typer

from mcc.brain.adapters.inbound.commands import brain_app
from mcc.brain.adapters.outbound.cards import CardFiles, card_schema
from mcc.brain.adapters.outbound.folders import Folders
from mcc.brain.application.index_cards import IndexCards
from mcc.brain.application.new_card import NewCard, NewCards
from mcc.shared.api import CommandResult, SchemaDocument

__all__ = ["brain_commands", "contract_documents"]


def brain_commands(repository: Callable[[], Path]) -> typer.Typer:
    """`repository` is the one of the current folder, as for `skills lint`."""

    def new(order: NewCard, dry_run: bool) -> CommandResult:
        return NewCards(Folders(repository), CardFiles(), _today).create(order, dry_run)

    def index(project_id: str | None, dry_run: bool) -> CommandResult:
        return IndexCards(Folders(repository), CardFiles(), _today).index(project_id, dry_run)

    return brain_app(new, index)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (card_schema(),)


def _today() -> date:
    return datetime.now(UTC).date()
