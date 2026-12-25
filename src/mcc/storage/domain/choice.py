"""What choosing one side of a conflict would lose or give back (E06-REQ-04.10 to 04.13).

Where a version cannot be understood, it is taken for the worst: it may hold a send, and
it may be narrower than the one that is chosen.
"""

from collections.abc import Mapping
from typing import Any

from mcc.shared.domain.secrets import REDACTED, looks_secret

_SENT_STATES = ("publishing", "published", "measured")
_SENT_LEGACY = ("published", "sent_unknown")
# What an account without `stale_after_h` uses.
_STALE_DEFAULT = 20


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
    archive, a rejection it does not know, or its own approval, since withdrawn."""
    if other.get("status") == "archived":
        return chosen.get("status") != "archived"
    approval = chosen.get("approval")
    if not isinstance(approval, Mapping):
        return False
    decisions = _decisions(other)
    known = _decisions(chosen)
    if any(d.get("decision") == "rejected" and d not in known for d in decisions):
        return True
    return other.get("approval") is None and any(
        d.get("decision") == "approved" and d.get("at") == approval.get("approved_at")
        for d in decisions
    )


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
    if not _in_force(chosen) <= _in_force(other):
        found.append("authorizations")
    caps = _caps(other)
    for key, (daily, monthly) in _caps(chosen).items():
        if key not in caps or daily > caps[key][0] or monthly > caps[key][1]:
            found.append("budgets")
            break
    if chosen.get("status") == "active" and other.get("status") != "active":
        found.append("status")
    return found


def _in_force(document: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    """By account, mode and each thing in its scope."""
    return {
        (str(entry.get("account_id")), str(entry.get("mode")), str(item))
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
    return found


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
