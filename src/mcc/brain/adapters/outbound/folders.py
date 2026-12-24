"""The two `brain/` folders, both opened through `mcc.workspace` (AD-21)."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mcc.workspace.api import TextStore, brain_folder, repository_brain


@dataclass(frozen=True)
class Folders:
    repository: Callable[[], Path]

    def general(self) -> TextStore:
        return repository_brain(str(self.repository()))

    def project(self, project_id: str, writes: bool) -> TextStore:
        return brain_folder(project_id, writes=writes)
