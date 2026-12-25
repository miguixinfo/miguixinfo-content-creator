"""The content store and the brain, only through their public facades."""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mcc.brain.api import AdoptedCard, CardSeed, adopt_card, general_brain, imported_cards
from mcc.publishing.api import Adopted, Legacy, adopt_publication, broken_limits, recorded_files
from mcc.workspace.adoption_api import (
    AddedFile,
    AdoptedMeasurements,
    AdoptedProject,
    AdoptedVideo,
    ProjectSeed,
    StoredVideo,
    VideoSeed,
    adopt_file,
    adopt_measurements,
    adopt_project,
    adopt_video,
    project_videos,
    record_knowledge,
    record_publication,
    write_roots,
)

# What `mcc` keeps at the root of a store.
STORE_MARK = "store.json"


class WorkspaceStore:
    def write_roots(self) -> tuple[str, tuple[str, ...]]:
        store, work = write_roots()
        return store, tuple(str(Path(folder).expanduser().resolve()) for folder in work)

    def usable_inside_source(self, store: str) -> bool:
        folder = Path(store)
        return (folder / STORE_MARK).is_file() or not any(folder.iterdir())

    def videos(self, project_id: str, writes: bool) -> tuple[StoredVideo, ...]:
        return project_videos(project_id, writes=writes)

    def file(self, project_id: str, path: str, content: bytes, dry_run: bool) -> AddedFile:
        return adopt_file(project_id, path, content, dry_run=dry_run)

    def project(self, seed: ProjectSeed, request_id: str, dry_run: bool) -> AdoptedProject:
        return adopt_project(seed, request_id=request_id, dry_run=dry_run)

    def video(self, seed: VideoSeed, request_id: str, dry_run: bool) -> AdoptedVideo:
        return adopt_video(seed, request_id=request_id, dry_run=dry_run)

    def publication(
        self,
        project_id: str,
        stem: str,
        facts: Mapping[str, Any],
        request_id: str,
        dry_run: bool,
    ) -> AdoptedVideo | None:
        # A card is named `<yyyy>-<mm>-<dd>-<slug>`.
        date, slug = stem[:10].replace("-", ""), stem[11:]
        return record_publication(
            project_id, date, slug, facts, request_id=request_id, dry_run=dry_run
        )

    def measurements(
        self,
        project_id: str,
        account_id: str,
        stem: str,
        source: str,
        rows: Sequence[Mapping[str, Any]],
        request_id: str,
        dry_run: bool,
    ) -> AdoptedMeasurements | None:
        date, slug = stem[:10].replace("-", ""), stem[11:]
        return adopt_measurements(
            project_id,
            account_id,
            date,
            slug,
            source,
            rows,
            request_id=request_id,
            dry_run=dry_run,
        )


class PublicationRegister:
    """`publications/`, through the facade of `mcc.publishing`."""

    def adopt(
        self,
        project_id: str,
        video_id: str,
        account_id: str,
        seed: Legacy,
        request_id: str,
        dry_run: bool,
    ) -> Adopted:
        return adopt_publication(
            project_id, video_id, account_id, seed, request_id=request_id, dry_run=dry_run
        )

    def recorded(self, account_id: str) -> tuple[tuple[str, str, str], ...]:
        return recorded_files(account_id)

    def limits(self, path: str, caption: str) -> tuple[tuple[str, ...] | None, float | None]:
        return broken_limits(path, caption)


class RepositoryBrain:
    """Both scopes of the brain, through the facade of `mcc.brain`."""

    def __init__(self, repository: Callable[[], Path]) -> None:
        self._repository = repository

    def general_root(self) -> str | None:
        root = general_brain(self._repository())
        return None if root is None else str(root)

    def card(self, seed: CardSeed, write: bool, dry_run: bool) -> AdoptedCard:
        return adopt_card(self._repository(), seed, write=write, dry_run=dry_run)

    def imported(self, project_id: str | None) -> list[tuple[str, str]]:
        return imported_cards(self._repository(), project_id)

    def record(self, seed: CardSeed, request_id: str) -> bool:
        assert seed.project_id is not None  # the history is that of a project
        path = seed.path.removeprefix(f"projects/{seed.project_id}/")
        return record_knowledge(
            seed.project_id,
            path,
            seed.status,
            source=seed.source_path,
            request_id=request_id,
        )
