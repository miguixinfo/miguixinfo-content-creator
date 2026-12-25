"""Renders, and the approval of exactly the one that was seen (E02-REQ-05, AD-9, INV-6)."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Final

# The only folder of a video that holds renders (AD-18).
RENDERS: Final = "renders"
RENDER_ID_PATTERN: Final = r"^rnd_[0-9A-HJKMNP-TV-Z]{26}$"


class RenderKind(StrEnum):
    PREVIEW = "preview"
    FINAL = "final"


class Approver(StrEnum):
    """Whose permission an approval is: Miguel's word or a standing authorization."""

    OWNER = "owner"
    STANDING = "standing"


class ApprovalRefusal(StrEnum):
    """Why a video does not count as approved; the blocks of sending keep their own values."""

    STORE_PAUSED = "store_paused"
    PROJECT_PAUSED = "project_paused"
    PROJECT_ARCHIVED = "project_archived"
    # It went out, or may have, through the legacy system.
    ALREADY_PUBLISHED = "already_published"
    NOT_APPROVED = "not_approved"
    APPROVAL_MISMATCH = "approval_mismatch"
    NO_STANDING_AUTHORIZATION = "no_standing_authorization"
    RENDER_MISSING = "render_missing"
    RENDER_OUTSIDE = "render_outside"
    RENDER_UNREADABLE = "render_unreadable"
    RENDER_CHANGED = "render_changed"
    STATE_CHANGED = "state_changed"


@dataclass(frozen=True)
class HashedRender:
    """A fingerprint and the path of the very file it was computed from."""

    sha256: str
    path: str


@dataclass(frozen=True)
class VideoApproval:
    """Allowed only if `reason` is None; only then is there a file to use."""

    reason: ApprovalRefusal | None
    render_id: str | None = None
    sha256: str | None = None
    path: str | None = None

    @property
    def allowed(self) -> bool:
        return self.reason is None


def is_render_id(value: str) -> bool:
    return re.fullmatch(RENDER_ID_PATTERN, value) is not None


def render_path(value: str) -> str | None:
    """`renders/…` written one way only; None if it may lead anywhere else."""
    path = PurePosixPath(value)
    if "\0" in value or path.is_absolute() or ".." in path.parts:
        return None
    if len(path.parts) < 2 or path.parts[0] != RENDERS:
        return None
    return path.as_posix()


def current_final(renders: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The final render with the highest version: the only one that can be approved."""
    finals = [r for r in renders if r["kind"] == RenderKind.FINAL]
    return max(finals, key=lambda r: r["version"], default=None)


def next_version(renders: Sequence[Mapping[str, Any]]) -> int:
    return max((r["version"] for r in renders), default=0) + 1


def decision(
    verdict: str,
    at: str,
    actor: str | None,
    render_id: str | None,
    sha256: str | None,
    *,
    approved_by: str | None = None,
    source: str | None = None,
    reason: str | None = None,
    authorization: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """One entry of `decisions[]`."""
    entry: dict[str, Any] = {
        "decision": verdict,
        "at": at,
        "actor": actor,
        "render_id": render_id,
        "sha256": sha256,
        "approved_by": approved_by,
        "source": source,
        "reason": reason,
    }
    if authorization is not None:
        entry["authorization"] = dict(authorization)
    return entry


def may_be_published(video: Mapping[str, Any]) -> bool:
    """Whether the legacy system published it, may have, or does not say (INV-7).

    For videos adopted from it only. E05's `publications/` register supersedes this.
    """
    legacy = video.get("legacy")
    return legacy is not None and legacy.get("publication") not in ("none", "queued")


def legacy_account(project_id: str) -> str:
    """The account that the videos adopted from the old system came from."""
    return f"instagram-{project_id}"


def decided_by_publication(
    publication: Mapping[str, Any] | None, account_id: str, origin: str
) -> bool | None:
    """INV-7.7: whether the video went out, or may have, as the publication of the account it
    came from says; None if it says nothing and `may_be_published` still rules (INV-7.8).

    Another account only looks at whether the send is on record with its file: its own
    register and the repeated-file check do the rest.
    """
    if publication is None:
        return None
    attempts = publication.get("attempts") or []
    sent = (
        publication.get("status") not in ("draft", "scheduled", "failed")
        or any(publication.get(n) is not None for n in ("post_id", "url", "published_at"))
        or any(
            a.get("outcome") != "rejected"
            and (a.get("outcome") != "pending" or a.get("commit_started_at") is not None)
            for a in attempts
        )
    )
    if account_id != origin:
        return False if sent and publication.get("sha256") else None
    if sent:
        return True
    # Only a network that said no outweighs the old note: a pending one may be half imported.
    return False if attempts else None


# The fields of an approval and those of the decision that recorded it.
_RECORDED: Final = (
    ("render_id", "render_id"),
    ("sha256", "sha256"),
    ("approved_by", "approved_by"),
    ("source", "source"),
    ("approved_at", "at"),
    ("authorization", "authorization"),
)


def is_recorded(video: Mapping[str, Any]) -> bool:
    """Whether the approval is the one that the last decision made; else it was written by hand."""
    approval, decisions = video["approval"], video.get("decisions", [])
    if not decisions or decisions[-1]["decision"] != "approved":
        return False
    return all(approval.get(field) == decisions[-1].get(name) for field, name in _RECORDED)


def with_earlier_approval(video: Mapping[str, Any]) -> list[dict[str, Any]]:
    """`decisions[]`, holding the approval that is about to be withdrawn.

    One written by hand or imported may not be there yet.
    """
    decisions: list[dict[str, Any]] = list(video.get("decisions", []))
    approval = video["approval"]
    if approval is None:
        return decisions
    kept = any(
        d["decision"] == "approved"
        and (d["render_id"], d["sha256"], d["at"])
        == (approval["render_id"], approval["sha256"], approval["approved_at"])
        for d in decisions
    )
    if kept:
        return decisions
    entry = decision(
        "approved",
        approval["approved_at"],
        None,
        approval["render_id"],
        approval["sha256"],
        approved_by=approval["approved_by"],
        source=approval["source"],
        authorization=approval.get("authorization"),
    )
    return [*decisions, entry]
