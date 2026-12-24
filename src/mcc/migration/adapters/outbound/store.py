"""The content store, only through the public facade of `mcc.workspace`."""

from pathlib import Path

from mcc.workspace.api import (
    AdoptedProject,
    AdoptedVideo,
    ProjectSeed,
    VideoSeed,
    adopt_project,
    adopt_video,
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
