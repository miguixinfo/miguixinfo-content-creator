"""What choosing one side of a conflict would lose or give back (E06-REQ-04.10 to 04.13).

Where a version cannot be understood, it is taken for the worst: it may hold a send, and
it may be narrower than the one that is chosen.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Final

from mcc.shared.domain.secrets import REDACTED, looks_secret

_SENT_STATES = ("publishing", "published", "measured")
_SENT_LEGACY = ("published", "sent_unknown")
# What an account without `stale_after_h` uses.
_STALE_DEFAULT = 20
# Every field that `send_permission` reads, each judged by `permits_more` or fixed by the
# schema. A test fails if it starts to read another one.
PROJECT_READ: Final = frozenset(
    ("schema_version", "project_id", "kind", "status", "accounts", "authorizations")
)
ACCOUNT_READ: Final = frozenset(
    ("schema_version", "account_id", "platform", "timezone", "credential_status", "publishing")
)
PUBLISHING_READ: Final = frozenset(("enabled", "stale_after_h"))
_CREDENTIAL: Final = {"invalid": 0, "unknown": 1, "valid": 2}
# Nearer to being sent. A `failed` one does not go out again unless it is scheduled.
_NEARER: Final = {"draft": 0, "failed": 0, "scheduled": 1}
_SCHEDULE: Final = ("status", "scheduled_at", "account_id", "render_id", "sha256")


def sends(document: Mapping[str, Any]) -> set[tuple[str, str]]:
    """What of a publication, or of the old record of a video, says that it went out."""
    found: set[tuple[str, str]] = set()
    if post := document.get("post_id"):
        found.add(("post_id", str(post)))
    if document.get("status") in _SENT_STATES:
        found.add(("sent", ""))
    attempts = document.get("attempts")
    for attempt in attempts if isinstance(attempts, list) else []:
        if isinstance(attempt, Mapping) and (at := attempt.get("commit_started_at")):
            found.add(("attempt", str(at)))
    legacy = document.get("legacy")
    if isinstance(legacy, Mapping) and legacy.get("publication") in _SENT_LEGACY:
        found.add(("legacy", ""))
    return found


def revives(chosen: Mapping[str, Any], other: Mapping[str, Any]) -> bool:
    """Whether the chosen `video.json` brings back what the discarded one took back: an
    archive, a rejection it does not know, or an approval that the other one withdrew,
    replaced, or has something newer than."""
    if other.get("status") == "archived":
        return chosen.get("status") != "archived"
    approval = chosen.get("approval")
    if not isinstance(approval, Mapping):
        return False
    decisions = _decisions(other)
    known = _decisions(chosen)
    unknown = [d for d in decisions if d not in known]
    if any(d.get("decision") == "rejected" for d in unknown):
        return True
    current, at = other.get("approval"), approval.get("approved_at")
    if current != approval and any(
        d.get("decision") == "approved" and d.get("at") == at for d in decisions
    ):
        return True
    if any(_not_before(d.get("at"), at) for d in unknown):
        return True
    return current is None and _newer_render(chosen, other, approval)


def _not_before(one: Any, two: Any) -> bool:
    """Whether an instant is the other one or later; True if it cannot be told."""
    try:
        return datetime.fromisoformat(one) >= datetime.fromisoformat(two)
    except (TypeError, ValueError):
        return True


def _newer_render(
    chosen: Mapping[str, Any], other: Mapping[str, Any], approval: Mapping[str, Any]
) -> bool:
    """Whether the other one has a final render that the chosen one does not know, of the
    version of the approved one or later: it would have taken the approval back."""
    mine = _finals(chosen)
    version = mine.get(approval.get("render_id"), 0)
    return any(n >= version for name, n in _finals(other).items() if name not in mine)


def _finals(document: Mapping[str, Any]) -> dict[Any, Any]:
    return {
        r.get("render_id"): r.get("version", 0)
        for r in document.get("renders") or []
        if r.get("kind") == "final"
    }


def _decisions(document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    found = document.get("decisions")
    return [d for d in found if isinstance(d, Mapping)] if isinstance(found, list) else []


def permits_more(
    path: str, chosen: Mapping[str, Any], other: Mapping[str, Any] | None
) -> list[str]:
    """The names of what the chosen `project.yaml` or `account.yaml` allows beyond the other
    one. `other` is None when the discarded version cannot be read."""
    if other is None:
        return ["unreadable"]
    if path == "project.yaml":
        return _project(chosen, other)
    return _account(chosen, other)


def _project(chosen: Mapping[str, Any], other: Mapping[str, Any]) -> list[str]:
    found = []
    mine, theirs = _in_force(chosen), _in_force(other)
    # Also dropping one that asks for each video, from an account that keeps a standing one.
    standing = {e[0] for e in mine if e[1] == "standing"}
    if not mine <= theirs or any(e[0] in standing and e[1] != "standing" for e in theirs - mine):
        found.append("authorizations")
    caps = _caps(other)
    for key, (daily, monthly) in _caps(chosen).items():
        if key not in caps or daily > caps[key][0] or monthly > caps[key][1]:
            found.append("budgets")
            break
    if chosen.get("status") == "active" and other.get("status") != "active":
        found.append("status")
    if not set(chosen.get("accounts") or []) <= set(other.get("accounts") or []):
        found.append("accounts")
    # It says where the videos are: with another one they may be read differently.
    if chosen.get("kind") != other.get("kind"):
        found.append("kind")
    return found


def _in_force(document: Mapping[str, Any]) -> set[tuple[str, str, str, str, str]]:
    """By account, mode, each thing in its scope, and which grant it is: a later one
    overrides a revocation that the earlier one does not."""
    return {
        (
            str(entry.get("account_id")),
            str(entry.get("mode")),
            str(item),
            str(entry.get("granted_at")),
            str(entry.get("source")),
        )
        for entry in document.get("authorizations") or []
        if entry.get("revoked_at") is None
        for item in entry.get("scope") or []
    }


def _caps(document: Mapping[str, Any]) -> dict[tuple[str, str], tuple[float, float]]:
    return {
        (str(b.get("provider")).casefold(), str(b.get("unit")).casefold()): (
            b.get("daily", 0),
            b.get("monthly", 0),
        )
        for b in document.get("budgets") or []
    }


def _account(chosen: Mapping[str, Any], other: Mapping[str, Any]) -> list[str]:
    new, old = chosen.get("publishing") or {}, other.get("publishing") or {}
    found = []
    if new.get("enabled") and not old.get("enabled"):
        found.append("publishing.enabled")
    if new.get("runner") != old.get("runner"):
        found.append("publishing.runner")
    if _limit(new, "max_per_day", float("inf")) > _limit(old, "max_per_day", float("inf")):
        found.append("publishing.max_per_day")
    if _limit(new, "stale_after_h", _STALE_DEFAULT) > _limit(old, "stale_after_h", _STALE_DEFAULT):
        found.append("publishing.stale_after_h")
    if _credential(chosen) > _credential(other):
        found.append("credential_status")
    # Which of two is wider cannot be told here: any difference is asked about.
    found += [
        name
        for name in ("platform", "timezone", "credential_ref")
        if chosen.get(name) != other.get(name)
    ]
    return found


def _credential(document: Mapping[str, Any]) -> int:
    return _CREDENTIAL.get(str(document.get("credential_status")), _CREDENTIAL["unknown"])


def schedules_more(chosen: Mapping[str, Any], other: Mapping[str, Any]) -> list[str]:
    """What of a publication the chosen version has nearer to being sent than the other one:
    scheduled where it was not, or scheduled for something else."""
    if chosen.get("status") != "scheduled":
        return []
    status = other.get("status")
    if _NEARER.get(str(status), 2) == 0:
        return ["publication.status"]
    return [f"publication.{n}" for n in _SCHEDULE if chosen.get(n) != other.get(n)]


def _limit(publishing: Mapping[str, Any], name: str, default: float) -> float:
    value = publishing.get(name)
    return default if value is None else float(value)


def differing_fields(one: Mapping[str, Any], other: Mapping[str, Any]) -> list[str]:
    """The names of the fields that are not the same, never their values."""
    found: list[str] = []
    for name in sorted({*one, *other}, key=str):
        first, second = one.get(name), other.get(name)
        if first == second and (name in one) == (name in other):
            continue
        shown = REDACTED if looks_secret(str(name)) else str(name)
        if isinstance(first, Mapping) and isinstance(second, Mapping):
            found += [f"{shown}.{inner}" for inner in differing_fields(first, second)]
        else:
            found.append(shown)
    return found


def missing_lines(here: bytes, there: bytes, limit: int = 20) -> list[str]:
    """The lines of `there` that `here` lacks; a line with a key is not repeated."""
    have = set(here.split(b"\n"))
    lines = [line for line in there.split(b"\n") if line and line not in have]
    shown = (line.decode("utf-8", "replace") for line in lines[:limit])
    return [REDACTED if looks_secret(line) else line for line in shown]
