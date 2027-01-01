"""Create, show and move the videos of a project, and record their facts (E02-REQ-05, INV-9).

Every order names its project and only looks inside it (INV-13). The table of states is
checked first and the proof of a step after it; a step whose proof nobody can give yet is
refused.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from mcc.shared.api import (
    ALREADY_EXISTS,
    EVIDENCE_MISSING,
    INVALID_FACT,
    INVALID_IDENTIFIER,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    VIDEO_NOT_FOUND,
    CommandError,
    CommandResult,
    Event,
    WarningInfo,
)
from mcc.workspace.application.history import EventLog, record
from mcc.workspace.application.permissions import Order
from mcc.workspace.application.projects import (
    Manifests,
    ManifestStore,
    Projects,
    Snapshot,
    sync_warnings,
)
from mcc.workspace.domain.config import HOST_ID, Setting
from mcc.workspace.domain.permissions import is_text
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    PROJECTS,
    STORE_FILE,
    Status,
    is_project_id,
)
from mcc.workspace.domain.video import (
    DECISIONS,
    FACT_ADDED,
    HYPOTHESIS_SET,
    PUBLICATIONS,
    RESERVE_SET,
    STATUS_EVENTS,
    TRANSITIONS,
    VIDEO_FILE,
    VIDEOS,
    Evidence,
    NewVideo,
    VideoKind,
    VideoSheet,
    VideoStatus,
    allowed_targets,
    differences,
    folder_name,
    is_folder_date,
    is_kind_of_project,
    is_source_date,
    is_source_url,
    is_video_id,
    required_evidence,
    video_document,
    video_kind,
)

Document = dict[str, Any]
_MISSING: dict[Evidence, str] = {
    Evidence.HYPOTHESIS: "la hipótesis del vídeo (`experiment`)",
    Evidence.VALID_SCRIPT: "un guion válido",
    Evidence.REVIEWED_FRAMES: "la hoja de fotogramas revisada",
    Evidence.VALID_EDL: "un `edl.json` válido",
    Evidence.QUALITY_PASSED: "el control de calidad superado",
    Evidence.QUALITY_FAILED: "el control de calidad fallado",
    Evidence.NEW_FINAL_RENDER: "un render final nuevo",
}


# Whether the script in this folder of a video is valid now. It belongs to a module above.
ScriptProof = Callable[[str], bool]
# Whether the frame sheet of the composition of that video, as it is now, is on record as
# looked at. It belongs to a module above.
FramesProof = Callable[[VideoSheet], bool]
# Whether the quality control of the final render of that video is on record as passed, or as
# failed. They belong to a module above, which also gets the manifest.
QualityProof = Callable[[VideoSheet, Document], bool]


class EvidenceCheck(Protocol):
    def proven(self, evidence: Evidence, video: Document, sheet: VideoSheet) -> bool:
        """Whether it is on record; False also when nothing can tell yet."""
        ...


@dataclass(frozen=True)
class RecordedEvidence:
    """What `video.json` and the files of its folder prove. The rest arrives with E04 and E07.

    Nothing about them is kept: they are read again every time it is asked for.
    """

    valid_script: ScriptProof | None = None
    reviewed_frames: FramesProof | None = None
    quality_passed: QualityProof | None = None
    quality_failed: QualityProof | None = None

    def proven(self, evidence: Evidence, video: Document, sheet: VideoSheet) -> bool:
        if evidence == Evidence.VALID_SCRIPT:
            return self.valid_script is not None and self.valid_script(sheet.folder)
        if evidence == Evidence.REVIEWED_FRAMES:
            return self.reviewed_frames is not None and self.reviewed_frames(sheet)
        if evidence == Evidence.QUALITY_PASSED:
            return self.quality_passed is not None and self.quality_passed(sheet, video)
        if evidence == Evidence.QUALITY_FAILED:
            return self.quality_failed is not None and self.quality_failed(sheet, video)
        return evidence == Evidence.HYPOTHESIS and video["experiment"] is not None


@dataclass(frozen=True)
class Fact:
    """A claim as typed: each URL goes with the date in the same position."""

    claim: str
    urls: tuple[str, ...]
    dates: tuple[str, ...]
    checked_by: str | None


@dataclass(frozen=True)
class Reading:
    """What a change is decided from, all read while the turn is held."""

    manifests: Manifests
    project: Document
    folder: ManifestStore
    video: Document


@dataclass(frozen=True)
class Change:
    """The new document and what its event says."""

    document: Document
    event_type: str
    before: str
    after: str
    source: str | None = None
    reason: str | None = None
    # The instant the document holds, if the event has to say the same.
    at: str | None = None


# None when nothing would change.
Decision = Callable[[Reading], Change | None]


@dataclass(frozen=True)
class Videos:
    projects: Projects
    # The history of one project, given its folder.
    events: Callable[[str], EventLog]
    evidence: EvidenceCheck
    new_video_id: Callable[[], str]
    new_event_id: Callable[[], str]
    now: Callable[[], str]
    # The day in Europe/Madrid, `yyyymmdd`.
    today: Callable[[], str]

    def create(self, order: Order, new: NewVideo) -> CommandResult:
        date = self.today() if new.date is None else new.date
        _check(new, date)
        manifests, settings = self.projects.open_project(new.project_id, writes=not order.dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(new.project_id)
        name = folder_name(date, new.slug)
        folder = manifests.video(new.project_id, name)
        written = []
        with self._turn(order, settings, project_store):
            project = self.projects.snapshot(project_store, new.project_id).document
            kind = video_kind(project["kind"], new.kind)
            if kind is None:
                raise _invalid_value(
                    "kind",
                    f"El proyecto es `{project['kind']}`: en uno `mixed` indica `--kind`, y en "
                    "los demás el vídeo es del mismo tipo.",
                )
            document = video_document(new, self.new_video_id(), kind)
            existing = folder.read(VIDEO_FILE)
            if existing is not None:
                _require_own_folder(folder, existing, new.project_id, name, project["kind"])
                if fields := differences(document, existing):
                    raise CommandError(
                        ALREADY_EXISTS,
                        f"Ya existe el vídeo «{name}» con otros datos.",
                        "Usa otro nombre corto u otra fecha, o consúltalo con `mcc video show`.",
                        details={"video_id": existing["id"], "fields": fields},
                    )
                document = existing
            else:
                require_not_archived(new.project_id, project)
                if order.dry_run:
                    folder.check(VIDEO_FILE, document)
                else:
                    written.append(folder.create(VIDEO_FILE, document))
        changed = any(write.changed for write in written)
        data: Document = {"changed": changed, "video": document}
        if order.dry_run:
            path = f"{PROJECTS}/{new.project_id}/{VIDEOS}/{name}/{VIDEO_FILE}"
            data["plan"] = {"creates": [path] if existing is None else []}
            text = f"El vídeo «{name}»: no se ha escrito nada."
        elif changed:
            text = f"Vídeo «{name}» creado: {document['id']}."
        else:
            text = f"El vídeo «{name}» ya existía: {document['id']}. No cambia nada."
        return CommandResult(data=data, text=text, warnings=sync_warnings(*written))

    def show(self, project_id: str, video_id: str) -> CommandResult:
        require_video_id(video_id)
        manifests, _ = self.projects.open_project(project_id, writes=False)
        manifests.root().read(STORE_FILE)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        folder, snapshot = find(manifests, project_id, video_id, project["kind"])
        path = folder.path("")
        lines = [f"{key}: {value}" for key, value in snapshot.document.items()]
        return CommandResult(
            data={"video": snapshot.document, "path": path},
            text="\n".join([*lines, f"path: {path}"]),
        )

    def folder(self, project_id: str, video_id: str, writes: bool = False) -> str:
        """The folder of a video of this project (INV-13); to write in it, it has to take it."""
        require_video_id(video_id)
        manifests, _ = self.projects.open_project(project_id, writes=writes)
        manifests.root().read(STORE_FILE)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        if writes:
            require_not_archived(project_id, project)
        folder, _ = find(manifests, project_id, video_id, project["kind"])
        return folder.path("")

    def sheet(self, project_id: str, video_id: str) -> VideoSheet:
        """For who reads a video to build something from it; nothing is written."""
        require_video_id(video_id)
        manifests, _ = self.projects.open_project(project_id, writes=False)
        manifests.root().read(STORE_FILE)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        folder, snapshot = find(manifests, project_id, video_id, project["kind"])
        return _sheet_of(manifests, project, folder, snapshot.document)

    def document(self, project_id: str, video_id: str) -> Document:
        """`video.json` as it is; nothing is written."""
        require_video_id(video_id)
        manifests, _ = self.projects.open_project(project_id, writes=False)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        _, snapshot = find(manifests, project_id, video_id, project["kind"])
        return snapshot.document

    def render_seconds(self, project_id: str, video_id: str, render_id: str) -> float | None:
        """How long a registered render lasts; None if the video has none with that name."""
        require_video_id(video_id)
        manifests, _ = self.projects.open_project(project_id, writes=False)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        _, snapshot = find(manifests, project_id, video_id, project["kind"])
        renders = snapshot.document["renders"]
        return next((r["duration_s"] for r in renders if r["render_id"] == render_id), None)

    def transition(self, order: Order, video_id: str, target: VideoStatus) -> CommandResult:
        def decide(reading: Reading) -> Change | None:
            video = reading.video
            current = VideoStatus(video["status"])
            # Asking for what is already there is not a change (AD-4).
            if current == target:
                return None
            kind = VideoKind(video["kind"])
            _require_step(video_id, current, target, kind)
            evidence = required_evidence(current, target, kind)
            if evidence is not None and not self.evidence.proven(
                evidence,
                video,
                _sheet_of(reading.manifests, reading.project, reading.folder, video),
            ):
                hint = None
                if evidence == Evidence.HYPOTHESIS:
                    hint = (
                        f"Regístrala con `mcc video set-hypothesis {video_id} --project "
                        f"{order.project_id} --learning-id <aprendizaje> --variable <variable>` "
                        "y repite la orden."
                    )
                elif evidence == Evidence.REVIEWED_FRAMES:
                    hint = (
                        f"Genera la hoja con `mcc video frames {video_id} --project "
                        f"{order.project_id}`, mírala, anótalo con `--reviewed-by` y `--sheet` "
                        "y repite la orden."
                    )
                elif evidence in (Evidence.QUALITY_PASSED, Evidence.QUALITY_FAILED):
                    hint = (
                        f"Lo decide el control de calidad de `mcc video render {video_id} "
                        f"--project {order.project_id}`."
                    )
                elif evidence == Evidence.VALID_SCRIPT:
                    hint = (
                        f"Comprueba el guion con `mcc script validate {video_id} --project "
                        f"{order.project_id}`, corrígelo y repite la orden."
                    )
                raise _missing(evidence, current, target, hint)
            document = video | {"status": target.value}
            return Change(document, STATUS_EVENTS[target], current, target)

        data, warnings, before = self.change(order, video_id, decide)
        if order.dry_run:
            data["plan"] = {"from": before, "to": target.value}
        if before == target:
            text = f"El vídeo ya estaba en {target}: no cambia nada."
        elif order.dry_run:
            text = f"El vídeo pasaría de {before} a {target}."
        else:
            text = f"El vídeo pasa de {before} a {target}."
        return CommandResult(data=data, text=text, warnings=warnings)

    def set_hypothesis(
        self, order: Order, video_id: str, learning_id: str, variable: str
    ) -> CommandResult:
        """The hypothesis of an idea; what else its experiment says is kept."""
        _check_hypothesis(learning_id, variable)
        wanted = {"learning_id": learning_id, "variable": variable}

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            experiment = video["experiment"] or {"format": None, "hook": None}
            if experiment | wanted == video["experiment"]:
                return None
            status = video["status"]
            if status != VideoStatus.IDEA:
                raise CommandError(
                    INVALID_TRANSITION,
                    f"El vídeo está en {status}: la hipótesis solo se registra en una idea.",
                    "Crea otro vídeo para probar otra hipótesis.",
                    details={"from": status, "allowed": []},
                )
            document = video | {"experiment": experiment | wanted}
            return Change(document, HYPOTHESIS_SET, status, status)

        data, warnings, _ = self.change(order, video_id, decide)
        if order.dry_run:
            data["plan"] = {"experiment": wanted}
        text = "Hipótesis registrada." if data["changed"] else "No se ha escrito nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def set_reserve(self, order: Order, video_id: str, reserve: bool) -> CommandResult:
        """E05-REQ-10.4. It gives no permission: a reserve goes out as any other video."""

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            if video["reserve"] is reserve:
                return None
            status = video["status"]
            if status == VideoStatus.ARCHIVED and reserve:
                raise CommandError(
                    INVALID_TRANSITION,
                    "El vídeo está archivado y no puede ser reserva.",
                    "Elige otro vídeo.",
                    details={"from": status, "allowed": []},
                )
            before, after = ("no", "yes") if reserve else ("yes", "no")
            return Change(video | {"reserve": reserve}, RESERVE_SET, before, after)

        data, warnings, _ = self.change(order, video_id, decide)
        if order.dry_run:
            data["plan"] = {"reserve": reserve}
        text = "No se ha escrito nada."
        if data["changed"]:
            text = "Marcado como reserva." if reserve else "Ya no es reserva."
        return CommandResult(data=data, text=text, warnings=warnings)

    def add_fact(self, order: Order, video_id: str, fact: Fact) -> CommandResult:
        entry = _fact_entry(fact, datetime.now(UTC))

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            if entry in video["facts"]:
                return None
            status = video["status"]
            if status == VideoStatus.ARCHIVED:
                raise CommandError(
                    INVALID_TRANSITION,
                    "El vídeo está archivado y no admite cambios.",
                    "Crea otro vídeo.",
                    details={"from": status, "allowed": []},
                )
            document = video | {"facts": [*video["facts"], entry]}
            return Change(document, FACT_ADDED, status, status, fact.urls[0])

        data, warnings, _ = self.change(order, video_id, decide)
        text = "Dato registrado." if data["changed"] else "No se ha escrito nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def change(
        self, order: Order, video_id: str, decide: Decision
    ) -> tuple[Document, tuple[WarningInfo, ...], str]:
        """Read, decide, replace only if still the one read, and record it.

        Returns the data of the answer, its warnings and the status that was read.
        """
        require_video_id(video_id)
        project_id, dry_run = order.project_id, order.dry_run
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        manifests.root().read(STORE_FILE)
        project_store = manifests.project(project_id)
        warnings: tuple[WarningInfo, ...] = ()
        changed = False
        with self._turn(order, settings, project_store):
            project = self.projects.snapshot(project_store, project_id).document
            folder, snapshot = find(manifests, project_id, video_id, project["kind"])
            document = snapshot.document
            before: str = document["status"]
            if decided := decide(Reading(manifests, project, folder, document)):
                require_not_archived(project_id, project)
                document = decided.document | {"revision": snapshot.document["revision"] + 1}
                if dry_run:
                    folder.check(VIDEO_FILE, document)
                else:
                    written = folder.replace(VIDEO_FILE, document, snapshot.fingerprint)
                    changed = written.changed
                    host_id = settings[HOST_ID].value
                    assert host_id is not None  # the store was opened to write
                    event = Event(
                        event_id=self.new_event_id(),
                        at=decided.at or self.now(),
                        host_id=host_id,
                        actor=order.actor,
                        type=decided.event_type,
                        subject_id=video_id,
                        from_state=decided.before,
                        to_state=decided.after,
                        request_id=order.request_id,
                        reason=decided.reason,
                        source=decided.source,
                    )
                    log = self.events(project_store.path(""))
                    warnings = sync_warnings(written) + record(log, event)
        return {"changed": changed, "video": document}, warnings, before

    def _turn(
        self, order: Order, settings: dict[str, Setting], project: ManifestStore
    ) -> AbstractContextManager[None]:
        """The lock of the project, so that archiving it does not cross a change."""
        if order.dry_run:
            return nullcontext()
        return self.projects.lock(settings, project.path(PROJECT_FILE))


def _sheet_of(
    manifests: Manifests, project: Document, folder: ManifestStore, video: Document
) -> VideoSheet:
    return VideoSheet(
        folder.path(""),
        manifests.project(video["project_id"]).path(""),
        video["aspect"],
        video["project_id"],
        video["id"],
        video["status"],
        project["defaults"]["output_profile"],
        not TRANSITIONS[VideoStatus(video["status"])],
        (video.get("legacy") or {}).get("source"),
    )


def check_videos(
    manifests: Manifests, project_id: str, project_kind: str
) -> tuple[list[str], list[CommandError]]:
    """The video manifests of a project that can be used, and why the others cannot."""
    items: list[str] = []
    failures: list[CommandError] = []
    seen: set[str] = set()
    try:
        names = manifests.video_folders(project_id)
    except CommandError as error:
        return items, [error]
    for name in names:
        try:
            folder, snapshot = load_video(manifests, project_id, name, project_kind)
            if snapshot.document["id"] in seen:
                raise duplicate(folder)
        except CommandError as error:
            failures.append(error)
            continue
        seen.add(snapshot.document["id"])
        items.append(folder.path(VIDEO_FILE))
    return items, failures


@dataclass(frozen=True)
class StoredPublication:
    project_id: str
    path: str
    content: bytes


@dataclass(frozen=True)
class StoredPublications:
    files: tuple[StoredPublication, ...]
    # `publications/` folders whose video manifest is missing or cannot be read.
    orphans: tuple[str, ...]


def stored_publications(manifests: Manifests, account_id: str | None) -> StoredPublications:
    """The publications of the store, those of one account or every file (conflict copies
    too). Every `publications/` is looked into, also without a video (INV-7.1)."""
    files: list[StoredPublication] = []
    orphans: list[str] = []
    for project_id, name in manifests.publication_folders():
        folder = manifests.video(project_id, name)
        try:
            readable = folder.load(VIDEO_FILE) is not None
        except CommandError:
            readable = False
        if not readable:
            orphans.append(folder.path(PUBLICATIONS))
        names = [account_id] if account_id else manifests.publication_files(project_id, name)
        for stem in names:
            content = manifests.publication(project_id, name, stem)
            if content is not None:
                path = folder.path(f"{PUBLICATIONS}/{stem}.json")
                files.append(StoredPublication(project_id, path, content))
    return StoredPublications(tuple(files), tuple(orphans))


@dataclass(frozen=True)
class ReserveVideos:
    # (project, video), the oldest first.
    videos: tuple[tuple[str, str], ...]
    # How many projects and videos could not be read: they may be a reserve or not.
    unreadable: int


def reserves(manifests: Manifests, account_id: str) -> ReserveVideos:
    """Every reserve in the projects of the account."""
    found: list[tuple[str, str]] = []
    unreadable = 0
    for project_id in manifests.project_ids():
        try:
            project = manifests.project(project_id).read(PROJECT_FILE)
            if project is None or account_id not in project["accounts"]:
                continue
            names = manifests.video_folders(project_id)
        except CommandError:
            unreadable += 1
            continue
        for name in names:
            try:
                _, snapshot = load_video(manifests, project_id, name, project["kind"])
            except CommandError:
                unreadable += 1
                continue
            video = snapshot.document
            if video["reserve"] and video["status"] != VideoStatus.ARCHIVED:
                found.append((project_id, video["id"]))
    # The identifiers of the videos follow the order in which they were created.
    return ReserveVideos(tuple(sorted(found, key=lambda each: each[1])), unreadable)


def find(
    manifests: Manifests, project_id: str, video_id: str, project_kind: str
) -> tuple[ManifestStore, Snapshot]:
    """The video of this project with that identifier (INV-13.2).

    Every manifest is read: one that cannot be, or two with the same identifier, stop the
    search rather than let the video look missing or be the wrong one.
    """
    found: list[tuple[ManifestStore, Snapshot]] = []
    for name in manifests.video_folders(project_id):
        folder, snapshot = load_video(manifests, project_id, name, project_kind)
        if snapshot.document["id"] == video_id:
            found.append((folder, snapshot))
    if len(found) > 1:
        raise duplicate(found[1][0])
    if not found:
        raise CommandError(
            VIDEO_NOT_FOUND,
            f"El proyecto «{project_id}» no tiene el vídeo «{video_id}».",
            "Comprueba el identificador y el proyecto.",
            details={"project_id": project_id, "video_id": video_id},
        )
    return found[0]


def load_video(
    manifests: Manifests, project_id: str, name: str, project_kind: str
) -> tuple[ManifestStore, Snapshot]:
    folder = manifests.video(project_id, name)
    snapshot = folder.load(VIDEO_FILE)
    if snapshot is None:
        raise folder_problem(folder, "video.json", "no se puede leer")
    _require_own_folder(folder, snapshot.document, project_id, name, project_kind)
    return folder, snapshot


def _require_own_folder(
    folder: ManifestStore, video: Document, project_id: str, name: str, project_kind: str
) -> None:
    """That the manifest belongs where it is: its project, its folder and its kind."""
    if video["project_id"] != project_id:
        raise folder_problem(folder, "project_id", "no es el proyecto de su carpeta")
    date = name[:8]
    if not is_folder_date(date) or name != folder_name(date, video["slug"]):
        raise folder_problem(folder, "slug", "la carpeta no es `<aaaammdd>-<slug>`")
    if not is_kind_of_project(project_kind, video["kind"]):
        raise folder_problem(folder, "kind", f"el proyecto es `{project_kind}`")


def duplicate(folder: ManifestStore) -> CommandError:
    return folder_problem(folder, "id", "hay otro vídeo con el mismo identificador")


def folder_problem(folder: ManifestStore, field: str, reason: str) -> CommandError:
    path = folder.path(VIDEO_FILE)
    return CommandError(
        MANIFEST_INVALID,
        f"Manifiesto no válido «{path}», campo `{field}`: {reason}.",
        "Corrige el archivo o el nombre de la carpeta; mcc no lo ha cambiado.",
        details={"path": path, "field": field},
    )


def _require_step(
    video_id: str, current: VideoStatus, target: VideoStatus, kind: VideoKind
) -> None:
    """E02-REQ-05.2 and 05.5: a refusal says where the video may go."""
    allowed = allowed_targets(current, kind)
    order = DECISIONS.get(target)
    if target in allowed and order is None:
        return
    options = ", ".join(allowed) or "ninguno"
    hint = "Elige uno de los destinos posibles."
    if order is not None:
        hint = f"A {target} solo se llega con `{order}`."
    raise CommandError(
        INVALID_TRANSITION,
        f"El vídeo «{video_id}» no puede pasar de {current} a {target} con esta orden. "
        f"Destinos posibles: {options}.",
        hint,
        details={"from": current.value, "to": target.value, "allowed": [s.value for s in allowed]}
        | ({} if order is None else {"command": order}),
    )


def _missing(
    evidence: Evidence, current: VideoStatus, target: VideoStatus, hint: str | None
) -> CommandError:
    return CommandError(
        EVIDENCE_MISSING,
        f"Falta {_MISSING[evidence]} para pasar de {current} a {target}.",
        hint
        or "Aporta la prueba antes de repetir la orden; las que aún no se pueden comprobar "
        "impiden el paso.",
        details={"evidence": evidence.value, "from": current.value, "to": target.value},
    )


def require_not_archived(project_id: str, project: Document) -> None:
    if project["status"] == Status.ARCHIVED:
        raise CommandError(
            INVALID_TRANSITION,
            f"El proyecto «{project_id}» está archivado: sus vídeos no cambian.",
            "Un proyecto archivado ya no cambia.",
            details={"from": project["status"], "allowed": []},
        )


def require_video_id(video_id: str) -> None:
    # The value is not repeated: it could be a secret typed in the wrong place.
    if not is_video_id(video_id):
        raise CommandError(
            INVALID_IDENTIFIER,
            "El identificador del vídeo no es válido.",
            "Usa el `id` que devuelve `mcc video create`: `vid_` y 26 caracteres.",
        )


def _check(new: NewVideo, date: str) -> None:
    """What can be checked before reading anything. Nothing of what is refused is repeated."""
    if not is_project_id(new.slug):
        raise CommandError(
            INVALID_IDENTIFIER,
            "El nombre corto del vídeo no está en kebab-case.",
            "Usa minúsculas sin acentos, números y guiones sueltos, hasta 64 caracteres.",
        )
    if not is_folder_date(date):
        raise _invalid_value("date", "`--date` no es un día que exista, como AAAAMMDD.")
    if new.title is not None and not is_text(new.title):
        raise _invalid_value("title", "El título está vacío o no es un texto en UTF-8.")
    # A hypothesis is a learning and the only variable that changes: both or neither.
    if new.learning_id is not None or new.variable is not None:
        _check_hypothesis(new.learning_id, new.variable)


def _check_hypothesis(learning_id: str | None, variable: str | None) -> None:
    for field, value in (("learning_id", learning_id), ("variable", variable)):
        if value is None or not is_project_id(value):
            raise _invalid_value(
                field, "`--learning-id` y `--variable` van juntos y en kebab-case."
            )


def _invalid_value(field: str, message: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID, message, "Corrige la orden y repítela.", details={"field": field}
    )


def _fact_entry(fact: Fact, now: datetime) -> Document:
    """The entry of `facts[]`, only if every source has a URL and a date (INV-9)."""
    if not is_text(fact.claim):
        raise _invalid_fact("claim", "El dato está vacío o no es un texto en UTF-8.")
    urls, dates = fact.urls, fact.dates
    if not urls or len(urls) < len(dates) or not all(is_source_url(url) for url in urls):
        raise _invalid_fact(
            "sources.url", "Cada fuente necesita una URL http o https, sin credenciales."
        )
    if len(dates) < len(urls) or not all(is_source_date(date, now) for date in dates):
        raise _invalid_fact(
            "sources.date",
            "Cada fuente necesita una fecha ya pasada con zona, como 2026-12-24T10:00:00+01:00.",
        )
    if fact.checked_by is not None and not is_project_id(fact.checked_by):
        raise _invalid_fact("checked_by", "`--checked-by` no está en kebab-case.")
    sources = [{"url": url, "date": date} for url, date in zip(urls, dates, strict=True)]
    return {"claim": fact.claim, "sources": sources, "checked_by": fact.checked_by}


def _invalid_fact(field: str, message: str) -> CommandError:
    return CommandError(
        INVALID_FACT,
        message,
        "Un dato sin fuente y fecha no se registra: repite la orden con `--url` y `--date`.",
        details={"field": field},
    )
