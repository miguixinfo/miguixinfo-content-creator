"""Builds the storage adapters. Only `cli` calls this."""

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import typer

from mcc.shared.api import (
    SYNC_NOT_CONFIGURED,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    HealthCheck,
    InstallHint,
    SchemaDocument,
    WarningInfo,
    printable,
)
from mcc.storage.adapters.inbound.sync_commands import sync_app
from mcc.storage.adapters.outbound.base_models import sync_base_schema
from mcc.storage.adapters.outbound.local_tree import LocalTree, ScratchTree
from mcc.storage.adapters.outbound.rclone import RcloneCloud, RcloneTool
from mcc.storage.application import cleanup, report, restore, trash
from mcc.storage.application.health import RcloneConfigCheck, RcloneVersionCheck, RemotesCheck
from mcc.storage.application.pull import Hooks, PullOrder, cloud_manifest, pull
from mcc.storage.application.push import Order, push
from mcc.storage.application.resolve import Resolved, ResolveHooks, ResolveOrder, resolve
from mcc.storage.application.status import (
    COMMON,
    COMMON_PARTS,
    VOICE_PARTS,
    CloudBackend,
    LocalFiles,
    look,
    missing_voices,
    project_parts,
)
from mcc.storage.domain.cleanup import Render
from mcc.storage.domain.compare import Change
from mcc.storage.domain.restore import Item
from mcc.workspace.api import (
    ProjectChange,
    SyncSettings,
    account_hold,
    check_incoming,
    configured_store,
    declared_host_role,
    identify_store,
    inheritable_store_lock,
    new_sync_site,
    note_change,
    project_hold,
    project_ids,
    scratch_folder,
    store_lock,
    sync_settings,
    video_records,
)

# What `mcc` rewrites or adds to in place.
_WRITTEN = (".yaml", ".yml", ".json", ".jsonl")
# Another push or pull of the same project may be copying a render.
_PUSH_TURN_S = 5.0
_PAUSE = WarningInfo(
    "PAUSE_IS_LOCAL",
    "El almacén está en pausa, pero `PAUSE` no se copia: las demás máquinas no la ven.",
)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (sync_base_schema(),)


def _offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not (cursor.isascii() and cursor.isdigit() and len(cursor) < 12):
        raise CommandError(
            USAGE_ERROR,
            "El valor de `--cursor` no es un cursor de esta lista.",
            "Usa el `next_cursor` de la página anterior.",
        )
    return int(cursor)


def _now() -> datetime:
    return datetime.now(UTC)


def _source_videos(project_id: str) -> tuple[cleanup.Source, int, list[WarningInfo]]:
    """The videos of the project as `workspace` reads them, its term, and what could not be
    read."""
    records = video_records(project_id)
    videos = tuple(
        cleanup.SourceVideo(
            v.video_id,
            v.folder,
            v.title,
            v.status,
            tuple(Render(r.kind, r.version, r.path, r.sha256) for r in v.renders),
            tuple(
                cleanup.SourcePublication(p.file_stem, p.path, p.content) for p in v.publications
            ),
            v.manifest_sha256,
            v.unreadable,
            v.shared_id,
        )
        for v in records.videos
    )
    notes = [cleanup.note(e.code, e.message) for e in records.failures]
    return cleanup.Source(videos, records.project_sha256), records.after_days, notes


def sync_commands(
    env: Mapping[str, str], publication: Callable[[str, bytes], object]
) -> typer.Typer:
    """`publication` raises if a content is not a valid publication document."""

    def status(project_id: str, common: bool, cursor: str | None, limit: int) -> CommandResult:
        offset = _offset(cursor)
        settings = sync_settings(project_id)
        if settings.remote is None:
            return CommandResult(
                data={"configured": False},
                text=f"«{project_id}» no tiene nube: no hay nada que comparar.",
            )
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, settings.remote)
        cloud.check_type()
        local = LocalTree(settings.store)
        looked = look(
            COMMON_PARTS if common else project_parts(project_id),
            COMMON if common else project_id,
            cloud=cloud,
            local=local,
            remote=settings.remote,
            include_raw=settings.include_raw and not common,
        )
        notes = [*_variable_notes(tool, settings.remote), *report.warnings(looked)]
        if not common:
            notes += _project_notes(settings, cloud, local)
        elif settings.paused:
            notes.append(_PAUSE)
        result = report.report(looked, COMMON if common else project_id, offset, limit)
        return replace(result, warnings=tuple(notes))

    def cleanup_command(project_id: str, cursor: str | None, limit: int) -> CommandResult:
        offset = _offset(cursor)
        settings = sync_settings(project_id)
        days = settings.cleanup_after_days
        if settings.remote is None:
            return CommandResult(
                data={
                    "configured": False,
                    "after_days": days,
                    "summary": {"videos": 0, "bytes": 0},
                    "recommended": [],
                    "not_recommended": [],
                    "next_cursor": None,
                },
                text=f"«{project_id}» no tiene nube: no hay nada que quitar.",
            )
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, settings.remote)
        cloud.check_type()
        # Read before looking: what changes in between no longer matches what is compared.
        source, days, unread = _source_videos(project_id)
        looked = look(
            project_parts(project_id),
            project_id,
            cloud=cloud,
            local=LocalTree(settings.store),
            remote=settings.remote,
            include_raw=settings.include_raw,
        )
        verdicts, invalid = cleanup.recommend(
            source, publication, looked, host_id=settings.host_id, now=_now(), after_days=days
        )
        result = cleanup.report(project_id, verdicts, days, offset, limit)
        notes = [*_variable_notes(tool, settings.remote), *report.warnings(looked)]
        return replace(result, warnings=(*notes, *unread, *invalid))

    def trash_command(
        project_id: str,
        videos: list[str],
        execute: bool,
        plan_id: str | None,
        source: str | None,
        actor: Actor,
        request_id: str,
    ) -> CommandResult:
        settings, remote = configured(project_id)
        order = trash.CleanupOrder(
            Order(
                project_id,
                project_parts(project_id),
                remote,
                settings.include_raw,
                execute,
                False,
                _run_id(request_id),
            ),
            tuple(videos),
            plan_id,
            source,
            actor,
            request_id,
        )
        host_role = declared_host_role()
        trash.check_request(order, host_role)
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, remote)
        local = LocalTree(settings.store)
        cloud.check_type()

        def record(marking: trash.Marking) -> tuple[WarningInfo, ...]:
            change = ProjectChange(
                marking.kind,
                marking.file.path,
                marking.file.video_id,
                marking.file.state.sha256,
                Actor.OWNER,
                request_id,
                source=source,
                remote=remote,
                after=marking.after,
            )
            return note_change(project_id, change)

        with locked(project_id, project_id, execute) as handle:
            if handle is not None:
                tool.inherit(handle)
            _, days, unread = _source_videos(project_id)
            hooks = trash.Hooks(
                lambda: _source_videos(project_id)[0],
                partial(_turn, local, project_id, False),
                lambda: project_hold(project_id),
                record,
                publication,
            )
            result = trash.cleanup(
                order,
                cloud,
                local,
                hooks,
                host_id=settings.host_id,
                now=_now(),
                after_days=days,
                host_role=host_role,
            )
        notes = [*unread, *_variable_notes(tool, remote)]
        return replace(result, warnings=(*result.warnings, *notes))

    def configured(project_id: str) -> tuple[SyncSettings, str]:
        settings = sync_settings(project_id)
        if settings.remote is None:
            raise CommandError(
                SYNC_NOT_CONFIGURED,
                f"«{project_id}» no tiene nube: no hay nada que copiar.",
                "Conéctalo con `mcc project set-sync`.",
                details={"project_id": project_id},
            )
        return settings, settings.remote

    def locked(project_id: str, unit: str, execute: bool) -> AbstractContextManager[int | None]:
        """One push or pull of a unit at a time on this machine; rclone inherits the lock,
        so one left running after `mcc` was killed still holds it. A plan takes no turn: it
        writes nothing, not even a lock."""
        if not execute:
            return nullcontext()
        return inheritable_store_lock(project_id, f"sync/{unit}", timeout=_PUSH_TURN_S)

    def push_command(
        project_id: str, common: bool, execute: bool, new_folder: bool, request_id: str
    ) -> CommandResult:
        settings, remote = configured(project_id)
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, remote)
        local = LocalTree(settings.store)
        unit = COMMON if common else project_id
        order = Order(
            unit,
            COMMON_PARTS if common else project_parts(project_id),
            remote,
            settings.include_raw and not common,
            execute,
            new_folder,
            _run_id(request_id),
        )
        cloud.check_type()
        with locked(project_id, unit, execute) as handle:
            if handle is not None:
                tool.inherit(handle)
            # Looked before anything is copied: a failure here must not hide what was.
            notes = _common_notes(settings) if common else _project_notes(settings, cloud, local)
            result = push(order, cloud, local, lambda: project_hold(project_id))
        notes += _variable_notes(tool, remote)
        return replace(result, warnings=(*result.warnings, *notes))

    def pull_command(
        project_id: str, common: bool, remote: str | None, execute: bool, request_id: str
    ) -> CommandResult:
        if common and remote is not None:
            raise CommandError(
                USAGE_ERROR,
                "`--remote` trae un proyecto por primera vez: no va con `--common`.",
                "Trae antes el proyecto y después lo común.",
            )
        first = remote is not None
        if remote is None:
            settings, remote = configured(project_id)
        else:
            settings = new_sync_site(project_id, remote)
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, remote)
        local = LocalTree(settings.store)
        unit = COMMON if common else project_id
        parts = COMMON_PARTS if common else project_parts(project_id)
        cloud.check_type()
        with locked(project_id, unit, execute) as handle:
            if handle is not None:
                tool.inherit(handle)
            include_raw = settings.include_raw and not common
            notes: list[WarningInfo] = []
            if first:
                # What the project says of itself is read from the cloud, and checked.
                document = check_incoming(
                    project_id, "project.yaml", cloud_manifest(cloud, parts[0])
                )
                assert document is not None
                include_raw = document["sync"]["include_raw"]
                if document["sync"]["remote"] != remote:
                    notes.append(
                        WarningInfo(
                            "SYNC_REMOTE_DIFFERS",
                            "El proyecto tiene anotado otro remoto: en esta máquina, cámbialo "
                            "con `mcc project set-sync` si aquel no existe.",
                        )
                    )
            order = PullOrder(
                unit,
                parts,
                remote,
                include_raw,
                execute,
                settings.host_id,
                _run_id(request_id),
                first,
            )

            def prepare() -> None:
                identify_store(project_id)

            def record(placed: list[str]) -> tuple[WarningInfo, ...]:
                # Only in the history of a project that is here.
                if common or (first and "project.yaml" not in placed):
                    return ()
                change = ProjectChange(
                    "project.sync_pulled",
                    project_id,
                    "cloud",
                    "local",
                    Actor.AGENT,
                    request_id,
                    reason=f"{len(placed)} archivos",
                )
                return note_change(project_id, change)

            notes += (
                _common_notes(settings) if common else _pull_notes(settings, cloud, local, remote)
            )
            turn = partial(_turn, local, project_id, common)
            hooks = Hooks(turn, partial(check_incoming, project_id), prepare, record, publication)
            result = pull(order, cloud, local, hooks)
        notes += _variable_notes(tool, remote)
        return replace(result, warnings=(*result.warnings, *notes))

    def resolve_command(
        project_id: str,
        common: bool,
        path: str,
        keep: str | None,
        plan_id: str | None,
        execute: bool,
        source: str | None,
        request_id: str,
    ) -> CommandResult:
        settings, remote = configured(project_id)
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, remote)
        local = LocalTree(settings.store)
        unit = COMMON if common else project_id
        order = ResolveOrder(
            unit,
            COMMON_PARTS if common else project_parts(project_id),
            remote,
            settings.include_raw and not common,
            path,
            keep,
            plan_id,
            execute,
            source,
            _run_id(request_id),
            settings.host_id,
        )
        scratch = ScratchTree(scratch_folder(project_id))

        def record(done: Resolved) -> tuple[WarningInfo, ...]:
            change = ProjectChange(
                "sync.conflict_resolved",
                done.path,
                f"local:{done.local_sha256} remote:{done.remote_sha256}",
                done.keep,
                Actor.OWNER if done.source else Actor.AGENT,
                request_id,
                reason="; ".join(done.files),
                source=done.source,
            )
            return note_change(project_id, change)

        cloud.check_type()
        with locked(project_id, unit, execute) as handle:
            if handle is not None:
                tool.inherit(handle)
            turn = partial(_turn, local, project_id, common)
            hooks = ResolveHooks(turn, partial(check_incoming, project_id), publication, record)
            result = resolve(order, cloud, local, scratch, hooks)
        return replace(result, warnings=(*result.warnings, *_variable_notes(tool, remote)))

    def restore_command(
        project_id: str,
        videos: list[str],
        execute: bool,
        source: str | None,
        request_id: str,
    ) -> CommandResult:
        settings, remote = configured(project_id)
        order = restore.RestoreOrder(
            Order(
                project_id,
                project_parts(project_id),
                remote,
                settings.include_raw,
                execute,
                False,
                _run_id(request_id),
            ),
            tuple(videos),
            source,
        )
        restore.check_request(order)
        tool = RcloneTool(env)
        cloud = RcloneCloud(tool, remote)
        local = LocalTree(settings.store)
        cloud.check_type()

        def record(item: Item) -> tuple[WarningInfo, ...]:
            change = ProjectChange(
                "sync.cloud_restored",
                item.path,
                item.video_id,
                item.mark.sha256,
                Actor.OWNER,
                request_id,
                source=source,
                remote=remote,
                after=item.mark.at,
            )
            return note_change(project_id, change)

        with locked(project_id, project_id, execute) as handle:
            if handle is not None:
                tool.inherit(handle)
            records = video_records(project_id)
            known = tuple(restore.Video(v.video_id, v.folder) for v in records.videos)
            unread = [cleanup.note(e.code, e.message) for e in records.failures]
            result = restore.restore(
                order,
                known,
                cloud,
                local,
                lambda: project_hold(project_id),
                record,
                tuple(unread),
            )
        notes = [*unread, *_variable_notes(tool, remote)]
        return replace(result, warnings=(*result.warnings, *notes))

    return sync_app(
        status,
        push_command,
        pull_command,
        resolve_command,
        cleanup_command,
        trash_command,
        restore_command,
    )


def _variable_notes(tool: RcloneTool, remote: str) -> list[WarningInfo]:
    """By name alone: a value may be a key."""
    ignored = tool.ignored_variables(remote.partition(":")[0])
    if not ignored:
        return []
    return [
        WarningInfo(
            "RCLONE_VARIABLES_IGNORED",
            "rclone no recibe estas variables, así que no cuentan: "
            f"{printable(', '.join(ignored))}. De un remoto solo pasan `_TYPE`, `_SCOPE`, "
            "`_CLIENT_ID`, `_CLIENT_SECRET` y `_TOKEN`, y solo si está `_TYPE`.",
        )
    ]


def _project_notes(
    settings: SyncSettings, cloud: CloudBackend, local: LocalFiles
) -> list[WarningInfo]:
    """For `status`: whether a paid voice is on one side only, and the pause."""
    assert settings.remote is not None
    notes = []
    voices = look(
        VOICE_PARTS, COMMON, cloud=cloud, local=local, remote=settings.remote, include_raw=False
    )
    if missing_voices(voices):
        notes.append(
            WarningInfo(
                "COMMON_NOT_SYNCED",
                "Hay voces pagadas que solo están en un lado: míralas con "
                "`mcc sync status --common` antes de pedir una voz.",
            )
        )
    if settings.paused:
        notes.append(_PAUSE)
    return notes


def _turn(
    local: LocalFiles, project_id: str, common: bool, path: str
) -> AbstractContextManager[None]:
    """The turn of whoever writes that path, held while a file is put in place or copied."""
    pieces = path.split("/")
    if common and pieces[0] == "accounts" and len(pieces) > 2:
        return account_hold(pieces[1])
    if not common and (video := _video_id(local, project_id, pieces)):
        return _video_turn(project_id, video)
    if not common and path.endswith(_WRITTEN):
        return project_hold(project_id)
    return nullcontext()


def _video_id(local: LocalFiles, project_id: str, pieces: list[str]) -> str | None:
    """The identifier of the video whose folder that path of the project is inside of. None
    without a manifest here that says it: then no order can be working on the video."""
    if len(pieces) < 3 or pieces[0] != "videos":
        return None
    try:
        content = b"".join(local.read(("projects", project_id, *pieces[:2], "video.json")))
        found = json.loads(content)["id"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return found if isinstance(found, str) else None


@contextmanager
def _video_turn(project_id: str, video_id: str) -> Iterator[None]:
    """The turn that `voice` holds on a video, and then that of the project, in its order."""
    with (
        store_lock(project_id, f"video/{video_id}", timeout=_PUSH_TURN_S),
        project_hold(project_id),
    ):
        yield


def _run_id(request_id: str) -> str:
    return f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{request_id}"


def _common_notes(settings: SyncSettings) -> list[WarningInfo]:
    return [_PAUSE] if settings.paused else []


def _pull_notes(
    settings: SyncSettings, cloud: CloudBackend, local: LocalFiles, remote: str
) -> list[WarningInfo]:
    """How many paid voices are still to be brought (E06-REQ-03.17), and the pause."""
    notes = []
    voices = look(VOICE_PARTS, COMMON, cloud=cloud, local=local, remote=remote, include_raw=False)
    wanted = (Change.PULL, Change.DELETED_LOCAL)
    if missing := sum(d.change in wanted for d in voices.comparison.differences):
        notes.append(
            WarningInfo(
                "COMMON_NOT_SYNCED",
                f"Faltan {missing} voces comunes por traer: pedir una voz podría pagarla otra "
                "vez. Usa antes `mcc sync pull --common`.",
            )
        )
    if settings.paused:
        notes.append(_PAUSE)
    return notes


def health_checks(
    repository: Callable[[], Path], env: Mapping[str, str]
) -> tuple[HealthCheck, ...]:
    """Profile `sync`."""
    rclone = RcloneTool(env)
    install = InstallHint(
        "descarga rclone 1.76.1 de https://downloads.rclone.org/v1.76.1/ y ponlo en .venv/bin",
        "brew install rclone",
    )
    configure = InstallHint("rclone config", "rclone config")

    def connected() -> Mapping[str, str]:
        remotes = {}
        for project_id in project_ids():
            settings = sync_settings(project_id)
            if settings.remote is not None:
                remotes[project_id] = settings.remote
        return remotes

    def forbidden() -> Mapping[str, str]:
        folders = {"repositorio": str(repository().resolve())}
        # From the settings alone: a project that cannot be read does not hide the store,
        # and a store in doubt fails the check.
        if store := configured_store():
            folders["almacén"] = store
        return folders

    return (
        RcloneVersionCheck(rclone, install),
        RcloneConfigCheck(rclone, forbidden, connected, configure),
        RemotesCheck(rclone, connected, configure),
    )
