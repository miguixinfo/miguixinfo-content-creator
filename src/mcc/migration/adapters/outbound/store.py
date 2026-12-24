"""The content store, only through the public facade of `mcc.workspace`."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mcc.workspace.adoption_api import (
    AdoptedProject,
    AdoptedVideo,
    ProjectSeed,
    VideoSeed,
    adopt_project,
    adopt_video,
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
