"""May this video go out through this account? (INV-6, INV-8, story 5.3).

Every impediment is collected, never only the first, and any doubt is one. The history of the
project is read with the manifests because a simultaneous write from two machines can lose a
revocation or a pause.

Deny wins. What enables (a grant, a resume, an approval) overrides what denies (a revocation,
a pause) only if it is later: within one machine by its exact instant, and between machines, or
when the machine of either is unknown, by more than `CLOCK_SKEW`. A permission dated in the
future counts for nothing yet; a denial dated in the future counts already.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from mcc.shared.domain.secrets import looks_secret
from mcc.workspace.domain import permissions
from mcc.workspace.domain.adoption import PUBLICATION_RECORDED
from mcc.workspace.domain.approval import Approver
from mcc.workspace.domain.video import CLOCK_SKEW, STATUS_EVENTS, VideoStatus


class Impediment(StrEnum):
    STORE_PAUSED = "store_paused"
    PROJECT_PAUSED = "project_paused"
    PROJECT_ARCHIVED = "project_archived"
    PROJECT_UNREADABLE = "project_unreadable"
    STORE_UNIDENTIFIED = "store_unidentified"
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
    # The publication that says whether an imported video went out cannot be read.
    PUBLICATION_UNREADABLE = "publication_unreadable"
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
    # Who, what and when, or the file to look at. Never a value written in a manifest.
    detail: str


@dataclass(frozen=True)
class HistoryEvent:
    at: datetime
    type: str
    subject_id: str
    to_state: str
    # None when it is not known, as for what only a manifest says.
    host_id: str | None = None
    actor: str | None = None
    file: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class Moment:
    at: datetime
    host_id: str | None


def shown_name(name: str) -> str:
    """A file name is free text: one that looks like a secret is not repeated."""
    return "(un archivo cuyo nombre no se repite)" if looks_secret(name) else name


def described(event: HistoryEvent) -> str:
    """Who, what and when."""
    parts = [
        event.type,
        f"de {event.actor}" if event.actor else "sin autor conocido",
        f"en {event.host_id}" if event.host_id else "en una máquina desconocida",
        f"a las {event.at.isoformat()}",
    ]
    text = " ".join(parts)
    if looks_secret(text):
        text = f"{event.type} a las {event.at.isoformat()}"
    return f"{text} ({shown_name(event.file)})" if event.file else text


def overrides(enabling: Moment, denying: datetime, denying_host: str | None) -> bool:
    """Whether what enables is surely later than what denies."""
    same = enabling.host_id is not None and enabling.host_id == denying_host
    return enabling.at - denying > (timedelta() if same else CLOCK_SKEW)


def recorded_moment(
    history: "History", type_: str, subject_id: str, at: str, to_state: str
) -> Moment:
    """The instant a manifest holds, with the machine that recorded that very change."""
    instant = datetime.fromisoformat(at)
    hosts = {
        e.host_id
        for e in history.events
        if (e.type, e.subject_id, e.to_state, e.at) == (type_, subject_id, to_state, instant)
    }
    return Moment(instant, hosts.pop() if len(hosts) == 1 else None)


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
    # The zone of the account, only if it exists, and `experiment` of the video, as read.
    timezone: str | None = None
    experiment: Mapping[str, Any] | None = None
    # `publishing.stale_after_h` of the account; None if it says nothing.
    stale_after_h: int | None = None

    @property
    def allowed(self) -> bool:
        return not self.impediments

    @property
    def codes(self) -> frozenset[Impediment]:
        return frozenset(blocker.code for blocker in self.impediments)


def history_impediments(history: History, project_id: str, now: datetime) -> list[Blocker]:
    """INV-6.6 and the state of the project as any machine recorded it."""
    found = [
        Blocker(Impediment.HISTORY_UNREADABLE, shown_name(name)) for name in history.unreadable
    ]
    found += [
        Blocker(Impediment.HISTORY_FROM_THE_FUTURE, described(event))
        for event in history.events
        if event.at > now + CLOCK_SKEW
    ]
    own = [e for e in history.events if e.subject_id == project_id]
    # Archiving has no way back. A pause stands unless a later entry resumes.
    found += [
        Blocker(Impediment.PROJECT_ARCHIVED, described(e))
        for e in own
        if e.type == "project.archived"
    ]
    resumed = [Moment(e.at, e.host_id) for e in own if e.type == "project.resumed" and e.at <= now]
    found += [
        Blocker(Impediment.PROJECT_PAUSED, described(pause))
        for pause in own
        if pause.type == "project.paused"
        and not any(overrides(resume, pause.at, pause.host_id) for resume in resumed)
    ]
    return found


def revocations(
    project: Mapping[str, Any], history: History, account_id: str
) -> list[HistoryEvent]:
    """When a permission of the account was taken back, by the manifest or by any machine.

    An entry that a new grant replaced is not a revocation: both carry the same instant.
    """
    found = [
        e
        for e in history.events
        if e.type == "authorization.revoked" and e.subject_id == account_id
    ]
    # The history says which machine did it: the manifest adds only what it lacks.
    recorded = {e.at for e in found}
    own = [e for e in project["authorizations"] if e["account_id"] == account_id]
    for number, entry in enumerate(own):
        revoked, after = entry["revoked_at"], own[number + 1 : number + 2]
        if revoked is None or (after and after[0]["granted_at"] == revoked):
            continue
        at = datetime.fromisoformat(revoked)
        if at not in recorded:
            found.append(
                HistoryEvent(at, "authorization.revoked", account_id, "none", file="project.yaml")
            )
    return found


def _voiding(moment: Moment, revoked: Sequence[HistoryEvent]) -> list[HistoryEvent]:
    return [r for r in revoked if not overrides(moment, r.at, r.host_id)]


def approval_revocations(
    project: Mapping[str, Any],
    history: History,
    video_id: str,
    approval: Mapping[str, Any],
    accounts: Sequence[str],
) -> list[HistoryEvent]:
    """The revocations that void the approval: those of the accounts given, and those of the
    account whose grant gave it, which also void it when that grant predates them."""
    approved = recorded_moment(
        history,
        STATUS_EVENTS[VideoStatus.APPROVED],
        video_id,
        approval["approved_at"],
        VideoStatus.APPROVED,
    )
    reference = approval.get("authorization")
    found: list[HistoryEvent] = []
    if reference is not None:
        giver = reference["account_id"]
        accounts = [*accounts, giver]
        own = [e for e in project["authorizations"] if e["account_id"] == giver]
        for entry in own[reference["number"] - 1 : reference["number"]]:
            granted = _granted_moment(history, entry)
            found += _voiding(granted, revocations(project, history, giver))
    for account_id in dict.fromkeys(accounts):
        found += _voiding(approved, revocations(project, history, account_id))
    return list(dict.fromkeys(found))


def _granted_moment(history: History, entry: Mapping[str, Any]) -> Moment:
    return recorded_moment(
        history,
        "authorization.granted",
        entry["account_id"],
        entry["granted_at"],
        permissions.described([entry]),
    )


def standing_impediments(
    project: Mapping[str, Any],
    history: History,
    account_id: str,
    video_format: str | None,
    now: datetime,
) -> list[Blocker]:
    """INV-6.4 and 6.5 for an approval that rests on a standing authorization."""
    covering = permissions.covering(project, account_id, video_format)
    if not covering or any(e["mode"] != permissions.Mode.STANDING for e in covering):
        detail = f"project.yaml no tiene una autorización permanente de «{account_id}» vigente"
        return [Blocker(Impediment.NO_STANDING_AUTHORIZATION, detail)]
    found = []
    revoked = revocations(project, history, account_id)
    for entry in covering:
        granted = _granted_moment(history, entry)
        if granted.at > now:
            detail = f"la autorización está fechada en el futuro: {entry['granted_at']}"
            found.append(Blocker(Impediment.NO_STANDING_AUTHORIZATION, detail))
        found += [
            Blocker(Impediment.AUTHORIZATION_REVOKED, described(r))
            for r in _voiding(granted, revoked)
        ]
        found += [
            Blocker(Impediment.AUTHORIZATION_SUPERSEDED, described(e))
            for e in history.events
            if e.type == "authorization.granted"
            and e.subject_id == account_id
            and e.to_state != permissions.described([entry])
            and not overrides(granted, e.at, e.host_id)
        ]
    return found


def is_owner(approval: Mapping[str, Any]) -> bool:
    return bool(approval["approved_by"] == Approver.OWNER)


def rejected_after_note(
    publication: Mapping[str, Any], video: Mapping[str, Any], history: History
) -> bool:
    """Whether the last refusal of the network is surely later than the old note of the video:
    a later day than the one it was published, and after every time the note was written."""
    refused = [
        (datetime.fromisoformat(a["commit_started_at"] or a["started_at"]), a["host_id"])
        for a in publication["attempts"]
        if a["outcome"] == "rejected"
    ]
    if not refused:
        return False
    at, host_id = max(refused, key=lambda item: item[0])
    day = video["legacy"].get("published_on")
    if day is not None and at.date().isoformat() <= str(day):
        return False
    return all(
        overrides(Moment(at, host_id), e.at, e.host_id)
        for e in history.events
        if (e.type, e.subject_id) == (PUBLICATION_RECORDED, video["id"])
    )
