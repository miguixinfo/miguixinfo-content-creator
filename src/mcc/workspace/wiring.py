"""Builds the workspace adapters. Only `cli` calls this."""

import os
import platform
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo

import typer

from mcc.shared.api import (
    CONTENT_ROOT_NOT_FOUND,
    Actor,
    CommandError,
    CommandResult,
    HealthCheck,
    InstallHint,
    SchemaDocument,
    WarningInfo,
)
from mcc.workspace.adapters.inbound.account_commands import account_app
from mcc.workspace.adapters.inbound.asset_commands import asset_app
from mcc.workspace.adapters.inbound.config_commands import config_app
from mcc.workspace.adapters.inbound.index_commands import index_app
from mcc.workspace.adapters.inbound.project_commands import project_app
from mcc.workspace.adapters.inbound.video_commands import video_app
from mcc.workspace.adapters.outbound.additions import FileAdditions
from mcc.workspace.adapters.outbound.events import FileEventLog, read_history
from mcc.workspace.adapters.outbound.index import SqliteIndex
from mcc.workspace.adapters.outbound.lines import FileLines
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.adapters.outbound.machine import (
    HostIdFile,
    LocalFolders,
    TomlConfigFile,
    repositories_of,
    share_a_tree,
)
from mcc.workspace.adapters.outbound.manifests import (
    DuplicateKey,
    FileManifests,
    RehearsedManifests,
    TextFolder,
    from_yaml,
    manifest_schemas,
    repository_brain_folder,
    to_yaml,
)
from mcc.workspace.adapters.outbound.renders import FileRenders
from mcc.workspace.application.accounts import (
    AccountPublishing,
    Accounts,
    CredentialChange,
    LimitsOrder,
    publishing_of,
    require_account,
    require_account_identifier,
)
from mcc.workspace.application.adoption import Adoption
from mcc.workspace.application.approvals import Approvals, NewRender
from mcc.workspace.application.config import StoreCheck, Workspace, show_config
from mcc.workspace.application.documents import TextStore
from mcc.workspace.application.guard import check_work_dirs, work_dir_not_usable
from mcc.workspace.application.index import VideoIndex
from mcc.workspace.application.measurements import Measurements, ProjectVideos
from mcc.workspace.application.permissions import Order, Permissions
from mcc.workspace.application.profiles import (
    FootageSite,
    Profiles,
    ProjectProfile,
    SyncSettings,
)
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.publishing_switch import PublishingSwitch
from mcc.workspace.application.send_permission import RenderControl, SendPermissions
from mcc.workspace.application.status import ProjectChange, ProjectStatus, SendStatus
from mcc.workspace.application.turns import ProjectTurn, Turns
from mcc.workspace.application.video_records import VideoRecords, read_video_records
from mcc.workspace.application.videos import (
    EvidenceCheck,
    Fact,
    FramesProof,
    QualityProof,
    RecordedEvidence,
    ReserveVideos,
    ScriptProof,
    StoredPublications,
    Videos,
    check_videos,
    reserves,
    stored_publications,
)
from mcc.workspace.domain.approval import Approver, HashedRender, VideoApproval
from mcc.workspace.domain.config import (
    CONTENT_ROOT,
    HOST_ID,
    STATE_DIR,
    Setting,
    default_folders,
)
from mcc.workspace.domain.index import Query
from mcc.workspace.domain.permissions import (
    Mode,
    NewAccount,
    PublishingApproval,
    SpendingLimit,
)
from mcc.workspace.domain.project import PROJECT_FILE, NewProject, Status, store_document, ulid
from mcc.workspace.domain.send_permission import SendPermission
from mcc.workspace.domain.video import (
    METRICS,
    PUBLICATIONS,
    NewVideo,
    VideoSheet,
    VideoStatus,
)

CONFIG_FILE = Path(".config/mcc/config.toml")

__all__ = [
    "DuplicateKey",
    "account_commands",
    "adoption",
    "asset_commands",
    "brain_folder",
    "can_send",
    "config_commands",
    "contract_documents",
    "footage_library",
    "health_checks",
    "index_commands",
    "inheritable_store_lock",
    "note_change",
    "project_commands",
    "project_ids",
    "project_profile",
    "project_turn",
    "project_video_ids",
    "project_videos",
    "publishing_approval",
    "read_yaml",
    "register_render",
    "repository_brain",
    "shared_folder",
    "spending_limit",
    "store_lock",
    "store_render",
    "sweep_renders",
    "sync_settings",
    "transition_video",
    "video_approval",
    "video_commands",
    "video_folder",
    "write_yaml",
]


def _workspace() -> Workspace:
    """The workspace of this process: its environment, HOME and repository."""
    env = dict(os.environ)
    home = Path.home()
    # Not `tempfile.gettempdir()`: it writes a probe file, before the guard has run.
    temp = PurePosixPath(env.get("TMPDIR") or "/tmp")
    return Workspace(
        env=env,
        file=TomlConfigFile(home / CONFIG_FILE),
        folder_defaults=default_folders(platform.system(), PurePosixPath(home), env, temp),
        # The repository that this code runs from.
        inspector=LocalFolders(repositories_of(Path(__file__))),
        host_ids=HostIdFile(),
    )


def cache_folder() -> str:
    """`MCC_CACHE_DIR`, checked as any work folder: it may not exist yet."""
    workspace = _workspace()
    return check_work_dirs(workspace.settings({}), workspace.inspector)["cache_dir"]


def state_folder() -> str:
    """`MCC_STATE_DIR`, checked, for what a program of another folder reads there: so it
    must be an absolute path."""
    workspace = _workspace()
    settings = workspace.settings({})
    folder = check_work_dirs(settings, workspace.inspector)["state_dir"]
    value = settings["state_dir"].value
    assert value is not None  # it has a default
    if not Path(value).expanduser().is_absolute():
        raise work_dir_not_usable(settings["state_dir"])
    return folder


def video_sheet(project_id: str, video_id: str) -> VideoSheet:
    return _videos().sheet(project_id, video_id)


def video_document(project_id: str, video_id: str) -> dict[str, Any]:
    """The manifest of a video, only to read it."""
    return _videos().document(project_id, video_id)


def scratch_folder(project_id: str) -> str:
    """`MCC_SCRATCH_DIR`, checked: it may not exist yet, and it never shares a tree with the
    store, so that nothing written there can reach a project (INV-13)."""
    manifests, settings = _projects().open_project(project_id, writes=False)
    scratch = check_work_dirs(settings, _workspace().inspector)["scratch_dir"]
    if share_a_tree(Path(scratch), Path(manifests.root().path(""))):
        raise work_dir_not_usable(settings["scratch_dir"])
    return scratch


def read_yaml(text: str) -> Any:
    """Safe YAML with few aliases and no repeated keys, where a date stays text."""
    return from_yaml(text)


def write_yaml(document: Mapping[str, Any]) -> str:
    return to_yaml(document)


def brain_folder(project_id: str, *, writes: bool) -> TextStore:
    """The `brain/` of one project, behind the guard of the store (INV-13)."""
    projects = _projects()
    manifests, settings = projects.open_project(project_id, writes)
    store = manifests.project(project_id)
    status = projects.snapshot(store, project_id).document["status"]
    return TextFolder(
        Path(store.path("brain")),
        FileLocks(_value(settings[STATE_DIR])),
        archived=status == Status.ARCHIVED,
    )


def repository_brain(repository: str) -> TextStore:
    """The general `brain/`. It needs no content store, only a place for its locks."""
    folder = repository_brain_folder(Path(repository))
    workspace = _workspace()
    checked = check_work_dirs(workspace.settings({}), workspace.inspector)
    return TextFolder(folder, FileLocks(checked[STATE_DIR]))


def credentials_mode() -> str:
    """`keychain` or `proxy`, from the settings (AD-10)."""
    return _value(_workspace().settings({})["credentials_mode"])


def host_role() -> str:
    """`cloud` or `local`, from the settings."""
    return _value(_workspace().settings({})["host_role"])


def declared_host_role() -> str | None:
    """The role that `MCC_HOST_ROLE` or `config.toml` declare; None if neither says one and only
    the default is left (E06-REQ-11.6)."""
    setting = _workspace().settings({})["host_role"]
    return None if setting.source == "default" else setting.value


def configured_store() -> str | None:
    """The folder of the store by the settings alone, resolved, without opening anything in it;
    None if none is configured. Raises rather than guess where it is."""
    workspace = _workspace()
    setting = workspace.settings({})[CONTENT_ROOT]
    if setting.value is None:
        return None
    folder = workspace.inspector.inspect(setting.value)
    # A relative folder is another one from wherever the order is run.
    if folder.unverifiable or not Path(setting.value).expanduser().is_absolute():
        raise CommandError(
            CONTENT_ROOT_NOT_FOUND,
            f"No se sabe qué carpeta es el almacén: revisa {setting.variable}.",
            "Usa una ruta absoluta que se pueda comprobar.",
            details={"variable": setting.variable},
        )
    return folder.path


def sync_settings(project_id: str) -> SyncSettings:
    """What `mcc.storage` needs to know of a project (read only)."""
    return Profiles(_projects()).sync_settings(project_id)


def new_sync_site(project_id: str, remote: str) -> SyncSettings:
    """What `mcc.storage` needs to bring a project that is not here yet (read only)."""
    return Profiles(_projects()).new_site(project_id, remote)


def identify_store(project_id: str) -> None:
    """Writes `store.json` if the store has none, before a first pull."""
    Profiles(_projects()).identify_store(project_id)


def account_hold(account_id: str) -> AbstractContextManager[None]:
    """The turn of an account on this machine, for who replaces its manifest (E06)."""
    return Profiles(_projects()).account_hold(account_id)


def check_incoming(project_id: str, path: str, content: bytes) -> dict[str, Any] | None:
    """Raises unless `content` is a valid manifest for that path of that project (E06)."""
    return Profiles(_projects()).check_incoming(project_id, path, content)


def project_profile(project_id: str) -> ProjectProfile:
    """The niche and accounts of a project, read only."""
    return Profiles(_projects()).profile(project_id)


def footage_site(project_id: str) -> FootageSite:
    """What E07 asks of a project before it looks at real footage, read only."""
    return Profiles(_projects()).footage_site(
        project_id, lambda folder, store: share_a_tree(Path(folder), Path(store))
    )


def footage_library(project_id: str, *, writes: bool) -> str:
    """`library/` of one project, where E07 keeps its originals and their inventories."""
    return Profiles(_projects()).footage_library(project_id, writes)


def project_turn(
    project_id: str, group: str, *, writes: bool
) -> AbstractContextManager[ProjectTurn]:
    """The turn of a project to add lines to `<group>/<yyyymm>-<host_id>.jsonl`.

    Only the spend ledger and the rehearsals of the handover use it. Nothing else of the
    project may change while it lasts, on this machine, so no order about the
    same project runs inside it.
    """
    if group not in ("spend", "shadow"):
        raise ValueError("no such folder of lines")
    return Turns(_projects(), FileLines).take(project_id, group, writes)


def project_hold(project_id: str) -> AbstractContextManager[None]:
    """The turn of a project alone, for who copies its files whole (E06): no order of this
    machine changes its manifests or adds to its logs while it lasts."""
    projects = _projects()
    manifests, settings = projects.open_project(project_id, writes=True)
    return projects.lock(settings, manifests.project(project_id).path(PROJECT_FILE))


def project_videos(project_id: str) -> ProjectVideos:
    """The videos of a project with their measurements, read only."""
    return Measurements(_projects()).read(project_id)


def project_video_ids(project_id: str) -> frozenset[str]:
    """The identifiers of the videos of a project, read only."""
    return Measurements(_projects()).ids(project_id)


def project_ids() -> list[str]:
    return Profiles(_projects()).project_ids()


def _value(setting: Setting) -> str:
    assert setting.value is not None  # it has a default
    return setting.value


def config_commands() -> typer.Typer:
    def show(options: Mapping[str, str]) -> CommandResult:
        return show_config(_workspace(), options)

    return config_app(show)


def _projects() -> Projects:
    return Projects(_workspace(), FileManifests, _new_store, FileLocks, check_videos)


def _accounts() -> Accounts:
    return Accounts(_projects(), note_change)


def _project_status() -> ProjectStatus:
    return ProjectStatus(_projects(), FileEventLog, _new_event_id, _now)


def _permissions() -> Permissions:
    return Permissions(_projects(), FileEventLog, _new_event_id, _now)


@dataclass(frozen=True)
class Proofs:
    """What the modules above can prove about a video. E07 adds its own."""

    valid_script: ScriptProof | None = None
    reviewed_frames: FramesProof | None = None
    quality_passed: QualityProof | None = None
    quality_failed: QualityProof | None = None


def _evidence(proofs: Proofs) -> EvidenceCheck:
    return RecordedEvidence(
        proofs.valid_script,
        proofs.reviewed_frames,
        proofs.quality_passed,
        proofs.quality_failed,
    )


def _videos(proofs: Proofs | None = None) -> Videos:
    return Videos(
        _projects(),
        FileEventLog,
        _evidence(proofs or Proofs()),
        _new_video_id,
        _new_event_id,
        _now,
        _today,
    )


def _approvals() -> Approvals:
    return Approvals(_videos(), FileRenders(), _new_render_id, read_history)


def _video_index() -> VideoIndex:
    return VideoIndex(_projects(), SqliteIndex)


def adoption() -> Adoption:
    """Only for `adoption_api`: it grants permissions and approves without review."""
    return Adoption(
        _projects(),
        FileEventLog,
        FileRenders(),
        _new_video_id,
        _new_render_id,
        _new_event_id,
        _now,
        FileAdditions(),
    )


def index_commands() -> typer.Typer:
    def rebuild(dry_run: bool) -> CommandResult:
        return _video_index().rebuild(dry_run)

    return index_app(rebuild)


def register_render(
    project_id: str,
    video_id: str,
    path: str,
    kind: str,
    duration_s: float,
    *,
    request_id: str,
    actor: Actor = Actor.AGENT,
    dry_run: bool = False,
) -> CommandResult:
    order = Order(project_id, actor, request_id, dry_run)
    return _approvals().register(order, video_id, path, kind, duration_s)


def transition_video(
    project_id: str,
    video_id: str,
    target: VideoStatus,
    proofs: Proofs,
    *,
    request_id: str,
    actor: Actor,
) -> CommandResult:
    order = Order(project_id, actor, request_id, dry_run=False)
    return _videos(proofs).transition(order, video_id, target)


def store_render(
    project_id: str,
    video_id: str,
    new: NewRender,
    statuses: tuple[str, ...],
    *,
    request_id: str,
    actor: Actor,
) -> CommandResult:
    """A file of the work folder becomes the next version of the video (AD-18)."""
    order = Order(project_id, actor, request_id, dry_run=False)
    return _approvals().store(order, video_id, new, statuses)


def video_approval(project_id: str, video_id: str) -> VideoApproval:
    """Whether the video is approved, checked against its file at this moment.

    The answer can be outdated as soon as it is given. Whoever publishes (E05) must upload
    the very bytes that were verified, through a descriptor already open and verified or a
    verified copy, and never by opening `path` again.
    """
    return _approvals().approval(project_id, video_id)


def asset_commands() -> typer.Typer:
    def resolve(project_id: str, render_id: str) -> CommandResult:
        return _approvals().resolve(project_id, render_id)

    return asset_app(resolve)


def video_folder(project_id: str, video_id: str, *, writes: bool = False) -> str:
    """The folder of a video of this project; an archived project takes no writing."""
    return _videos().folder(project_id, video_id, writes)


def sweep_renders(project_id: str, video_id: str) -> None:
    """Removes what a killed render left among those of the video. Only with the turn of the
    renders of that video."""
    FileRenders().sweep(video_folder(project_id, video_id, writes=True))


def store_lock(project_id: str, name: str, *, timeout: float) -> AbstractContextManager[None]:
    """One turn of this machine under `name`, shared by the projects of one store.

    Asked in the name of a project. Not the turn of the project: a paid call inside it
    takes that one.
    """
    locks, key = _store_turn(project_id, name, timeout)
    return locks.hold(key)


def inheritable_store_lock(
    project_id: str, name: str, *, timeout: float
) -> AbstractContextManager[int]:
    """As `store_lock`, giving its file for a child process to keep it held."""
    locks, key = _store_turn(project_id, name, timeout)
    return locks.hold_open(key)


def _store_turn(project_id: str, name: str, timeout: float) -> tuple[FileLocks, str]:
    manifests, settings = _projects().open_project(project_id, writes=True)
    key = f"store-lock:{manifests.root().path('')}:{name}"
    return FileLocks(_value(settings[STATE_DIR]), timeout), key


def shared_folder(project_id: str, name: str, *, writes: bool) -> str:
    """`shared/<name>` of the store, which every project reads and adds to.

    Asked in the name of a project, which has to exist. Only the voice cache is there.
    """
    if name != "voice-cache":
        raise ValueError("no such shared folder")
    projects = _projects()
    manifests, _ = projects.open_project(project_id, writes)
    projects.snapshot(manifests.project(project_id), project_id)
    return str(Path(manifests.root().path("shared")) / name)


def generated_folder(project_id: str, *, writes: bool) -> TextStore:
    """`library/generated/` of the project, where its paid jobs are (INV-13); an archived
    project takes no writing."""
    library = footage_library(project_id, writes=writes)
    _, settings = _projects().open_project(project_id, writes)
    locks = FileLocks(_value(settings[STATE_DIR]))
    return TextFolder(Path(library) / "generated", locks)


def video_commands(proofs: Proofs) -> typer.Typer:
    """The proofs come from the modules that know what a script, a composition and a render
    are."""

    def create(order: Order, new: NewVideo) -> CommandResult:
        return _videos().create(order, new)

    def show(project_id: str, video_id: str) -> CommandResult:
        return _videos().show(project_id, video_id)

    def transition(order: Order, video_id: str, target: VideoStatus) -> CommandResult:
        return _videos(proofs).transition(order, video_id, target)

    def add_fact(order: Order, video_id: str, fact: Fact) -> CommandResult:
        return _videos().add_fact(order, video_id, fact)

    def set_hypothesis(
        order: Order, video_id: str, learning_id: str, variable: str
    ) -> CommandResult:
        return _videos().set_hypothesis(order, video_id, learning_id, variable)

    def set_reserve(order: Order, video_id: str, reserve: bool) -> CommandResult:
        return _videos().set_reserve(order, video_id, reserve)

    def approve(
        order: Order, video_id: str, render_id: str, approver: Approver, source: str | None
    ) -> CommandResult:
        return _approvals().approve(order, video_id, render_id, approver, source)

    def reject(order: Order, video_id: str, reason: str) -> CommandResult:
        return _approvals().reject(order, video_id, reason)

    def list_videos(query: Query, cursor: str | None) -> CommandResult:
        return _video_index().list_videos(query, cursor)

    return video_app(
        create,
        show,
        transition,
        add_fact,
        set_hypothesis,
        set_reserve,
        approve,
        reject,
        list_videos,
    )


def can_send(project_id: str) -> SendStatus:
    return _project_status().can_send(project_id)


def note_change(project_id: str, change: ProjectChange) -> tuple[WarningInfo, ...]:
    """Only for a change that is already written in that project."""
    return _project_status().note(project_id, change)


def event_sources(project_id: str, event_type: str, subject_id: str) -> tuple[str | None, ...]:
    """The `source` of each event of that type about a subject, from every file of the history
    of the project that can be read. Writes nothing."""
    manifests, _ = _projects().open_store(writes=False)
    history = read_history(manifests.project(project_id).path(""))
    return tuple(
        event.source
        for event in history.events
        if (event.type, event.subject_id) == (event_type, subject_id)
    )


def send_permission(
    project_id: str,
    video_id: str,
    account_id: str,
    control: RenderControl | None = None,
    now: Callable[[], datetime] | None = None,
    attempt_id: str | None = None,
) -> SendPermission:
    """`attempt_id` only for the process that is making that attempt."""
    clock = now or (lambda: datetime.now(UTC))
    permissions = SendPermissions(_approvals(), read_history, clock)
    return permissions.ask(project_id, video_id, account_id, control, attempt_id)


def rehearsed_permission(
    project_id: str, video_id: str, account_id: str, control: RenderControl, now: datetime
) -> SendPermission:
    """What `send_permission` would say with the account on. Only the rehearsal of the
    handover may ask: whoever sends would send with the account off."""

    def manifests(store: str) -> RehearsedManifests:
        return RehearsedManifests(store, rehearsed=account_id)

    projects = replace(_projects(), manifests=manifests)
    seen = replace(_approvals(), videos=replace(_videos(), projects=projects))
    permissions = SendPermissions(seen, read_history, lambda: now)
    return replace(permissions.ask(project_id, video_id, account_id, control), path=None)


def publication_folder(project_id: str, video_id: str, *, writes: bool) -> TextStore:
    """`publications/` of one video of the project (INV-13)."""
    return _video_documents(project_id, video_id, PUBLICATIONS, writes)


def metrics_folder(project_id: str, video_id: str, *, writes: bool) -> TextStore:
    """`metrics/` of one video of the project (INV-13)."""
    return _video_documents(project_id, video_id, METRICS, writes)


def _video_documents(project_id: str, video_id: str, name: str, writes: bool) -> TextStore:
    folder = _videos().folder(project_id, video_id, writes)
    _, settings = _projects().open_project(project_id, writes)
    locks = FileLocks(_value(settings[STATE_DIR]))
    return TextFolder(Path(folder) / name, locks)


def account_publishing(account_id: str) -> AccountPublishing:
    """How an account that exists publishes. Read only."""
    require_account_identifier(account_id)
    manifests, _ = _projects().open_store(writes=False)
    return publishing_of(require_account(manifests, account_id))


def writing_host(project_id: str) -> str:
    """The identity of this machine in what it writes in that project."""
    _, settings = _projects().open_project(project_id, writes=True)
    return _value(settings[HOST_ID])


def set_credential_status(account_id: str, status: str, credential_ref: str) -> CredentialChange:
    """Only for what the network says of the credential of the account."""
    return _accounts().set_credential_status(account_id, status, credential_ref)


def publishing_switch(now: Callable[[], datetime]) -> PublishingSwitch:
    """Only for `mcc publish enable` and `disable`."""
    return PublishingSwitch(_projects(), note_change, read_history, now)


def account_publications(account_id: str) -> StoredPublications:
    """Every publication of the account in every project, for INV-7.1.

    Read only. Raises rather than leave one out.
    """
    manifests, _ = _projects().open_store(writes=False)
    return stored_publications(manifests, account_id)


def every_publication() -> StoredPublications:
    """Every file of every `publications/` of the store (E05-REQ-05.7).

    Read only. Raises rather than leave one out.
    """
    manifests, _ = _projects().open_store(writes=False)
    return stored_publications(manifests, None)


def reserve_videos(account_id: str) -> ReserveVideos:
    """Every reserve that the account could use. Read only."""
    manifests, _ = _projects().open_store(writes=False)
    return reserves(manifests, account_id)


def reserve_used(project_id: str, video_id: str, *, actor: Actor, request_id: str) -> CommandResult:
    """A video that went out is no longer a reserve (E05-REQ-10.3)."""
    order = Order(project_id, actor, request_id, dry_run=False)
    return _videos().set_reserve(order, video_id, False)


def video_records(project_id: str) -> VideoRecords:
    """The videos of the project with the bytes of their publications. Read only."""
    return read_video_records(_projects(), project_id)


def render_file(project_id: str, video_id: str, render_id: str) -> HashedRender:
    """A registered render of a video, hashed at this moment. It is not an approval."""
    return _approvals().render_file(project_id, video_id, render_id)


def render_seconds(project_id: str, video_id: str, render_id: str) -> float | None:
    """How long a registered render lasts; None if the video has none with that name."""
    return _videos().render_seconds(project_id, video_id, render_id)


def publishing_approval(
    project_id: str, account_id: str, video_format: str | None = None
) -> PublishingApproval:
    return _permissions().publishing_approval(project_id, account_id, video_format)


def spending_limit(project_id: str, provider: str, unit: str) -> SpendingLimit:
    return _permissions().spending_limit(project_id, provider, unit)


def account_commands() -> typer.Typer:
    def create(new: NewAccount, dry_run: bool) -> CommandResult:
        return _accounts().create(new, dry_run)

    def show(account_id: str) -> CommandResult:
        return _accounts().show(account_id)

    def set_limits(order: LimitsOrder, limits: Mapping[str, int | str | None]) -> CommandResult:
        return _accounts().set_limits(order, limits)

    return account_app(create, show, set_limits)


def project_state(project_id: str) -> CommandResult:
    """The manifest of a project that exists. Read only."""
    return _projects().show(project_id)


def store_paused() -> bool:
    """INV-8: whether the whole store is stopped. Read only."""
    manifests, _ = _projects().open_store(writes=False)
    return manifests.paused()


def project_commands() -> typer.Typer:

    def create(new: NewProject, dry_run: bool) -> CommandResult:
        return _projects().create(new, dry_run)

    def list_all() -> CommandResult:
        return _projects().list_all()

    def validate(project_id: str | None) -> CommandResult:
        return _projects().validate(project_id)

    def change(
        project_id: str, target: Status, actor: Actor, request_id: str, dry_run: bool
    ) -> CommandResult:
        return _project_status().change(project_id, target, actor, request_id, dry_run)

    def add_account(order: Order, account_id: str) -> CommandResult:
        return _permissions().add_account(order, account_id)

    def authorize(
        order: Order,
        account_id: str,
        mode: Mode | None,
        formats: list[str],
        revoking: bool,
        source: str,
    ) -> CommandResult:
        return _permissions().authorize(order, account_id, mode, formats, revoking, source)

    def set_budget(
        order: Order, provider: str, unit: str, daily: float, monthly: float, source: str
    ) -> CommandResult:
        return _permissions().set_budget(order, provider, unit, daily, monthly, source)

    def set_sync(
        order: Order, remote: str | None, include_raw: bool, off: bool, source: str | None
    ) -> CommandResult:
        return _permissions().set_sync(order, remote, include_raw, off, source)

    def set_cleanup(order: Order, after_days: str) -> CommandResult:
        return _permissions().set_cleanup(order, after_days)

    return project_app(
        create,
        list_all,
        project_state,
        validate,
        change,
        add_account,
        authorize,
        set_budget,
        set_sync,
        set_cleanup,
    )


def _new_store() -> dict[str, Any]:
    return store_document(_identifier("sto"), _now())


def _new_event_id() -> str:
    return _identifier("evt")


def _new_video_id() -> str:
    return _identifier("vid")


def _new_render_id() -> str:
    return _identifier("rnd")


def _today() -> str:
    return datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y%m%d")


def new_identifier(prefix: str) -> str:
    """`<prefix>_<ULID>`, for the records that the modules above create."""
    return _identifier(prefix)


def _identifier(prefix: str) -> str:
    return f"{prefix}_{ulid(time.time_ns() // 1_000_000, os.urandom(10))}"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def contract_documents() -> tuple[SchemaDocument, ...]:
    return manifest_schemas()


def health_checks() -> tuple[HealthCheck, ...]:
    order = "export MCC_CONTENT_ROOT=/ruta/fuera/de/git"
    return (StoreCheck(_workspace(), InstallHint(order, order)),)
