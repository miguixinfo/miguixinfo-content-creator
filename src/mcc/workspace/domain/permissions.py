"""Accounts, authorizations and budgets (E02-REQ-02, E02-REQ-03).

Only registered here: the queue (E05) and the budget gate (E04) enforce them.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import time
from enum import StrEnum
from typing import Any, Final

from mcc.shared.domain.secrets import has_secret_prefix
from mcc.workspace.domain.project import SCHEMA_VERSION, SendBlock

ACCOUNTS: Final = "accounts"
ACCOUNT_FILE: Final = "account.yaml"
# Stands for every format in the scope of an authorization. An empty scope is not valid.
EVERY_FORMAT: Final = "*"
# Only Miguel grants; `--source` refers to the message where the decision was given.
GRANTOR: Final = "owner"

# A credential is named, never written: the `<REF>` of `MCC_SECRET_<REF>` (AD-10).
CREDENTIAL_REF_PATTERN: Final = r"^[A-Z][A-Z0-9]{0,15}(_[A-Z0-9]{1,16})*$"
# A service or a unit, written one way only: two spellings would be two caps.
SERVICE_NAME_PATTERN: Final = r"^[a-z][a-z0-9]{0,15}([-_][a-z0-9]{1,16})*$"
NAME_LENGTH: Final = 48
# Enough for `meta-2`; a hexadecimal key or a UUID has many more.
NAME_DIGITS: Final = 8

# What `account show` answers: a field written by hand might hold a secret.
ACCOUNT_FIELDS: Final = (
    "schema_version",
    "account_id",
    "platform",
    "handle",
    "timezone",
    "credential_ref",
    "credential_status",
    "publishing",
)
PUBLISHING_FIELDS: Final = (
    "enabled",
    "runner",
    "max_per_day",
    "stale_after_h",
    "slots",
    "reserve_after",
)


class Platform(StrEnum):
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"


class Runner(StrEnum):
    CLOUD = "cloud"
    LOCAL = "local"


class Mode(StrEnum):
    PER_VIDEO = "per_video"
    STANDING = "standing"


def _is_name(value: str, pattern: str) -> bool:
    """Whether it has the shape of a name and does not look like a secret."""
    return (
        len(value) <= NAME_LENGTH
        and re.fullmatch(pattern, value) is not None
        and sum(char.isdigit() for char in value) <= NAME_DIGITS
        and not has_secret_prefix(value)
    )


def is_credential_ref(value: str) -> bool:
    return _is_name(value, CREDENTIAL_REF_PATTERN)


def is_service_name(value: str) -> bool:
    return _is_name(value, SERVICE_NAME_PATTERN)


def is_text(value: str) -> bool:
    """Whether it says something and can be written as UTF-8."""
    return bool(value.strip()) and not any("\ud800" <= char <= "\udfff" for char in value)


@dataclass(frozen=True)
class NewAccount:
    account_id: str
    platform: str
    handle: str
    timezone: str
    credential_ref: str
    runner: str

    def differences(self, document: Mapping[str, Any]) -> list[str]:
        """The fields of an existing manifest that this order would not have written."""
        expected = account_document(self)
        fields = ("platform", "handle", "timezone", "credential_ref")
        differing = [name for name in fields if document.get(name) != expected[name]]
        if document.get("publishing", {}).get("runner") != self.runner:
            differing.append("runner")
        return differing


def account_document(new: NewAccount) -> dict[str, Any]:
    """A new `account.yaml`: publishing is off (E02-REQ-02.2) and nothing is assumed."""
    return {
        "schema_version": SCHEMA_VERSION,
        "account_id": new.account_id,
        "platform": new.platform,
        "handle": new.handle,
        "timezone": new.timezone,
        "credential_ref": new.credential_ref,
        "credential_status": "unknown",
        "publishing": {
            "enabled": False,
            "runner": new.runner,
            "max_per_day": None,
            "stale_after_h": None,
            "slots": [],
            "reserve_after": None,
        },
    }


# Meta admits no more than this in a day, and a year is as good as never.
MAX_PER_DAY: Final = 50
MAX_STALE_H: Final = 24 * 365
# A send lasts some ten minutes, and a reserve has to go out in its own day.
LAST_RESERVE: Final = time(23, 30)


def local_clock(value: str) -> time | None:
    """`HH:MM`, as `reserve_after` is written; None if it is anything else."""
    found = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", value)
    return None if found is None else time(int(found[1]), int(found[2]))


def public_account(document: Mapping[str, Any]) -> dict[str, Any]:
    shown = {name: document[name] for name in ACCOUNT_FIELDS if name in document}
    publishing = document["publishing"]
    shown["publishing"] = {n: publishing[n] for n in PUBLISHING_FIELDS if n in publishing}
    return shown


@dataclass(frozen=True)
class PermissionChange:
    """The manifest after a change, and what its event says."""

    document: dict[str, Any]
    event_type: str
    subject_id: str
    before: str
    after: str
    # The instant the manifest holds: the event says the same, so they can be told apart.
    at: str


def _in_force(entries: Sequence[Mapping[str, Any]], account_id: str) -> list[Mapping[str, Any]]:
    return [e for e in entries if e["account_id"] == account_id and e["revoked_at"] is None]


def described(entries: Sequence[Mapping[str, Any]]) -> str:
    return " ".join(f"{e['mode']}:{','.join(e['scope'])}" for e in entries) or "none"


def _revoked(
    entries: Sequence[Mapping[str, Any]], account_id: str, at: str
) -> list[Mapping[str, Any]]:
    """Every entry, kept; those of the account that were in force get their date."""
    current = _in_force(entries, account_id)
    return [dict(e) | {"revoked_at": at} if e in current else e for e in entries]


def grant(
    project: Mapping[str, Any],
    account_id: str,
    mode: Mode,
    formats: Sequence[str],
    source: str,
    at: str,
) -> PermissionChange | None:
    """The new decision replaces the one in force for the account; None if it says the same."""
    scope = sorted(set(formats)) or [EVERY_FORMAT]
    if EVERY_FORMAT in scope:
        scope = [EVERY_FORMAT]
    entries = project["authorizations"]
    current = _in_force(entries, account_id)
    if [(e["mode"], e["scope"], e["source"]) for e in current] == [(mode, scope, source)]:
        return None
    entry = {
        "account_id": account_id,
        "mode": mode.value,
        "scope": scope,
        "granted_by": GRANTOR,
        "granted_at": at,
        "source": source,
        "revoked_at": None,
    }
    document = dict(project) | {"authorizations": [*_revoked(entries, account_id, at), entry]}
    after = described([entry])
    return PermissionChange(
        document, "authorization.granted", account_id, described(current), after, at
    )


def revoke(project: Mapping[str, Any], account_id: str, at: str) -> PermissionChange | None:
    entries = project["authorizations"]
    current = _in_force(entries, account_id)
    if not current:
        return None
    document = dict(project) | {"authorizations": _revoked(entries, account_id, at)}
    return PermissionChange(
        document, "authorization.revoked", account_id, described(current), "none", at
    )


def withdrawal(project: Mapping[str, Any], account_id: str, at: str) -> PermissionChange:
    """What `--revoke` records. Also with nothing in force here: another machine or an earlier
    approval may hold a permission, so the history must say that it was taken back."""
    return revoke(project, account_id, at) or PermissionChange(
        dict(project), "authorization.revoked", account_id, "none", "none", at
    )


def set_budget(
    project: Mapping[str, Any],
    provider: str,
    unit: str,
    daily: float,
    monthly: float,
    source: str,
    at: str,
) -> PermissionChange | None:
    """One cap per service and unit; the history of the previous ones is in the events."""
    entry = {
        "provider": provider,
        "unit": unit,
        "daily": _amount(daily),
        "monthly": _amount(monthly),
        "authorized_by": GRANTOR,
        "authorized_at": at,
        "source": source,
    }
    budgets = list(project["budgets"])
    before = "none"
    found = [i for i, e in enumerate(budgets) if (e["provider"], e["unit"]) == (provider, unit)]
    if found:
        old = budgets[found[0]]
        if all(old[name] == entry[name] for name in ("daily", "monthly", "source")):
            return None
        before = f"{old['daily']}/{old['monthly']}"
        budgets[found[0]] = entry
    else:
        budgets.append(entry)
    return PermissionChange(
        dict(project) | {"budgets": budgets},
        "budget.approved",
        f"{provider}:{unit}",
        before,
        f"{entry['daily']}/{entry['monthly']}",
        at,
    )


def _amount(value: float) -> float:
    """`1000` rather than `1000.0`."""
    return int(value) if value == int(value) else value


class Refusal(StrEnum):
    """Why something is not allowed. The blocks of sending keep their own values."""

    STORE_PAUSED = "store_paused"
    PROJECT_PAUSED = "project_paused"
    PROJECT_ARCHIVED = "project_archived"
    ACCOUNT_DISABLED = "account_disabled"
    CREDENTIAL_INVALID = "credential_invalid"
    TIMEZONE_INVALID = "timezone_invalid"
    NO_STANDING_AUTHORIZATION = "no_standing_authorization"
    NO_BUDGET = "no_budget"


@dataclass(frozen=True)
class PublishingApproval:
    """Allowed only by a standing authorization that covers the video; else `reason` says why."""

    reason: Refusal | None

    @property
    def allowed(self) -> bool:
        return self.reason is None

    @property
    def required(self) -> bool:
        """Whether Miguel has to approve this video."""
        return not self.allowed


def covering(
    project: Mapping[str, Any], account_id: str, video_format: str | None
) -> list[Mapping[str, Any]]:
    """The authorizations in force for the account that cover the format."""
    return [
        e
        for e in _in_force(project["authorizations"], account_id)
        if EVERY_FORMAT in e["scope"] or video_format in e["scope"]
    ]


def standing_grant(
    project: Mapping[str, Any], account_id: str, video_format: str | None
) -> tuple[dict[str, Any], str]:
    """Which authorization gives the permission, and its source.

    Only for an account that `publishing_approval` allows. The entries are only ever added
    to, so the number of one among those of its account tells it apart from a later one,
    even if granted within the same second.
    """
    entry = covering(project, account_id, video_format)[-1]
    own = [e for e in project["authorizations"] if e["account_id"] == account_id]
    reference = {
        "account_id": account_id,
        "granted_at": entry["granted_at"],
        "number": own.index(entry) + 1,
    }
    return reference, entry["source"]


def is_grant_in_force(
    project: Mapping[str, Any],
    reference: Mapping[str, Any],
    source: str,
    video_format: str | None,
) -> bool:
    """Whether that very authorization still stands and covers the format."""
    account_id, number = reference["account_id"], reference["number"]
    own = [e for e in project["authorizations"] if e["account_id"] == account_id]
    if not 1 <= number <= len(own):
        return False
    entry = own[number - 1]
    same = (entry["granted_at"], entry["source"]) == (reference["granted_at"], source)
    return same and entry in covering(project, account_id, video_format)


def publishing_approval(
    project: Mapping[str, Any],
    account: Mapping[str, Any],
    video_format: str | None,
    block: SendBlock | None,
    known_timezone: bool,
) -> PublishingApproval:
    """INV-6.1. An unknown format is covered only by an authorization for every format."""
    if block is not None:
        return PublishingApproval(Refusal(block.value))
    if not account["publishing"]["enabled"]:
        return PublishingApproval(Refusal.ACCOUNT_DISABLED)
    if account["credential_status"] == "invalid":
        return PublishingApproval(Refusal.CREDENTIAL_INVALID)
    if not known_timezone:
        return PublishingApproval(Refusal.TIMEZONE_INVALID)
    entries = covering(project, account["account_id"], video_format)
    # Should two disagree, the one that asks Miguel wins.
    standing = bool(entries) and all(e["mode"] == Mode.STANDING for e in entries)
    return PublishingApproval(None if standing else Refusal.NO_STANDING_AUTHORIZATION)


@dataclass(frozen=True)
class SpendingLimit:
    """What may be spent on a service, in its unit; zero without a budget (INV-5.1)."""

    daily: float = 0
    monthly: float = 0
    reason: Refusal | None = None

    @property
    def allowed(self) -> bool:
        return self.daily > 0 and self.monthly > 0


def spending_limit(
    project: Mapping[str, Any], provider: str, unit: str, block: SendBlock | None
) -> SpendingLimit:
    if block is not None:
        return SpendingLimit(reason=Refusal(block.value))
    for entry in project["budgets"]:
        if (entry["provider"], entry["unit"]) == (provider, unit):
            daily, monthly = entry["daily"], entry["monthly"]
            reason = None if daily > 0 and monthly > 0 else Refusal.NO_BUDGET
            return SpendingLimit(daily, monthly, reason)
    return SpendingLimit(reason=Refusal.NO_BUDGET)
