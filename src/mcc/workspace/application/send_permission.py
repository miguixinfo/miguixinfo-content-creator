"""Gathers what `domain.send_permission` judges. It reads and never writes."""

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
from mcc.workspace.domain.project import STORE_FILE, send_block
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
        self, project_id: str, video_id: str, account_id: str, control: RenderControl | None
    ) -> SendPermission:
        """Raises for a bad identifier or an unusable store; anything else unclear is an
        impediment. Without `control` nothing proves the quality, so it did not pass."""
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
                found.append(
                    Blocker(_FILE_IMPEDIMENTS.get(error.code, Impediment.RENDER_UNREADABLE))
                )
        # What video_approval says, so that this answer is never the more permissive one.
        try:
            refusal = self.approvals.approval(project_id, video_id).reason
            if refusal is not None:
                found.append(Blocker(Impediment(refusal.value)))
        except CommandError as error:
            found.append(Blocker(Impediment.VIDEO_UNREADABLE, error.message))
        # Read again: whatever changed while the file was hashed counts.
        try:
            now = self._read(project_id, video_id, account_id)
        except CommandError as error:
            return SendPermission((Blocker(Impediment.PROJECT_UNREADABLE, error.message),))
        if now.version != first.version:
            found.append(Blocker(Impediment.STATE_CHANGED))
        found += now.failures
        found += self._judge(now, project_id, account_id)

        video = now.video
        verified = None
        if video is not None:
            approval = video["approval"]
            render = approvals.current_final(video["renders"])
            if approval is not None and render is not None and sha256 is not None:
                if sha256 != approval["sha256"] or sha256 != render["sha256"]:
                    found.append(Blocker(Impediment.RENDER_CHANGED))
                elif approval["render_id"] == render["render_id"]:
                    verified = render
            if render is None:
                found.append(Blocker(Impediment.RENDER_MISSING))
            elif control is None or not _passed(control, now.folder, render):
                found.append(Blocker(Impediment.QUALITY_NOT_PASSED))
        found = list(dict.fromkeys(found))
        approval = None if video is None else video["approval"]
        return SendPermission(
            tuple(found),
            None if approval is None else approval["approved_by"],
            None if verified is None else verified["render_id"],
            None if verified is None else sha256,
            None if found or verified is None else path,
            None if video is None else video["ai_generated"],
        )

    def _read(self, project_id: str, video_id: str, account_id: str) -> _Reading:
        projects = self.approvals.videos.projects
        manifests, _ = projects.open_project(project_id, writes=False)
        manifests.root().read(STORE_FILE)
        store = manifests.project(project_id)
        snapshot = projects.snapshot(store, project_id)
        history = self.history(store.path(""))
        failures: list[Blocker] = []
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

    def _judge(self, reading: _Reading, project_id: str, account_id: str) -> list[Blocker]:
        project, history = reading.project, reading.history
        found = []
        if block := send_block(project["status"], reading.manifests.paused()):
            found.append(Blocker(Impediment(block.value)))
        found += rules.history_impediments(history, project_id, self.now())
        linked = account_id in project["accounts"]
        if not linked:
            found.append(Blocker(Impediment.ACCOUNT_NOT_LINKED))
        if (account := reading.account) is not None:
            if not account["publishing"]["enabled"]:
                found.append(Blocker(Impediment.ACCOUNT_DISABLED))
            if account["credential_status"] == "invalid":
                found.append(Blocker(Impediment.CREDENTIAL_INVALID))
            if not is_timezone(account["timezone"]):
                found.append(Blocker(Impediment.TIMEZONE_INVALID))
            # YouTube has its own rules, which arrive with story 9.
            if account["platform"] != "instagram":
                found.append(Blocker(Impediment.PLATFORM_UNSUPPORTED))
        video = reading.video
        if video is None:
            return found
        if approvals.may_be_published(video):
            found.append(Blocker(Impediment.ALREADY_PUBLISHED))
        if video["status"] != VideoStatus.APPROVED:
            found.append(Blocker(Impediment.NOT_APPROVED))
        approval = video["approval"]
        if approval is None:
            return [*found, Blocker(Impediment.APPROVAL_MISSING)]
        render = approvals.current_final(video["renders"])
        seen = (approval["render_id"], approval["sha256"])
        if (
            render is None
            or seen != (render["render_id"], render["sha256"])
            or not approvals.is_recorded(video)
        ):
            found.append(Blocker(Impediment.APPROVAL_MISMATCH))
        # The account whose word approved it: the target for Miguel's, else the grant's.
        giver = account_id
        if not rules.is_owner(approval):
            reference = approval.get("authorization")
            if reference is None:
                return [*found, Blocker(Impediment.NO_STANDING_AUTHORIZATION)]
            giver = reference["account_id"]
            found += rules.standing_impediments(project, history, account_id, format_of(video))
        if rules.is_voided(rules.revocations(project, history, giver), approval["approved_at"]):
            found.append(Blocker(Impediment.APPROVAL_REVOKED))
        return found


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
