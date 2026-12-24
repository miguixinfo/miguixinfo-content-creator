"""Builds the brain adapters. Only `cli` calls this."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import typer

from mcc.brain.adapters.inbound.commands import brain_app
from mcc.brain.adapters.outbound.cards import CardFiles, card_schema
from mcc.brain.adapters.outbound.folders import Folders
from mcc.brain.application.adopt_card import AdoptCard
from mcc.brain.application.compare import CompareVideos
from mcc.brain.application.context import ProjectContext
from mcc.brain.application.grade import GradeLearning, GradeOrder
from mcc.brain.application.index_cards import IndexCards
from mcc.brain.application.new_card import NewCard, NewCards
from mcc.brain.domain.cards import AdoptedCard, CardSeed
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.workspace.api import (
    note_change,
    project_ids,
    project_profile,
    project_video_ids,
    project_videos,
)

__all__ = [
    "adopt_card",
    "brain_commands",
    "contract_documents",
    "general_brain",
    "imported_cards",
]


def adopt_card(repository: Path, seed: CardSeed, *, write: bool, dry_run: bool) -> AdoptedCard:
    """Add a card of another system if it is not there; `repository` holds the general scope."""
    folders = Folders(lambda: repository)
    return AdoptCard(folders, CardFiles(), _today).adopt(seed, write, dry_run)


def imported_cards(repository: Path, project_id: str | None) -> list[tuple[str, str]]:
    """The imported cards of a scope: the source each names and where it is."""
    folders = Folders(lambda: repository)
    return AdoptCard(folders, CardFiles(), _today).imported(project_id)


def general_brain(repository: Path) -> Path | None:
    """The resolved `brain/` of a repository, or None if the folder is not one."""
    root = repository.resolve()
    folder = (root / "brain").resolve()
    return folder if (root / ".git").exists() and folder.is_dir() else None


def brain_commands(repository: Callable[[], Path]) -> typer.Typer:
    """`repository` is the one of the current folder, as for `skills lint`."""

    def new(order: NewCard, dry_run: bool) -> CommandResult:
        return NewCards(Folders(repository), CardFiles(), _today, project_video_ids).create(
            order, dry_run
        )

    def index(project_id: str | None, dry_run: bool) -> CommandResult:
        return IndexCards(Folders(repository), CardFiles(), _today, project_video_ids).index(
            project_id, dry_run
        )

    def context(
        project_id: str, platform: str | None, limit: int, cursor: str | None
    ) -> CommandResult:
        order = ProjectContext(
            Folders(repository),
            CardFiles(),
            _today,
            project_profile,
            project_ids,
            project_video_ids,
        )
        return order.context(project_id, platform, limit, cursor)

    def compare(
        project_id: str, field: str, metric: str, platform: str | None, length_class: str | None
    ) -> CommandResult:
        order = CompareVideos(project_videos, _now)
        return order.compare(project_id, field, metric, platform, length_class)

    def grade(order: GradeOrder) -> CommandResult:
        use_case = GradeLearning(
            Folders(repository),
            CardFiles(),
            _today,
            _now,
            project_videos,
            note_change,
            project_video_ids,
        )
        return use_case.grade(order)

    return brain_app(new, index, context, compare, grade)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (card_schema(),)


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return datetime.now(UTC).date()
