"""Renders, and the approval of exactly the one that was seen (E02-REQ-05, AD-9, INV-6)."""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Final

# The only folder of a video that holds renders (AD-18).
RENDERS: Final = "renders"
RENDER_ID_PATTERN: Final = r"^rnd_[0-9A-HJKMNP-TV-Z]{26}$"
# A rate written exactly: `30` or `30000/1001`.
_RATE: Final = r"[1-9][0-9]{0,8}(/[1-9][0-9]{0,8})?"
# The frames a second that a video may have, both included.
_SLOWEST: Final = 1
_FASTEST: Final = 240
# An instant with its zone, as ISO 8601 writes it in full.
_INSTANT: Final = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})"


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


def provenance_path(path: str) -> str | None:
    """`renders/v001.json`, beside `renders/v001.mp4`; None if a render has no such file."""
    return path.removesuffix(".mp4") + ".json" if path.endswith(".mp4") else None


@dataclass(frozen=True)
class RenderFacts:
    """What the provenance of a version says about it; None where it does not say it."""

    created_at: str | None = None
    # Frames a second, exact: `30` or `30000/1001`.
    frame_rate: str | None = None
    # The version that it is a trim of.
    parent_render_id: str | None = None


def render_facts(content: bytes, render_id: str) -> RenderFacts:
    """Read from `renders/vNNN.json`, which is data: nothing it does not say well is taken,
    and nothing at all if it is that of another render."""
    try:
        record = json.loads(content)
    except (ValueError, RecursionError):
        return RenderFacts()
    if not isinstance(record, dict) or record.get("render_id") != render_id:
        return RenderFacts()
    rate = record.get("frame_rate")
    parent = record.get("parent_render_id")
    return RenderFacts(
        _date(record.get("created_at")),
        _rate(record.get("fps") if rate is None else rate),
        parent if isinstance(parent, str) and is_render_id(parent) else None,
    )


def _date(value: object) -> str | None:
    # `fromisoformat` alone takes any separator and any length of fraction.
    if not isinstance(value, str) or not re.fullmatch(_INSTANT, value, re.ASCII):
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def _rate(value: object) -> str | None:
    # `True` is an `int` too.
    if type(value) is int:
        return str(value) if _SLOWEST <= value <= _FASTEST else None
    if not isinstance(value, str) or not re.fullmatch(_RATE, value):
        return None
    frames, _, seconds = value.partition("/")
    every = int(seconds or 1)
    return value if _SLOWEST * every <= int(frames) <= _FASTEST * every else None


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


_STATUSES: Final = ("draft", "scheduled", "publishing", "published", "failed", "measured")
_OUTCOMES: Final = ("pending", "published", "rejected", "unknown")


def is_readable_publication(found: object) -> bool:
    """Whether every field that decides if it went out has the type it must have."""
    if not isinstance(found, dict) or found.get("schema_version") != 1:
        return False
    texts = ("sha256", "post_id", "url", "published_at")
    if found.get("status") not in _STATUSES or not all(
        n in found and isinstance(found[n], str | None) for n in texts
    ):
        return False
    attempts = found.get("attempts")
    return isinstance(attempts, list) and all(
        isinstance(a, dict)
        and a.get("outcome") in _OUTCOMES
        and isinstance(a.get("host_id"), str)
        and _is_instant(a.get("started_at"))
        and (a.get("commit_started_at") is None or _is_instant(a.get("commit_started_at")))
        for a in attempts
    )


def _is_instant(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def before_attempt(publication: Mapping[str, Any], attempt_id: str | None) -> Mapping[str, Any]:
    """The publication as it was before that attempt, for the process that is making it.

    Only while it is the last one, still open and without the order to publish; any other
    publication comes back as it is.
    """
    attempts = publication.get("attempts") or []
    if attempt_id is None or publication.get("status") != "publishing" or not attempts:
        return publication
    last = attempts[-1]
    if (last.get("attempt_id"), last.get("outcome")) != (attempt_id, "pending"):
        return publication
    if last.get("commit_started_at") is not None:
        return publication
    return {**publication, "status": "scheduled", "attempts": attempts[:-1]}


def decided_by_publication(
    publication: Mapping[str, Any] | None,
    account_id: str,
    origin: str,
    approved: str | None,
    rejected_since: bool = False,
) -> bool | None:
    """INV-7.7: whether the video went out, or may have, as the publication of the account it
    came from says; None if it says nothing and `may_be_published` still rules (INV-7.8).

    A send of that account always counts. To overrule the old note the publication must be of
    the approved file (`approved`): another account then relies on its own register and the
    repeated-file check, and after a network that said no, `rejected_since` says that the
    refusal is later than what the note tells.
    """
    if publication is None:
        return None
    sent = (
        publication.get("status") not in ("draft", "scheduled", "failed")
        or any(publication.get(n) is not None for n in ("post_id", "url", "published_at"))
        or any(
            a.get("outcome") != "rejected"
            and (a.get("outcome") != "pending" or a.get("commit_started_at") is not None)
            for a in publication.get("attempts") or []
        )
    )
    if sent and account_id == origin:
        return True
    if approved is None or publication.get("sha256") != approved:
        return None
    if account_id != origin:
        return False if sent else None
    return False if publication.get("status") == "failed" and rejected_since else None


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
