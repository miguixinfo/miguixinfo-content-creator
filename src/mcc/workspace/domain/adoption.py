"""What can be brought in from another system, and what it may not overwrite (AD-28).

A seed only adds what is missing. Nothing that is already in the store is rewritten, a
permission that was revoked is not granted again, and publishing is never enabled.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from mcc.workspace.domain import permissions

VIDEO_IMPORTED: Final = "video.imported"
# Where the first version of an adopted video is copied to, inside its folder.
FIRST_RENDER: Final = "renders/v001.mp4"


@dataclass(frozen=True)
class AccountSeed:
    account_id: str
    platform: str
    handle: str
    timezone: str
    credential_ref: str
    runner: str
    max_per_day: int | None
    stale_after_h: int | None


@dataclass(frozen=True)
class GrantSeed:
    """A standing authorization that Miguel already gave: when, and where it says so."""

    decided_at: str
    source: str


@dataclass(frozen=True)
class BudgetSeed:
    provider: str
    unit: str
    daily: float
    monthly: float
    decided_at: str
    source: str


@dataclass(frozen=True)
class ProjectSeed:
    project_id: str
    name: str
    niche: str | None
    excluded_topics: tuple[str, ...]
    account: AccountSeed
    grant: GrantSeed | None
    budgets: tuple[BudgetSeed, ...]


@dataclass(frozen=True)
class VideoFile:
    """A file to copy as the first version: where it is and what it was seen to hold."""

    path: str
    sha256: str
    duration_s: float


@dataclass(frozen=True)
class VideoSeed:
    project_id: str
    account_id: str
    date: str
    slug: str
    title: str
    length_class: str
    # Where it comes from; `source` tells apart what was adopted from what was made here.
    legacy: Mapping[str, Any]
    file: VideoFile | None
    # Published or queued by the other system, so the standing authorization covered it.
    delivered: bool
    # The grant of the project seed, for a dry run over a project that does not exist yet.
    grant: GrantSeed | None


@dataclass(frozen=True)
class AdoptedProject:
    """What happened to each piece: `created`, `existing` or why it was left as it was."""

    changed: bool
    project: str
    account: str
    enabled: bool
    runner: str
    authorization: str
    budgets: tuple[tuple[str, str, str], ...]
    creates: tuple[str, ...]
    synced: bool = True


@dataclass(frozen=True)
class AdoptedVideo:
    """`outcome` is `imported`, `existing`, `source_changed`, `kept_changed` or `conflict`."""

    changed: bool
    outcome: str
    folder: str
    status: str
    video_id: str | None
    differences: tuple[str, ...] = ()
    synced: bool = True
    history_recorded: bool = True


def standing_reference(
    project: Mapping[str, Any], account_id: str
) -> tuple[dict[str, Any], str] | None:
    """The authorization in force that covers any video of the account, if it is standing."""
    if account_id not in project["accounts"]:
        return None
    covering = [
        e
        for e in project["authorizations"]
        if e["account_id"] == account_id
        and e["revoked_at"] is None
        and permissions.EVERY_FORMAT in e["scope"]
    ]
    if not covering or any(e["mode"] != permissions.Mode.STANDING for e in covering):
        return None
    return permissions.standing_grant(project, account_id, None)


def source_differences(wanted: Mapping[str, Any], existing: Mapping[str, Any]) -> tuple[str, ...]:
    """What the source now says that the adopted video does not.

    The state is left out: it follows the permissions of the moment, not the source.
    """
    names = [n for n in ("title", "length_class", "legacy") if existing.get(n) != wanted[n]]
    prints = [[r["sha256"] for r in video["renders"]] for video in (wanted, existing)]
    if prints[0] != prints[1]:
        names.append("renders")
    return tuple(names)
