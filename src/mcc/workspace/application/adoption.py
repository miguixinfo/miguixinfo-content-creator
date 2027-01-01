"""Adopt a project and its videos from another system, adding only what is missing (AD-28).

Every write is a `create` or a `replace` of the manifest just read, under the same turns as
any other order. Publishing is never enabled and nothing in the store is overwritten.
"""

from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace
from typing import Any, Protocol

from mcc.shared.api import (
    ALREADY_EXISTS,
    MANIFEST_INVALID,
    PROJECT_NOT_FOUND,
    Actor,
    CommandError,
    Event,
    shown,
)
from mcc.workspace.application.history import EventLog, record
from mcc.workspace.application.projects import Manifests, ManifestStore, Projects, Snapshot
from mcc.workspace.domain import adoption, approval, permissions
from mcc.workspace.domain.config import CONTENT_ROOT, HOST_ID, WORK_DIRS, Setting
from mcc.workspace.domain.permissions import ACCOUNT_FILE, ACCOUNTS
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    PROJECTS,
    STORE_FILE,
    Kind,
    NewProject,
    Status,
    project_document,
)
from mcc.workspace.domain.video import (
    METRICS,
    VIDEO_FILE,
    VIDEOS,
    NewVideo,
    VideoKind,
    VideoStatus,
    folder_name,
    video_document,
)

Document = dict[str, Any]


class RenderIntake(Protocol):
    def add(self, folder: str, path: str, source: str, sha256: str) -> None:
        """Copy `source`, which is only read, into a video folder; never over another file.

        Raises `RENDER_CHANGED` if what is copied does not have that fingerprint.
        """
        ...


class FileIntake(Protocol):
    def state(self, root: str, path: str, content: bytes) -> str:
        """`absent`, `identical` or `conflict`; nothing is written."""
        ...

    def add(self, root: str, path: str, content: bytes) -> adoption.AddedFile:
        """Write it only if nothing is there, and check what was written."""
        ...


@dataclass(frozen=True)
class Adoption:
    projects: Projects
    events: Callable[[str], EventLog]
    renders: RenderIntake
    new_video_id: Callable[[], str]
    new_render_id: Callable[[], str]
    new_event_id: Callable[[], str]
    now: Callable[[], str]
    files: FileIntake

    def videos(self, project_id: str, writes: bool) -> tuple[adoption.StoredVideo, ...]:
        """The videos of a project that exists; `writes` refuses an archived one."""
        manifests, _ = self.projects.open_project(project_id, writes)
        manifests.root().read(STORE_FILE)
        self.projects.snapshot(manifests.project(project_id), project_id)
        found = []
        for name in manifests.video_folders(project_id):
            video = manifests.video(project_id, name).read(VIDEO_FILE)
            if video is None:
                continue
            found.append(
                adoption.StoredVideo(
                    name,
                    video["id"],
                    video["title"],
                    video["status"],
                    (video.get("legacy") or {}).get("source"),
                    tuple((r["render_id"], r["sha256"]) for r in video["renders"]),
                    (video["approval"]["render_id"], video["approval"]["sha256"])
                    if video["status"] == VideoStatus.APPROVED and video["approval"]
                    else None,
                )
            )
        return tuple(found)

    def file(self, project_id: str, path: str, content: bytes, dry_run: bool) -> adoption.AddedFile:
        """Add one input to a project, or a paid voice to the shared cache (INV-13).

        It is never written over: the same bytes are left alone and others are a conflict.
        """
        shared = adoption.is_voice_file(path)
        if not (shared or adoption.is_project_file(path)):
            raise ValueError("not a file that can be adopted")
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(project_id)
        self.projects.snapshot(project_store, project_id)
        root = manifests.root().path("shared") if shared else project_store.path("")
        if dry_run:
            state = self.files.state(root, path, content)
            return adoption.AddedFile("copied" if state == "absent" else state, False)
        # The write is create-only by itself; the turn only keeps the orders of one machine
        # from doing the same work twice.
        with self.projects.lock(settings, project_store.path(PROJECT_FILE)):
            return self.files.add(root, path, content)

    def write_roots(self) -> tuple[str, tuple[str, ...]]:
        """The checked store and the work folders that orders write to. Writes nothing."""
        settings = self.projects.workspace.check(self.projects.workspace.settings({}))
        store = settings[CONTENT_ROOT].value
        assert store is not None  # the guard rejects a missing store
        work = tuple(v for k in WORK_DIRS if (v := settings[k].value) is not None)
        return store, work

    def project(
        self, seed: adoption.ProjectSeed, request_id: str, dry_run: bool
    ) -> adoption.AdoptedProject:
        manifests, settings = self.projects.open_store(writes=not dry_run)
        root = manifests.root()
        store = manifests.project(seed.project_id)
        account_store = manifests.account(seed.account.account_id)
        with ExitStack() as locks:
            if not dry_run:
                # The store first, then the project and the account, as every order does.
                for key in (
                    root.path(STORE_FILE),
                    store.path(PROJECT_FILE),
                    account_store.path(ACCOUNT_FILE),
                ):
                    locks.enter_context(self.projects.lock(settings, key))
            identified = root.read(STORE_FILE) is not None
            existing = store.load(PROJECT_FILE)
            account = account_store.load(ACCOUNT_FILE)

            # Everything is decided and checked before the first write.
            project, changes, outcomes = _project(
                seed, None if existing is None else existing.document, self.now()
            )
            account_document, account_outcome = _account(
                seed.account, None if account is None else account.document
            )
            writes: list[tuple[str, Callable[[], bool]]] = []
            creates: list[str] = []
            synced: list[bool] = []

            def plan(write: Callable[[], Any]) -> Callable[[], bool]:
                def run() -> bool:
                    written = write()
                    synced.append(written.synced)
                    return bool(written.changed)

                return run

            if not identified:
                document = self.projects.new_store()
                root.check(STORE_FILE, document)
                creates.append(STORE_FILE)
                writes.append(("store", plan(lambda: root.create(STORE_FILE, document))))
            if account is None or account_document != account.document:
                account_store.check(ACCOUNT_FILE, account_document)
                if account is None:
                    creates.append(f"{ACCOUNTS}/{seed.account.account_id}/{ACCOUNT_FILE}")
                    write = plan(lambda: account_store.create(ACCOUNT_FILE, account_document))
                else:
                    write = plan(
                        lambda: account_store.replace(
                            ACCOUNT_FILE, account_document, account.fingerprint
                        )
                    )
                writes.append(("account", write))
            if existing is None or project != existing.document:
                store.check(PROJECT_FILE, project)
                if existing is None:
                    creates.append(f"{PROJECTS}/{seed.project_id}/{PROJECT_FILE}")
                    write = plan(lambda: store.create(PROJECT_FILE, project))
                else:
                    write = plan(lambda: store.replace(PROJECT_FILE, project, existing.fingerprint))
                writes.append(("project", write))

            done: dict[str, bool] = {}
            recorded: list[bool] = []
            if not dry_run:
                for name, run in writes:
                    done[name] = run()
                if done.get("project"):
                    for change, source in changes:
                        noted = self._record(
                            settings,
                            store.path(""),
                            request_id,
                            change.event_type,
                            change.subject_id,
                            (change.before, change.after),
                            source,
                        )
                        recorded.append(noted)
        publishing = account_document["publishing"]
        return adoption.AdoptedProject(
            changed=any(done.values()),
            project=outcomes["project"],
            account=account_outcome,
            enabled=publishing["enabled"],
            runner=publishing["runner"],
            authorization=outcomes["authorization"],
            budgets=tuple(
                (b.provider, b.unit, outcomes[f"budget:{b.provider}:{b.unit}"])
                for b in seed.budgets
            ),
            creates=tuple(creates),
            synced=all(synced),
            history_recorded=all(recorded),
            niche=project.get("niche"),
            name=project.get("name"),
            pending=dry_run and bool(writes),
        )

    def video(
        self, seed: adoption.VideoSeed, request_id: str, dry_run: bool
    ) -> adoption.AdoptedVideo:
        manifests, settings = self.projects.open_project(seed.project_id, writes=not dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(seed.project_id)
        name = folder_name(seed.date, seed.slug)
        folder = manifests.video(seed.project_id, name)
        relative = f"{PROJECTS}/{seed.project_id}/{VIDEOS}/{name}"
        with ExitStack() as locks:
            if not dry_run:
                locks.enter_context(self.projects.lock(settings, project_store.path(PROJECT_FILE)))
            project = _project_for_video(seed, project_store.read(PROJECT_FILE), dry_run)
            existing = folder.load(VIDEO_FILE)
            document = self._document(seed, manifests, project)
            if existing is not None:
                found = _compare(seed, relative, document, existing.document)
                if found.outcome == "conflict":
                    return found
                return self._note(
                    settings,
                    project_store,
                    folder,
                    existing,
                    found,
                    seed.legacy,
                    request_id,
                    dry_run,
                )
            if project["status"] == Status.ARCHIVED:
                return adoption.AdoptedVideo(False, "conflict", relative, "", None, ("project",))
            # Checked before the file is copied: a refusal leaves nothing behind.
            folder.check(VIDEO_FILE, document)
            if dry_run:
                return adoption.AdoptedVideo(
                    False, "imported", relative, document["status"], None, pending=True
                )
            if seed.file is not None:
                self.renders.add(
                    folder.path(""), adoption.FIRST_RENDER, seed.file.path, seed.file.sha256
                )
            written = folder.create(VIDEO_FILE, document)
            recorded = True
            if written.changed:
                recorded = self._record(
                    settings,
                    project_store.path(""),
                    request_id,
                    adoption.VIDEO_IMPORTED,
                    document["id"],
                    ("none", document["status"]),
                    str(seed.legacy["source"]),
                )
        return adoption.AdoptedVideo(
            written.changed,
            "imported",
            relative,
            document["status"],
            document["id"],
            synced=written.synced,
            history_recorded=recorded,
        )

    def measurements(
        self,
        project_id: str,
        account_id: str,
        date: str,
        slug: str,
        source: str,
        rows: Sequence[Mapping[str, Any]],
        request_id: str,
        dry_run: bool,
    ) -> adoption.AdoptedMeasurements | None:
        """Append the measurements that a video adopted from their source still lacks.

        None if no video was adopted from it. Raises `MANIFEST_INVALID` if the stored file
        cannot be read; nothing of it is ever rewritten (AD-22).
        """
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(project_id)
        name = folder_name(date, slug)
        folder = manifests.video(project_id, name)
        with ExitStack() as locks:
            if not dry_run:
                locks.enter_context(self.projects.lock(settings, project_store.path(PROJECT_FILE)))
            video = folder.read(VIDEO_FILE)
            if video is None or (video.get("legacy") or {}).get("source") != source:
                return None
            previous = manifests.metrics(project_id, name, account_id)
            appended = adoption.append_measurements(previous, source, rows)
            if appended is None:
                # With nothing to add, a broken file stops nothing.
                if not rows:
                    return adoption.AdoptedMeasurements()
                path = f"{folder.path(METRICS)}/{account_id}.jsonl"
                raise CommandError(
                    MANIFEST_INVALID,
                    f"No se puede leer «{path}»; no se le añade nada.",
                    "Corrige la línea rota; mcc no la ha cambiado.",
                    details={"path": path},
                )
            found = appended.found
            if not found.added or dry_run:
                return found
            written = manifests.write_metrics(
                project_id, name, account_id, appended.content, previous
            )
            recorded = True
            if written.changed:
                recorded = self._record(
                    settings,
                    project_store.path(""),
                    request_id,
                    adoption.MEASUREMENTS_IMPORTED,
                    video["id"],
                    (str(appended.before), str(appended.before + found.added)),
                    source,
                )
        return replace(found, synced=written.synced, history_recorded=recorded)

    def knowledge(
        self, project_id: str, path: str, status: str, source: str, request_id: str
    ) -> bool:
        """Note in the history a card of the project brought in; False if it could not."""
        manifests, settings = self.projects.open_project(project_id, writes=True)
        return self._record(
            settings,
            manifests.project(project_id).path(""),
            request_id,
            adoption.KNOWLEDGE_IMPORTED,
            path,
            ("none", status),
            source,
        )

    def publication(
        self,
        project_id: str,
        date: str,
        slug: str,
        facts: Mapping[str, Any],
        request_id: str,
        dry_run: bool,
    ) -> adoption.AdoptedVideo | None:
        """Record a publication on a video adopted earlier from `facts["source"]`.

        For a card that can no longer be read; None if no video was adopted from it.
        """
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(project_id)
        name = folder_name(date, slug)
        folder = manifests.video(project_id, name)
        relative = f"{PROJECTS}/{project_id}/{VIDEOS}/{name}"
        with ExitStack() as locks:
            if not dry_run:
                locks.enter_context(self.projects.lock(settings, project_store.path(PROJECT_FILE)))
            existing = folder.load(VIDEO_FILE)
            if existing is None:
                return None
            video = existing.document
            if (video.get("legacy") or {}).get("source") != facts["source"]:
                return None
            found = adoption.AdoptedVideo(False, "existing", relative, video["status"], video["id"])
            return self._note(
                settings, project_store, folder, existing, found, facts, request_id, dry_run
            )

    def _note(
        self,
        settings: Mapping[str, Setting],
        project_store: ManifestStore,
        folder: ManifestStore,
        existing: Snapshot,
        found: adoption.AdoptedVideo,
        seen: Mapping[str, Any],
        request_id: str,
        dry_run: bool,
    ) -> adoption.AdoptedVideo:
        """Write down the publication facts of the source on a video that is already there.

        Nothing else of the video changes, whoever changed it and whatever its state.
        """
        video = existing.document
        stored = video.get("legacy") or {}
        before = stored.get("publication")
        found = replace(found, previous_publication=str(before))
        updated = adoption.with_publication(stored, seen)
        if updated is None:
            return found
        document = video | {"legacy": updated, "revision": video["revision"] + 1}
        if dry_run:
            folder.check(VIDEO_FILE, document)
            return replace(found, pending=True)
        written = folder.replace(VIDEO_FILE, document, existing.fingerprint)
        recorded = True
        if written.changed:
            recorded = self._record(
                settings,
                project_store.path(""),
                request_id,
                adoption.PUBLICATION_RECORDED,
                video["id"],
                (str(before), updated["publication"]),
                str(seen["source"]),
            )
        return replace(
            found, changed=written.changed, synced=written.synced, history_recorded=recorded
        )

    def _document(
        self, seed: adoption.VideoSeed, manifests: Manifests, project: Document
    ) -> Document:
        new = NewVideo(
            seed.project_id,
            seed.slug,
            seed.date,
            seed.title,
            None,
            seed.length_class,
            None,
            None,
            None,
        )
        document = video_document(new, self.new_video_id(), VideoKind.GENERATED)
        document["legacy"] = dict(seed.legacy)
        if seed.reserve:
            document["reserve"] = True
        if seed.idea:
            return document
        if seed.file is None:
            return document | {"status": VideoStatus.ARCHIVED.value}
        render: Document = {
            "render_id": self.new_render_id(),
            "version": 1,
            "path": adoption.FIRST_RENDER,
            "kind": approval.RenderKind.FINAL.value,
            "sha256": seed.file.sha256,
            "duration_s": seed.file.duration_s,
        }
        document["renders"] = [render]
        standing = adoption.standing_reference(project, seed.account_id)
        usable = project["status"] == Status.ACTIVE and not manifests.paused()
        if not seed.delivered or standing is None or not usable:
            return document | {"status": VideoStatus.REVIEW.value}
        reference, source = standing
        at = self.now()
        granted = {
            "render_id": render["render_id"],
            "sha256": render["sha256"],
            "approved_by": approval.Approver.STANDING.value,
            "approved_at": at,
            "source": source,
            "authorization": reference,
        }
        entry = approval.decision(
            "approved",
            at,
            Actor.MIGRATION.value,
            render["render_id"],
            render["sha256"],
            approved_by=granted["approved_by"],
            source=source,
            authorization=reference,
        )
        return document | {
            "status": VideoStatus.APPROVED.value,
            "approval": granted,
            "decisions": [entry],
        }

    def _record(
        self,
        settings: Mapping[str, Setting],
        project_folder: str,
        request_id: str,
        event_type: str,
        subject_id: str,
        states: tuple[str, str],
        source: str,
    ) -> bool:
        """False if the line could not be added to the history."""
        host_id = settings[HOST_ID].value
        assert host_id is not None  # the store was opened to write
        event = Event(
            event_id=self.new_event_id(),
            at=self.now(),
            host_id=host_id,
            actor=Actor.MIGRATION,
            type=event_type,
            subject_id=subject_id,
            from_state=states[0],
            to_state=states[1],
            request_id=request_id,
            source=source,
        )
        return not record(self.events(project_folder), event)


Changes = list[tuple[permissions.PermissionChange, str]]


def _project(
    seed: adoption.ProjectSeed, existing: Document | None, now: str
) -> tuple[Document, Changes, dict[str, str]]:
    """The manifest with what was missing, the permissions that adds and what happened."""
    if existing is None:
        new = NewProject(seed.project_id, seed.name, Kind.GENERATED.value, seed.niche, "es-ES")
        document = project_document(new)
    else:
        if existing["project_id"] != seed.project_id or existing["kind"] != Kind.GENERATED:
            raise CommandError(
                ALREADY_EXISTS,
                f"Ya existe el proyecto «{seed.project_id}» con otros datos.",
                "La importación no lo cambia: revísalo con `mcc project show`.",
                details={"project_id": seed.project_id, "fields": ["kind"]},
            )
        document = dict(existing)
    outcomes = {"project": "created" if existing is None else "existing"}
    changes: Changes = []
    account_id = seed.account.account_id
    archived = document["status"] == Status.ARCHIVED
    history = [e for e in document["authorizations"] if e["account_id"] == account_id]
    # An account unlinked by hand stays unlinked.
    if account_id not in document["accounts"] and not history and not archived:
        document["accounts"] = [*document["accounts"], account_id]
    if not document["excluded_topics"]:
        document["excluded_topics"] = list(seed.excluded_topics)

    if seed.grant is None:
        outcomes["authorization"] = "not_in_source"
    elif history:
        in_force = any(e["revoked_at"] is None for e in history)
        outcomes["authorization"] = "existing" if in_force else "revoked_kept"
    elif account_id not in document["accounts"]:
        outcomes["authorization"] = "kept_archived"
    else:
        change = permissions.grant(
            document,
            account_id,
            permissions.Mode.STANDING,
            (),
            seed.grant.source,
            seed.grant.decided_at,
        )
        assert change is not None  # there was none
        document = change.document
        changes.append((change, seed.grant.source))
        outcomes["authorization"] = "created"

    for budget in seed.budgets:
        key = f"budget:{budget.provider}:{budget.unit}"
        if any(
            (e["provider"], e["unit"]) == (budget.provider, budget.unit)
            for e in document["budgets"]
        ):
            outcomes[key] = "existing"
        elif archived:
            outcomes[key] = "kept_archived"
        else:
            change = permissions.set_budget(
                document,
                budget.provider,
                budget.unit,
                budget.daily,
                budget.monthly,
                budget.source,
                budget.decided_at,
            )
            assert change is not None  # there was none
            document = change.document
            changes.append((change, budget.source))
            outcomes[key] = "created"
    return document, changes, outcomes


def _account(seed: adoption.AccountSeed, existing: Document | None) -> tuple[Document, str]:
    new = permissions.NewAccount(
        seed.account_id,
        seed.platform,
        seed.handle,
        seed.timezone,
        seed.credential_ref,
        seed.runner,
    )
    limits = {"max_per_day": seed.max_per_day, "stale_after_h": seed.stale_after_h}
    if existing is None:
        document = permissions.account_document(new)
        document["publishing"] |= limits
        return document, "created"
    fields = [
        name
        for name in ("account_id", "platform", "handle")
        if existing[name] != getattr(seed, name)
    ]
    if fields:
        raise CommandError(
            ALREADY_EXISTS,
            f"Ya existe la cuenta «{seed.account_id}» con otros datos.",
            "La importación no la cambia: revísala con `mcc account show`.",
            details={"account_id": seed.account_id, "fields": fields},
        )
    publishing = dict(existing["publishing"])
    # A limit that somebody already set stays.
    for name, value in limits.items():
        if publishing[name] is None:
            publishing[name] = value
    return existing | {"publishing": publishing}, "existing"


def _project_for_video(
    seed: adoption.VideoSeed, document: Document | None, dry_run: bool
) -> Document:
    """The project of a video. A dry run reads it as the project seed would leave it."""
    if not dry_run:
        if document is None:
            raise CommandError(
                PROJECT_NOT_FOUND,
                f"No existe el proyecto «{shown(seed.project_id)}».",
                "Adopta antes el proyecto.",
                details={"project_id": shown(seed.project_id)},
            )
        return document
    if document is None:
        new = NewProject(seed.project_id, seed.project_id, Kind.GENERATED.value, None, "es-ES")
        document = project_document(new)
    history = [e for e in document["authorizations"] if e["account_id"] == seed.account_id]
    if seed.grant is None or history or document["status"] == Status.ARCHIVED:
        return document
    change = permissions.grant(
        document,
        seed.account_id,
        permissions.Mode.STANDING,
        (),
        seed.grant.source,
        seed.grant.decided_at,
    )
    assert change is not None  # there was none
    accounts = sorted({*document["accounts"], seed.account_id})
    return change.document | {"accounts": accounts}


def _compare(
    seed: adoption.VideoSeed, folder: str, wanted: Document, existing: Document
) -> adoption.AdoptedVideo:
    """What to say about a video that is already there, before any publication is noted."""
    status, video_id = existing["status"], existing["id"]
    legacy = existing.get("legacy") or {}
    if legacy.get("source") != seed.legacy["source"]:
        return adoption.AdoptedVideo(False, "conflict", folder, status, video_id, ("legacy",))
    differences = adoption.source_differences(wanted, existing)
    if adoption.changed_by_mcc(existing):
        outcome = "kept_changed"
    else:
        outcome = "source_changed" if differences else "existing"
    return adoption.AdoptedVideo(False, outcome, folder, status, video_id, differences)
