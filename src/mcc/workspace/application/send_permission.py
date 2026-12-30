"""Gathers what `domain.send_permission` judges. It reads and never writes."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from mcc.shared.api import ACCOUNT_NOT_FOUND, CommandError
from mcc.workspace.application.accounts import (
    is_timezone,
    require_account,
    require_account_identifier,
)
from mcc.workspace.application.approvals import Approvals, format_of
from mcc.workspace.application.projects import Manifests
from mcc.workspace.application.videos import find, require_video_id
from mcc.workspace.domain import approval as approvals
from mcc.workspace.domain import send_permission as rules
from mcc.workspace.domain.project import STORE_FILE, SendBlock, send_block
from mcc.workspace.domain.send_permission import Blocker, History, Impediment, SendPermission
from mcc.workspace.domain.video import VideoStatus

Document = dict[str, Any]
# Whether the render of that video folder is on record as having passed its quality control.
# It belongs to a module above.
RenderControl = Callable[[str, Mapping[str, Any]], bool]
# The history of every machine, given the folder of a project: what cannot be read whole is
# named, never skipped.
HistoryReader = Callable[[str], History]


@dataclass(frozen=True)
class _Reading:
    manifests: Manifests
    project: Document
    history: History
    video: Document | None
    folder: str
    account: Document | None
    failures: tuple[Blocker, ...]
    version: tuple[object, ...]


@dataclass(frozen=True)
class SendPermissions:
    approvals: Approvals
    history: HistoryReader
    now: Callable[[], datetime]

    def ask(
        self,
        project_id: str,
        video_id: str,
        account_id: str,
        control: RenderControl | None,
        attempt_id: str | None = None,
    ) -> SendPermission:
        """Raises for a bad identifier or an unusable store; anything else unclear is an
        impediment. Without `control` nothing proves the quality, so it did not pass.

        `attempt_id` is the one of whoever is sending: its own attempt does not stop it."""
        require_video_id(video_id)
        require_account_identifier(account_id)
        try:
            first = self._read(project_id, video_id, account_id)
        except CommandError as error:
            return SendPermission((Blocker(Impediment.PROJECT_UNREADABLE, error.message),))
        found: list[Blocker] = []
        sha256, path = None, None
        render = None
        if first.video is not None:
            render = approvals.current_final(first.video["renders"])
        if render is not None:
            try:
                hashed = self.approvals.files.digest(first.folder, render["path"])
                sha256, path = hashed.sha256, hashed.path
            except CommandError as error:
                code = _FILE_IMPEDIMENTS.get(error.code, Impediment.RENDER_UNREADABLE)
                found.append(Blocker(code, error.message))
        # What video_approval says, so that this answer is never the more permissive one.
        try:
            # What was published is judged in `_judge`, which may know better (INV-7.7).
            answer = self.approvals.approval(project_id, video_id, published_judged_apart=True)
            if (refusal := answer.reason) is not None:
                detail = f"`video_approval` responde {refusal.value}"
                found.append(Blocker(Impediment(refusal.value), detail))
        except CommandError as error:
            found.append(Blocker(Impediment.VIDEO_UNREADABLE, error.message))
        # Read again: whatever changed while the file was hashed counts.
        try:
            now = self._read(project_id, video_id, account_id)
        except CommandError as error:
            return SendPermission((Blocker(Impediment.PROJECT_UNREADABLE, error.message),))
        if now.version != first.version:
            detail = "algo cambió mientras se comprobaba: repite la orden"
            found.append(Blocker(Impediment.STATE_CHANGED, detail))
        found += now.failures
        found += self._judge(now, project_id, video_id, account_id, attempt_id)

        video = now.video
        verified = None
        if video is not None:
            approval = video["approval"]
            render = approvals.current_final(video["renders"])
            if approval is not None and render is not None and sha256 is not None:
                if sha256 != approval["sha256"] or sha256 != render["sha256"]:
                    detail = f"{render['path']} no tiene la huella aprobada"
                    found.append(Blocker(Impediment.RENDER_CHANGED, detail))
                elif approval["render_id"] == render["render_id"]:
                    verified = render
            if render is None:
                detail = "el vídeo no tiene render final"
                found.append(Blocker(Impediment.RENDER_MISSING, detail))
            elif control is None or not _passed(control, now.folder, render):
                detail = f"no consta el control de calidad de {render['render_id']}"
                found.append(Blocker(Impediment.QUALITY_NOT_PASSED, detail))
        found = list(dict.fromkeys(found))
        approval = None if video is None else video["approval"]
        return SendPermission(
            tuple(found),
            None if approval is None else approval["approved_by"],
            None if verified is None else verified["render_id"],
            None if verified is None else sha256,
            None if found or verified is None else path,
            None if video is None else video["ai_generated"],
            _zone(now.account),
            None if video is None else video["experiment"],
            None if now.account is None else now.account["publishing"]["stale_after_h"],
        )

    def _read(self, project_id: str, video_id: str, account_id: str) -> _Reading:
        projects = self.approvals.videos.projects
        manifests, _ = projects.open_project(project_id, writes=False)
        identified = manifests.root().read(STORE_FILE) is not None
        store = manifests.project(project_id)
        snapshot = projects.snapshot(store, project_id)
        history = self.history(store.path(""))
        failures: list[Blocker] = []
        if not identified:
            detail = f"falta {STORE_FILE} en el almacén"
            failures.append(Blocker(Impediment.STORE_UNIDENTIFIED, detail))
        video, folder, account, seen = None, "", None, None
        try:
            found, loaded = find(manifests, project_id, video_id, snapshot.document["kind"])
            video, folder, seen = loaded.document, found.path(""), loaded.fingerprint
        except CommandError as error:
            failures.append(Blocker(Impediment.VIDEO_UNREADABLE, error.message))
        try:
            account = require_account(manifests, account_id)
        except CommandError as error:
            code = Impediment.ACCOUNT_UNREADABLE
            if error.code == ACCOUNT_NOT_FOUND:
                code = Impediment.ACCOUNT_NOT_FOUND
            failures.append(Blocker(code, error.message))
        version = (snapshot.fingerprint, seen, repr(account), history.version, manifests.paused())
        return _Reading(
            manifests,
            snapshot.document,
            history,
            video,
            folder,
            account,
            tuple(failures),
            version,
        )

    def _judge(
        self,
        reading: _Reading,
        project_id: str,
        video_id: str,
        account_id: str,
        attempt_id: str | None,
    ) -> list[Blocker]:
        project, history, now = reading.project, reading.history, self.now()
        found = []
        if block := send_block(project["status"], reading.manifests.paused()):
            where = "project.yaml"
            if block == SendBlock.STORE_PAUSED:
                where = "el archivo PAUSE del almacén"
            found.append(Blocker(Impediment(block.value), f"{block.value} según {where}"))
        found += rules.history_impediments(history, project_id, now)
        if account_id not in project["accounts"]:
            detail = f"project.yaml no asocia «{account_id}»"
            found.append(Blocker(Impediment.ACCOUNT_NOT_LINKED, detail))
        if (account := reading.account) is not None:
            found += _account_impediments(account, account_id)
        video = reading.video
        if video is None:
            return found
        gone = None
        if video.get("legacy") is not None:
            origin = approvals.legacy_account(project_id)
            try:
                record = _publication(reading, project_id, origin)
                if record is not None:
                    record = approvals.before_attempt(record, attempt_id)
            except (CommandError, ValueError, RecursionError):
                detail = f"publications/{origin}.json no se puede leer"
                found.append(Blocker(Impediment.PUBLICATION_UNREADABLE, detail))
                record = None
            approved = None if video["approval"] is None else video["approval"]["sha256"]
            later = record is not None and rules.rejected_after_note(record, video, history)
            gone = approvals.decided_by_publication(record, account_id, origin, approved, later)
        if approvals.may_be_published(video) if gone is None else gone:
            detail = "`legacy.publication` del vídeo: salió, o pudo salir, antes"
            found.append(Blocker(Impediment.ALREADY_PUBLISHED, detail))
        if video["status"] != VideoStatus.APPROVED:
            detail = f"el vídeo está en {video['status']}"
            found.append(Blocker(Impediment.NOT_APPROVED, detail))
        approval = video["approval"]
        if approval is None:
            detail = "el vídeo no guarda ninguna aprobación"
            return [*found, Blocker(Impediment.APPROVAL_MISSING, detail)]
        by = f"aprobación de {approval['approved_by']} a las {approval['approved_at']}"
        if datetime.fromisoformat(approval["approved_at"]) > now:
            found.append(Blocker(Impediment.NOT_APPROVED, f"{by}, fechada en el futuro"))
        render = approvals.current_final(video["renders"])
        seen = (approval["render_id"], approval["sha256"])
        if (
            render is None
            or seen != (render["render_id"], render["sha256"])
            or not approvals.is_recorded(video)
        ):
            detail = f"la {by} no es la del render final o no consta en `decisions`"
            found.append(Blocker(Impediment.APPROVAL_MISMATCH, detail))
        if not rules.is_owner(approval):
            if approval.get("authorization") is None:
                detail = f"la {by} no dice qué autorización la dio"
                return [*found, Blocker(Impediment.NO_STANDING_AUTHORIZATION, detail)]
            found += rules.standing_impediments(project, history, account_id, format_of(video), now)
        # The target account and, for a standing approval, the one whose grant gave it.
        found += [
            Blocker(Impediment.APPROVAL_REVOKED, f"{rules.described(r)}, contra la {by}")
            for r in rules.approval_revocations(project, history, video_id, approval, [account_id])
        ]
        return found


def _publication(reading: "_Reading", project_id: str, account_id: str) -> Mapping[str, Any] | None:
    """The publication of the video for that account; None if there is none.

    Read strictly: what is there and cannot be understood raises, it is never taken for none.
    """
    name = reading.folder.rstrip("/").rsplit("/", 1)[-1]
    content = reading.manifests.publication(project_id, name, account_id)
    if content is None:
        return None
    found = json.loads(content, object_pairs_hook=_unrepeated)
    if (
        not approvals.is_readable_publication(found)
        or found.get("account_id") != account_id
        or reading.video is None
        or found.get("video_id") != reading.video["id"]
    ):
        raise ValueError("no es la publicación de ese vídeo en esa cuenta")
    document: Document = found
    return document


def _unrepeated(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("clave repetida")
    return dict(pairs)


def _account_impediments(account: Mapping[str, Any], account_id: str) -> list[Blocker]:
    where = f"account.yaml de «{account_id}»"
    checks = (
        (
            not account["publishing"]["enabled"],
            Impediment.ACCOUNT_DISABLED,
            "publishing.enabled",
        ),
        (
            account["credential_status"] == "invalid",
            Impediment.CREDENTIAL_INVALID,
            "credential_status",
        ),
        (not is_timezone(account["timezone"]), Impediment.TIMEZONE_INVALID, "timezone"),
        # YouTube has its own rules, which arrive with story 9.
        (account["platform"] != "instagram", Impediment.PLATFORM_UNSUPPORTED, "platform"),
    )
    return [Blocker(code, f"{field} en {where}") for failed, code, field in checks if failed]


def _zone(account: Mapping[str, Any] | None) -> str | None:
    if account is None or not is_timezone(account["timezone"]):
        return None
    return str(account["timezone"])


def _passed(control: RenderControl, folder: str, render: Mapping[str, Any]) -> bool:
    try:
        return control(folder, render)
    except (CommandError, OSError, ValueError):
        return False


_FILE_IMPEDIMENTS = {
    "PATH_OUTSIDE_PROJECT": Impediment.RENDER_OUTSIDE,
    "RENDER_NOT_FOUND": Impediment.RENDER_MISSING,
    "RENDER_CHANGED": Impediment.RENDER_CHANGED,
}
