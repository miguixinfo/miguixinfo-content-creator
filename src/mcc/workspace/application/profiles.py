"""What another module may know of a project without opening its files (read only)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from mcc.shared.api import SYNC_REMOTE_INVALID, CommandError
from mcc.workspace.application.accounts import require_account
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.videos import require_not_archived
from mcc.workspace.domain.config import CONTENT_ROOT, HOST_ROLE
from mcc.workspace.domain.sync import is_sync_remote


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
class SyncSettings:
    """The cloud copy of a project and where its files are. Nothing here was written."""

    project_id: str
    # None if the project has no cloud; otherwise `<name>:<folder>`, checked.
    remote: str | None
    include_raw: bool
    store: str
    paused: bool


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

    def sync_settings(self, project_id: str) -> SyncSettings:
        """The remote is checked again: `project.yaml` may be edited by hand (E06-REQ-01.3)."""
        manifests, settings = self.projects.open_project(project_id, writes=False)
        document = self.projects.snapshot(manifests.project(project_id), project_id).document
        sync = document["sync"]
        if sync["remote"] is not None and not is_sync_remote(sync["remote"]):
            raise CommandError(
                SYNC_REMOTE_INVALID,
                f"El remoto de «{project_id}» no sirve: debe ser `<nombre>:<carpeta>`.",
                "Vuelve a conectarlo con `mcc project set-sync`.",
                details={"project_id": project_id, "field": "sync.remote"},
            )
        store = settings[CONTENT_ROOT].value
        assert store is not None  # the guard rejects a missing store
        return SyncSettings(
            project_id, sync["remote"], sync["include_raw"], store, manifests.paused()
        )
