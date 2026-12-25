"""May this video go out through this account? (INV-6, INV-8, story 5.3).

Every impediment is collected, never only the first, and any doubt is one. The history of the
project is read with the manifests because a simultaneous write from two machines can lose a
revocation or a pause. Entries are ordered by their instant only, never by file or line; at
equal instants the entry that denies wins.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from mcc.workspace.domain import permissions
from mcc.workspace.domain.approval import Approver
from mcc.workspace.domain.video import CLOCK_SKEW


class Impediment(StrEnum):
    STORE_PAUSED = "store_paused"
    PROJECT_PAUSED = "project_paused"
    PROJECT_ARCHIVED = "project_archived"
    PROJECT_UNREADABLE = "project_unreadable"
    HISTORY_UNREADABLE = "history_unreadable"
    HISTORY_FROM_THE_FUTURE = "history_from_the_future"
    ACCOUNT_NOT_LINKED = "account_not_linked"
    ACCOUNT_NOT_FOUND = "account_not_found"
    ACCOUNT_UNREADABLE = "account_unreadable"
    ACCOUNT_DISABLED = "account_disabled"
    CREDENTIAL_INVALID = "credential_invalid"
    TIMEZONE_INVALID = "timezone_invalid"
    PLATFORM_UNSUPPORTED = "platform_unsupported"
    VIDEO_UNREADABLE = "video_unreadable"
    NOT_APPROVED = "not_approved"
    APPROVAL_MISSING = "approval_missing"
    APPROVAL_MISMATCH = "approval_mismatch"
    # A revocation that is as recent as the approval of the video, or more.
    APPROVAL_REVOKED = "approval_revoked"
    ALREADY_PUBLISHED = "already_published"
    RENDER_MISSING = "render_missing"
    RENDER_OUTSIDE = "render_outside"
    RENDER_UNREADABLE = "render_unreadable"
    RENDER_CHANGED = "render_changed"
    QUALITY_NOT_PASSED = "quality_not_passed"
    NO_STANDING_AUTHORIZATION = "no_standing_authorization"
    AUTHORIZATION_REVOKED = "authorization_revoked"
    # The history records a later, different grant than the one the manifest holds.
    AUTHORIZATION_SUPERSEDED = "authorization_superseded"
    STATE_CHANGED = "state_changed"


@dataclass(frozen=True)
class Blocker:
    code: Impediment
    # What to look at, such as the file of the history that cannot be read.
    detail: str | None = None


@dataclass(frozen=True)
class HistoryEvent:
    at: datetime
    type: str
    subject_id: str
    to_state: str


@dataclass(frozen=True)
class History:
    events: tuple[HistoryEvent, ...] = ()
    # Names of what could not be read whole.
    unreadable: tuple[str, ...] = ()
    # Of every file as read, to tell whether something changed meanwhile.
    version: str = ""


@dataclass(frozen=True)
class SendPermission:
    """Allowed only without impediments, and only then is there a `path` to use.

    `render_id` and `sha256` are given whenever the file is the approved one, also while
    something else stands in the way. Whoever publishes uploads the verified bytes: see
    `mcc.workspace.api`.
    """

    impediments: tuple[Blocker, ...]
    approved_by: str | None = None
    render_id: str | None = None
    sha256: str | None = None
    path: str | None = None
    ai_generated: bool | None = None

    @property
    def allowed(self) -> bool:
        return not self.impediments

    @property
    def codes(self) -> frozenset[Impediment]:
        return frozenset(blocker.code for blocker in self.impediments)


def history_impediments(history: History, project_id: str, now: datetime) -> list[Blocker]:
    """INV-6.6 and the state of the project as any machine recorded it."""
    found = [Blocker(Impediment.HISTORY_UNREADABLE, name) for name in history.unreadable]
    if any(event.at > now + CLOCK_SKEW for event in history.events):
        found.append(Blocker(Impediment.HISTORY_FROM_THE_FUTURE))
    own = [e for e in history.events if e.subject_id == project_id]
    # Archiving has no way back. A pause stands unless a later entry resumes.
    if any(e.type == "project.archived" for e in own):
        found.append(Blocker(Impediment.PROJECT_ARCHIVED))
    paused = [e.at for e in own if e.type == "project.paused"]
    resumed = [e.at for e in own if e.type == "project.resumed"]
    if paused and (not resumed or max(paused) >= max(resumed)):
        found.append(Blocker(Impediment.PROJECT_PAUSED))
    return found


def revocations(project: Mapping[str, Any], history: History, account_id: str) -> list[datetime]:
    """When a permission of the account was taken back, by the manifest or by any machine.

    An entry that a new grant replaced is not a revocation: both carry the same instant.
    """
    found = [
        e.at
        for e in history.events
        if e.type == "authorization.revoked" and e.subject_id == account_id
    ]
    own = [e for e in project["authorizations"] if e["account_id"] == account_id]
    for number, entry in enumerate(own):
        revoked, after = entry["revoked_at"], own[number + 1 : number + 2]
        if revoked is not None and not (after and after[0]["granted_at"] == revoked):
            found.append(datetime.fromisoformat(revoked))
    return found


def is_voided(revoked: Sequence[datetime], approved_at: str) -> bool:
    return any(at >= datetime.fromisoformat(approved_at) for at in revoked)


def standing_impediments(
    project: Mapping[str, Any],
    history: History,
    account_id: str,
    video_format: str | None,
) -> list[Blocker]:
    """INV-6.4 and 6.5 for an approval that rests on a standing authorization."""
    covering = permissions.covering(project, account_id, video_format)
    if not covering or any(e["mode"] != permissions.Mode.STANDING for e in covering):
        return [Blocker(Impediment.NO_STANDING_AUTHORIZATION)]
    found = []
    revoked = revocations(project, history, account_id)
    for entry in covering:
        if is_voided(revoked, entry["granted_at"]):
            found.append(Blocker(Impediment.AUTHORIZATION_REVOKED))
        granted = datetime.fromisoformat(entry["granted_at"])
        if any(
            e.type == "authorization.granted"
            and e.subject_id == account_id
            and e.at >= granted
            and e.to_state != permissions.described([entry])
            for e in history.events
        ):
            found.append(Blocker(Impediment.AUTHORIZATION_SUPERSEDED))
    return found


def is_owner(approval: Mapping[str, Any]) -> bool:
    return bool(approval["approved_by"] == Approver.OWNER)
