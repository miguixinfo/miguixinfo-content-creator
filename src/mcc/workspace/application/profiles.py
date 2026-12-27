"""What another module may know of a project without opening its files (read only)."""

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcc.shared.api import ALREADY_EXISTS, MANIFEST_INVALID, SYNC_REMOTE_INVALID, CommandError
from mcc.workspace.application.accounts import require_account
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.videos import require_not_archived
from mcc.workspace.domain.config import CONTENT_ROOT, HOST_ID, HOST_ROLE, STATE_DIR, Setting
from mcc.workspace.domain.permissions import ACCOUNT_FILE, ACCOUNTS
from mcc.workspace.domain.project import PROJECT_FILE, STORE_FILE
from mcc.workspace.domain.sync import CLEANUP_AFTER_DAYS, is_sync_remote
from mcc.workspace.domain.video import VIDEO_FILE, VIDEOS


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
    # The identifier of this machine; None if it has never written anything.
    host_id: str | None
    # Days after publishing from which a video is recommended to leave the cloud.
    cleanup_after_days: int = CLEANUP_AFTER_DAYS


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
            raise _bad_remote(project_id)
        store = settings[CONTENT_ROOT].value
        assert store is not None  # the guard rejects a missing store
        return SyncSettings(
            project_id,
            sync["remote"],
            sync["include_raw"],
            store,
            manifests.paused(),
            self._host_id(settings),
            sync.get("cleanup_after_days", CLEANUP_AFTER_DAYS),
        )

    def new_site(self, project_id: str, remote: str) -> SyncSettings:
        """Where a project that is not here yet would be brought from `remote`."""
        manifests, settings = self.projects.open_project(project_id, writes=False)
        if not is_sync_remote(remote):
            raise _bad_remote(project_id)
        if manifests.project(project_id).present(PROJECT_FILE):
            raise CommandError(
                ALREADY_EXISTS,
                f"«{project_id}» ya existe aquí: `--remote` es solo para traerlo por primera vez.",
                "Repite la orden sin `--remote`.",
                details={"project_id": project_id},
            )
        store = settings[CONTENT_ROOT].value
        assert store is not None
        return SyncSettings(
            project_id, remote, False, store, manifests.paused(), self._host_id(settings)
        )

    def _host_id(self, settings: Mapping[str, Setting]) -> str | None:
        state = settings[STATE_DIR].value
        assert state is not None  # it has a default
        return settings[HOST_ID].value or self.projects.workspace.host_ids.peek(state)

    def identify_store(self, project_id: str) -> None:
        """`store.json` with an identifier of its own, for a store that has none yet."""
        manifests, settings = self.projects.open_project(project_id, writes=True)
        store = manifests.root()
        with self.projects.lock(settings, store.path(STORE_FILE)):
            if store.read(STORE_FILE) is None:
                store.create(STORE_FILE, self.projects.new_store())

    def account_hold(self, account_id: str) -> AbstractContextManager[None]:
        manifests, settings = self.projects.open_store(writes=True)
        return self.projects.lock(settings, manifests.account(account_id).path(ACCOUNT_FILE))

    def check_incoming(self, project_id: str, path: str, content: bytes) -> dict[str, Any] | None:
        """The manifest that `content` would be at `path`, of the project or of `accounts/`.

        Raises unless it is valid and says that it is that project or account; None if the
        path is not that of a manifest.
        """
        manifests, _ = self.projects.open_project(project_id, writes=False)
        parts = path.split("/")
        inside = len(parts) == 3 and parts[0] == VIDEOS and parts[2] == VIDEO_FILE
        if path == PROJECT_FILE or inside:
            folder, name = manifests.project(project_id), path
            key, expected = "project_id", project_id
        elif len(parts) == 3 and parts[0] == ACCOUNTS and parts[2] == ACCOUNT_FILE:
            folder, name = manifests.account(parts[1]), ACCOUNT_FILE
            key, expected = "account_id", parts[1]
        else:
            return None
        document = folder.parse(name, content)
        if document.get(key) != expected:
            raise CommandError(
                MANIFEST_INVALID,
                f"El manifiesto de la nube «{path}» es de otro: su `{key}` no es «{expected}».",
                "Corrige el archivo en Drive; aquí no se ha cambiado nada.",
                details={"path": path, "field": key},
            )
        return document


def _bad_remote(project_id: str) -> CommandError:
    return CommandError(
        SYNC_REMOTE_INVALID,
        f"El remoto de «{project_id}» no sirve: debe ser `<nombre>:<carpeta>`.",
        "Vuelve a conectarlo con `mcc project set-sync`.",
        details={"project_id": project_id, "field": "sync.remote"},
    )
