"""What another module may know of a project without opening its files (read only)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from mcc.workspace.application.accounts import require_account
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.videos import require_not_archived
from mcc.workspace.domain.config import HOST_ROLE


@dataclass(frozen=True)
class LinkedAccount:
    account_id: str
    platform: str
    handle: str


@dataclass(frozen=True)
class ProjectProfile:
    """The niche of a project and the accounts linked to it."""

    project_id: str
    niche: str | None
    accounts: tuple[LinkedAccount, ...]


@dataclass(frozen=True)
class FootageSite:
    """Where real footage of a project may be handled (AD-20)."""

    local_only: bool
    cloud: bool
    # Whether a folder is the store, is inside it or holds it.
    overlaps_store: Callable[[str], bool]
    # The folder of each volume of originals that this machine configures.
    volumes: Mapping[str, Path]


@dataclass(frozen=True)
class Profiles:
    projects: Projects

    def profile(self, project_id: str) -> ProjectProfile:
        """Raises, rather than answer in part, if the project or an account cannot be read."""
        manifests, _ = self.projects.open_project(project_id, writes=False)
        document = self.projects.snapshot(manifests.project(project_id), project_id).document
        accounts = []
        for account_id in document["accounts"]:
            account = require_account(manifests, account_id)
            accounts.append(LinkedAccount(account_id, account["platform"], account["handle"]))
        return ProjectProfile(project_id, document["niche"], tuple(accounts))

    def footage_library(self, project_id: str, writes: bool) -> str:
        """`library/` of the project, resolved from the store (INV-13); an archived project
        takes no new footage."""
        manifests, _ = self.projects.open_project(project_id, writes=writes)
        store = manifests.project(project_id)
        document = self.projects.snapshot(store, project_id).document
        if writes:
            require_not_archived(project_id, document)
        return store.path("library")

    def footage_site(self, project_id: str, overlap: Callable[[str, str], bool]) -> FootageSite:
        """Read only: not even the identifier of this machine is written."""
        manifests, settings = self.projects.open_project(project_id, writes=False)
        document = self.projects.snapshot(manifests.project(project_id), project_id).document
        store = manifests.root().path("")
        return FootageSite(
            document["location"] == "local_only",
            settings[HOST_ROLE].value == "cloud",
            lambda folder: overlap(folder, store),
            {name: Path(folder) for name, folder in self.projects.workspace.file.volumes().items()},
        )

    def project_ids(self) -> list[str]:
        """The folders of the store that hold a project manifest, in order."""
        manifests, _ = self.projects.open_store(writes=False)
        return manifests.project_ids()
