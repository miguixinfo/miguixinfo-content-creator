"""Register renders, approve or reject what was seen, and answer whether it still holds.

The fingerprint of an approval is computed here from the file; nobody passes it in. Changes
go through `Videos.change`, so they take the turn of the project and replace only the
manifest that was read.
"""

from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from typing import Any, Protocol

from mcc.shared.api import (
    ALREADY_EXISTS,
    AUTHORIZATION_REQUIRED,
    INVALID_IDENTIFIER,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    PATH_OUTSIDE_PROJECT,
    RENDER_CHANGED,
    RENDER_NOT_FOUND,
    RENDER_SUPERSEDED,
    RENDER_UNREADABLE,
    USAGE_ERROR,
    CommandError,
    CommandResult,
)
from mcc.shared.domain.secrets import looks_secret
from mcc.workspace.application.accounts import is_timezone, require_account
from mcc.workspace.application.permissions import Order
from mcc.workspace.application.projects import Manifests, ManifestStore, Snapshot
from mcc.workspace.application.videos import (
    Change,
    Document,
    Reading,
    Videos,
    find,
    folder_problem,
    load_video,
    require_not_archived,
    require_video_id,
)
from mcc.workspace.domain import approval as rules
from mcc.workspace.domain import permissions
from mcc.workspace.domain.project import STORE_FILE, SendBlock, send_block
from mcc.workspace.domain.send_permission import History, approval_revocations
from mcc.workspace.domain.video import (
    RENDER_REGISTERED,
    STATUS_EVENTS,
    VideoKind,
    VideoStatus,
    allowed_targets,
)

# What a file that cannot be used means for an approval.
_FILE_REFUSALS = {
    PATH_OUTSIDE_PROJECT: rules.ApprovalRefusal.RENDER_OUTSIDE,
    RENDER_NOT_FOUND: rules.ApprovalRefusal.RENDER_MISSING,
    RENDER_UNREADABLE: rules.ApprovalRefusal.RENDER_UNREADABLE,
    RENDER_CHANGED: rules.ApprovalRefusal.RENDER_CHANGED,
}
# The most that is read of `renders/vNNN.json`.
_PROVENANCE_LIMIT = 256 * 1024


@dataclass(frozen=True)
class NewRender:
    """A finished file that is still in the work folder."""

    source: str
    kind: str
    duration_s: float
    # Of the file that was measured: no other one is registered.
    sha256: str
    # The provenance of the version it gets, given its identifier, its number and the file's
    # fingerprint.
    provenance: Callable[[str, int, str], bytes]
    # The final render it is made from: it must still be the current one.
    parent: str | None = None


class RenderFiles(Protocol):
    """The file that a render names, inside `renders/` of its video and behind no link."""

    def fingerprint(self, source: str) -> str:
        """The SHA-256 of a file of the work folder."""
        ...

    def place(self, folder: str, path: str, source: str, sha256: str) -> None:
        """Copies `source` there, in place of what a stopped order may have left."""
        ...

    def write(self, folder: str, path: str, content: bytes) -> None:
        """The whole file or nothing, in place of what a stopped order may have left."""
        ...

    def locate(self, folder: str, path: str) -> str: ...

    def read(self, folder: str, path: str, limit: int) -> bytes | None:
        """A small file of `renders/`; None if it cannot be used. Never writes."""
        ...

    def digest(self, folder: str, path: str) -> rules.HashedRender:
        """Its SHA-256 and path, refused if the file changes meanwhile. Never writes."""
        ...


@dataclass(frozen=True)
class Approvals:
    videos: Videos
    files: RenderFiles
    new_render_id: Callable[[], str]
    # What any machine recorded, given the folder of a project.
    history: Callable[[str], History]

    def register(
        self, order: Order, video_id: str, path: str, kind: str, duration_s: float
    ) -> CommandResult:
        """A version is added and never changed; a final one asks for a new review."""
        relative = rules.render_path(path)
        if relative is None:
            raise CommandError(
                PATH_OUTSIDE_PROJECT,
                "Un render está en la carpeta `renders` de su vídeo.",
                "Indica su ruta como `renders/vNNN.mp4`.",
            )
        if kind not in tuple(rules.RenderKind):
            raise _invalid_value("kind", "Un render es `preview` o `final`.")
        if not isfinite(duration_s) or duration_s < 0:
            raise _invalid_value("duration_s", "La duración es de cero o más segundos.")
        entry: Document = {}

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            sha256 = self.files.digest(reading.folder.path(""), relative).sha256
            values = {"kind": kind, "sha256": sha256, "duration_s": duration_s}
            for known in video["renders"]:
                if rules.render_path(known["path"]) != relative:
                    continue
                if {name: known[name] for name in values} != values:
                    raise CommandError(
                        ALREADY_EXISTS,
                        f"Ya hay un render registrado en «{relative}» y no se puede cambiar.",
                        "Una versión nueva es otro archivo, con otro número.",
                        details={"render_id": known["render_id"]},
                    )
                entry.update(known)
                return None
            status = video["status"]
            if status == VideoStatus.ARCHIVED:
                raise CommandError(
                    INVALID_TRANSITION,
                    "El vídeo está archivado y no admite renders.",
                    "Crea otro vídeo.",
                    details={"from": status, "allowed": []},
                )
            entry.update(
                {
                    "render_id": self.new_render_id(),
                    "version": rules.next_version(video["renders"]),
                    "path": relative,
                    **values,
                }
            )
            return _added(video, entry)

        data, warnings, _ = self.videos.change(order, video_id, decide)
        data["render"] = entry
        text = "Render registrado." if data["changed"] else "No se ha escrito nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def store(
        self, order: Order, video_id: str, new: NewRender, statuses: tuple[str, ...]
    ) -> CommandResult:
        """The file as the next version of the video, only while it is in one of `statuses`.

        The number is taken and the file copied within the turn of the project, so it is the
        one that is registered. A file under that number that no manifest names was left by a
        stopped order and is replaced; a registered one is never touched (E04-REQ-10.4).
        """
        entry: Document = {}

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            require_not_archived(order.project_id, reading.project)
            status = video["status"]
            if status not in statuses:
                raise CommandError(
                    INVALID_TRANSITION,
                    f"El vídeo ha pasado a {status} y ya no admite este render.",
                    "Repite la orden si sigue haciendo falta.",
                    details={"from": status, "allowed": []},
                )
            if new.parent is not None:
                require_current_final(video, new.parent)
            version = rules.next_version(video["renders"])
            path = f"{rules.RENDERS}/v{version:03d}.mp4"
            record = f"{rules.RENDERS}/v{version:03d}.json"
            if any(rules.render_path(r["path"]) in (path, record) for r in video["renders"]):
                raise CommandError(
                    ALREADY_EXISTS,
                    f"Ya hay un render registrado en «{path}» y no se puede cambiar.",
                    "Revisa los renders del vídeo con `mcc video show`.",
                )
            folder = reading.folder.path("")
            sha256 = self.files.fingerprint(new.source)
            if sha256 != new.sha256:
                raise CommandError(
                    RENDER_CHANGED,
                    "El archivo renderizado ya no es el que se midió: no se registra.",
                    "Repite la orden.",
                )
            self.files.place(folder, path, new.source, sha256)
            render_id = self.new_render_id()
            self.files.write(folder, record, new.provenance(render_id, version, sha256))
            entry.update(
                {
                    "render_id": render_id,
                    "version": version,
                    "path": path,
                    "kind": new.kind,
                    "sha256": sha256,
                    "duration_s": new.duration_s,
                }
            )
            return _added(video, entry)

        data, warnings, _ = self.videos.change(order, video_id, decide)
        data["render"] = entry
        return CommandResult(data=data, text="Render registrado.", warnings=warnings)

    def approve(
        self,
        order: Order,
        video_id: str,
        render_id: str,
        approver: rules.Approver,
        source: str | None,
    ) -> CommandResult:
        """E02-REQ-05.6 to 05.8, INV-6.2 and 6.3."""
        require_render_id(render_id)
        if approver == rules.Approver.OWNER and (source is None or not permissions.is_text(source)):
            raise _usage("Una aprobación de Miguel necesita `--source`.")
        if approver == rules.Approver.STANDING and source is not None:
            raise _usage("Con `standing` el origen es el de la autorización: quita `--source`.")
        approval: Document = {}

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            # Before anything else, so that an archived project answers the same to all.
            require_not_archived(order.project_id, reading.project)
            # A revocation voids an approval, and only Miguel can give it again as is.
            if not (approver == rules.Approver.OWNER and self._voided(order, reading)):
                _require_review(video, VideoStatus.APPROVED)
            render = require_current_final(video, render_id)
            sha256 = self.files.digest(reading.folder.path(""), render["path"]).sha256
            if sha256 != render["sha256"]:
                raise CommandError(
                    RENDER_CHANGED,
                    "El archivo del render no es el que se registró: no se aprueba.",
                    "Registra el archivo como una versión nueva y revísala.",
                    details={"render_id": render_id},
                )
            # Asked after hashing, so that what changed meanwhile counts.
            granted, grant = source, None
            if approver == rules.Approver.STANDING:
                block = send_block(reading.project["status"], reading.manifests.paused())
                grant, granted = _standing(reading.manifests, reading.project, video, block)
            at = self.videos.now()
            approval.update(
                {
                    "render_id": render_id,
                    "sha256": sha256,
                    "approved_by": approver.value,
                    "approved_at": at,
                    "source": granted,
                }
            )
            if grant is not None:
                approval["authorization"] = grant
            entry = rules.decision(
                "approved",
                at,
                order.actor.value,
                render_id,
                sha256,
                approved_by=approver.value,
                source=granted,
                authorization=grant,
            )
            status = VideoStatus.APPROVED
            document = video | {
                "status": status.value,
                "approval": approval,
                "decisions": [*video.get("decisions", []), entry],
            }
            event = STATUS_EVENTS[status]
            return Change(document, event, video["status"], status, granted, at=at)

        data, warnings, before = self.videos.change(order, video_id, decide)
        if order.dry_run:
            data["plan"] = {
                "from": before,
                "to": VideoStatus.APPROVED.value,
                "render_id": render_id,
                "sha256": approval["sha256"],
            }
        text = "Vídeo aprobado." if data["changed"] else "No se ha escrito nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def _voided(self, order: Order, reading: Reading) -> bool:
        video, project = reading.video, reading.project
        if video["status"] != VideoStatus.APPROVED:
            return False
        history = self.history(reading.manifests.project(order.project_id).path(""))
        return bool(
            approval_revocations(
                project, history, video["id"], video["approval"], project["accounts"]
            )
        )

    def reject(self, order: Order, video_id: str, reason: str) -> CommandResult:
        """E02-REQ-06.3."""
        if not permissions.is_text(reason):
            raise _usage("Rechazar un vídeo necesita un motivo en `--reason`.")
        if looks_secret(reason):
            # It would stay in the manifest and in the history (INV-2): it is not repeated.
            raise CommandError(
                USAGE_ERROR,
                "El motivo parece llevar una credencial: no se guarda.",
                "Escríbelo sin claves ni contraseñas.",
            )

        def decide(reading: Reading) -> Change | None:
            video = reading.video
            require_not_archived(order.project_id, reading.project)
            _require_review(video, VideoStatus.REJECTED)
            render = rules.current_final(video["renders"])
            entry = rules.decision(
                "rejected",
                self.videos.now(),
                order.actor.value,
                None if render is None else render["render_id"],
                None if render is None else render["sha256"],
                reason=reason,
            )
            status = VideoStatus.REJECTED
            document = video | {
                "status": status.value,
                "approval": None,
                "decisions": [*rules.with_earlier_approval(video), entry],
            }
            return Change(document, STATUS_EVENTS[status], video["status"], status, reason=reason)

        data, warnings, before = self.videos.change(order, video_id, decide)
        if order.dry_run:
            data["plan"] = {"from": before, "to": VideoStatus.REJECTED.value}
        text = "Vídeo rechazado." if data["changed"] else "No se ha escrito nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def approval(
        self, project_id: str, video_id: str, *, published_judged_apart: bool = False
    ) -> rules.VideoApproval:
        """Whether what is approved is still what is there (AD-9).

        The manifests are read again after hashing, which takes a while: whatever changed
        meanwhile refuses. A manifest that cannot be read or is not valid raises; anything
        else that does not match answers no.

        `published_judged_apart` leaves out only what the old system published, for a caller
        that judges it itself (INV-7.7): every other check still runs.
        """
        require_video_id(video_id)
        seen = self._seen_now(project_id, video_id)
        if refusal := _refusal(seen, published_judged_apart):
            return rules.VideoApproval(refusal)
        video = seen.video.document
        approval, render = video["approval"], rules.current_final(video["renders"])
        assert render is not None  # `_refusal` found it
        try:
            hashed = self.files.digest(seen.folder.path(""), render["path"])
        except CommandError as error:
            return rules.VideoApproval(_FILE_REFUSALS[error.code])
        if hashed.sha256 != approval["sha256"]:
            return rules.VideoApproval(rules.ApprovalRefusal.RENDER_CHANGED)
        now = self._seen_now(project_id, video_id)
        if refusal := _refusal(now, published_judged_apart):
            return rules.VideoApproval(refusal)
        if now.version() != seen.version():
            return rules.VideoApproval(rules.ApprovalRefusal.STATE_CHANGED)
        return rules.VideoApproval(None, render["render_id"], hashed.sha256, hashed.path)

    def _seen_now(self, project_id: str, video_id: str) -> "_Seen":
        manifests, project = self._project(project_id)
        kind = project.document["kind"]
        folder, video = find(manifests, project_id, video_id, kind)
        return _Seen(manifests, project, folder, video, manifests.paused())

    def render_file(self, project_id: str, video_id: str, render_id: str) -> rules.HashedRender:
        """The file of a registered render of that video, hashed now. It says nothing of
        whether it is approved. Never writes."""
        require_video_id(video_id)
        manifests, project = self._project(project_id)
        folder, video = find(manifests, project_id, video_id, project.document["kind"])
        for render in video.document["renders"]:
            if render["render_id"] == render_id:
                return self.files.digest(folder.path(""), render["path"])
        raise CommandError(
            RENDER_NOT_FOUND,
            "El vídeo no tiene ese render.",
            "Consulta sus renders con `mcc video show`.",
        )

    def resolve(self, project_id: str, render_id: str) -> CommandResult:
        """The file of a render of this project (INV-13)."""
        if not rules.is_render_id(render_id):
            raise CommandError(
                INVALID_IDENTIFIER,
                "El identificador del render no es válido.",
                "Usa un `render_id` de `mcc video show`: `rnd_` y 26 caracteres.",
            )
        manifests, snapshot_of_project = self._project(project_id)
        project = snapshot_of_project.document
        found = []
        for name in manifests.video_folders(project_id):
            folder, snapshot = load_video(manifests, project_id, name, project["kind"])
            video = snapshot.document
            found += [(folder, video, r) for r in video["renders"] if r["render_id"] == render_id]
        if len(found) > 1:
            raise folder_problem(found[1][0], "renders", "hay otro render con el mismo `render_id`")
        if not found:
            raise CommandError(
                RENDER_NOT_FOUND,
                f"El proyecto «{project_id}» no tiene el render «{render_id}».",
                "Comprueba el identificador y el proyecto.",
                details={"project_id": project_id, "render_id": render_id},
            )
        folder, video, render = found[0]
        path = self.files.locate(folder.path(""), render["path"])
        facts = self._facts(folder.path(""), render["path"], render_id)
        data = {
            "render_id": render_id,
            "video_id": video["id"],
            "kind": render["kind"],
            "version": render["version"],
            "sha256": render["sha256"],
            "path": path,
            "created_at": facts.created_at,
            "frame_rate": facts.frame_rate,
            "parent_render_id": facts.parent_render_id,
        }
        return CommandResult(data=data, text=data["path"])

    def _facts(self, folder: str, path: str, render_id: str) -> rules.RenderFacts:
        """What its provenance says; an imported render has none."""
        record = rules.provenance_path(path)
        content = None if record is None else self.files.read(folder, record, _PROVENANCE_LIMIT)
        return rules.RenderFacts() if content is None else rules.render_facts(content, render_id)

    def _project(self, project_id: str) -> tuple[Manifests, Snapshot]:
        projects = self.videos.projects
        manifests, _ = projects.open_project(project_id, writes=False)
        manifests.root().read(STORE_FILE)
        return manifests, projects.snapshot(manifests.project(project_id), project_id)


def _added(video: Document, entry: Document) -> Change:
    """The video with one more render; a final one asks for a new review."""
    status: str = video["status"]
    document = video | {"renders": [*video["renders"], entry]}
    event_type, after = RENDER_REGISTERED, status
    if entry["kind"] == rules.RenderKind.FINAL:
        if status == VideoStatus.APPROVED:
            after = VideoStatus.REVIEW
            event_type = STATUS_EVENTS[after]
        if video["approval"] is not None:
            document |= {"decisions": rules.with_earlier_approval(video), "approval": None}
        document["status"] = str(after)
    return Change(document, event_type, status, after)


@dataclass(frozen=True)
class _Seen:
    """What an answer about an approval is read from, at one moment."""

    manifests: Manifests
    project: Snapshot
    folder: ManifestStore
    video: Snapshot
    paused: bool

    def version(self) -> tuple[object, ...]:
        return (self.project.fingerprint, self.folder.path(""), self.video.fingerprint, self.paused)


def _refusal(seen: _Seen, published_judged_apart: bool) -> rules.ApprovalRefusal | None:
    """Why the manifests alone say no; the file is checked apart."""
    refusal = rules.ApprovalRefusal
    project, video = seen.project.document, seen.video.document
    if block := send_block(project["status"], seen.paused):
        return refusal(block.value)
    if not published_judged_apart and rules.may_be_published(video):
        return refusal.ALREADY_PUBLISHED
    if video["status"] != VideoStatus.APPROVED:
        return refusal.NOT_APPROVED
    approval, render = video["approval"], rules.current_final(video["renders"])
    if render is None or (approval["render_id"], approval["sha256"]) != (
        render["render_id"],
        render["sha256"],
    ):
        return refusal.APPROVAL_MISMATCH
    if not rules.is_recorded(video):
        return refusal.APPROVAL_MISMATCH
    if approval["approved_by"] == rules.Approver.STANDING and not _still_standing(seen):
        return refusal.NO_STANDING_AUTHORIZATION
    return None


def _still_standing(seen: _Seen) -> bool:
    """Whether the authorization that approved it, and no other, is still in force."""
    project, video = seen.project.document, seen.video.document
    approval = video["approval"]
    reference = approval.get("authorization")
    if reference is None or reference["account_id"] not in project["accounts"]:
        return False
    video_format = format_of(video)
    return _covers(
        seen.manifests, project, reference["account_id"], video_format, None
    ) and permissions.is_grant_in_force(project, reference, approval["source"], video_format)


def _require_review(video: Document, target: VideoStatus) -> None:
    """E02-REQ-05.6: only what is in review is decided, and a refusal says where it may go."""
    current = VideoStatus(video["status"])
    if current == VideoStatus.REVIEW:
        return
    allowed = allowed_targets(current, VideoKind(video["kind"]))
    options = ", ".join(allowed) or "ninguno"
    raise CommandError(
        INVALID_TRANSITION,
        f"El vídeo está en {current} y solo se decide sobre uno en review. "
        f"Destinos posibles: {options}.",
        "Llévalo antes a revisión.",
        details={"from": current.value, "to": target.value, "allowed": [s.value for s in allowed]},
    )


def require_render_id(render_id: str) -> None:
    if not rules.is_render_id(render_id):
        # The value is not repeated: it could be a secret typed in the wrong place.
        raise CommandError(
            INVALID_IDENTIFIER,
            "El identificador del render no es válido.",
            "Usa el `render_id` del render que se ha visto: `rnd_` y 26 caracteres.",
        )


def require_current_final(video: Document, render_id: str) -> Document:
    """That render of the video, only if it is still the current final one."""
    require_render_id(render_id)
    named = [r for r in video["renders"] if r["render_id"] == render_id]
    if not named:
        raise CommandError(
            RENDER_NOT_FOUND,
            "El vídeo no tiene ese render.",
            "Consulta sus renders con `mcc video show`.",
            details={"render_id": render_id},
        )
    current = rules.current_final(video["renders"])
    if current is None or current["render_id"] != render_id:
        raise CommandError(
            RENDER_SUPERSEDED,
            "Ese no es el render final vigente.",
            "Mira el último render final y repite la orden con ese.",
            details={"render_id": render_id},
        )
    document: Document = named[0]
    return document


def format_of(video: Document) -> str | None:
    experiment = video["experiment"]
    return None if experiment is None else experiment["format"]


def _covers(
    manifests: Manifests,
    project: Document,
    account_id: str,
    video_format: str | None,
    block: SendBlock | None,
) -> bool:
    account = require_account(manifests, account_id)
    known = is_timezone(account["timezone"])
    return permissions.publishing_approval(project, account, video_format, block, known).allowed


def _standing(
    manifests: Manifests, project: Document, video: Document, block: SendBlock | None
) -> tuple[dict[str, Any], str]:
    """The authorization, with its source, that covers some account of the project.

    Whether it covers the account published to is checked when publishing (E05).
    """
    video_format = format_of(video)
    for account_id in project["accounts"]:
        if _covers(manifests, project, account_id, video_format, block):
            return permissions.standing_grant(project, account_id, video_format)
    raise CommandError(
        AUTHORIZATION_REQUIRED,
        "Ninguna autorización permanente vigente cubre este vídeo.",
        "Pide a Miguel que lo apruebe y usa `--by owner --source`.",
    )


def _usage(reason: str) -> CommandError:
    return CommandError(
        USAGE_ERROR,
        "Uso incorrecto de la orden.",
        "Consulta las órdenes y opciones con `mcc --help`.",
        details={"reason": reason},
    )


def _invalid_value(field: str, message: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID, message, "Corrige la orden y repítela.", details={"field": field}
    )
