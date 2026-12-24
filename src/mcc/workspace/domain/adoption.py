"""What can be brought in from another system, and what it may not overwrite (AD-28).

A seed only adds what is missing. Nothing that is already in the store is rewritten, a
permission that was revoked is not granted again, and publishing is never enabled.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from mcc.workspace.domain import permissions

VIDEO_IMPORTED: Final = "video.imported"
KNOWLEDGE_IMPORTED: Final = "knowledge.imported"
PUBLICATION_RECORDED: Final = "video.publication_recorded"
# How much each legacy publication state commits; the last two are never taken back.
_PUBLICATION_RANK: Final = {"none": 0, "queued": 1, "sent_unknown": 2, "published": 3}
# How many revisions of a video are only the migration writing down a publication.
REFRESHES: Final = "refreshes"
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
    history_recorded: bool = True
    # The niche the project is left with.
    niche: str | None = None
    # The name of the project as stored, which may not be the one of the source.
    name: str | None = None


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
    # The legacy publication state that the store had, for a video that was already there.
    previous_publication: str | None = None


def with_publication(stored: Mapping[str, Any], seen: Mapping[str, Any]) -> dict[str, Any] | None:
    """`legacy` with what the source now says was published; None if that adds nothing.

    A publication is a fact about the outside world: what went out, or may have, stays.
    """
    before, after = stored.get("publication"), seen["publication"]
    rank = _PUBLICATION_RANK.get(str(before))
    if rank is None:
        if _PUBLICATION_RANK[after] < _PUBLICATION_RANK["sent_unknown"]:
            after = before
    elif rank >= _PUBLICATION_RANK["sent_unknown"] and _PUBLICATION_RANK[after] < rank:
        after = before
    facts = {name: seen[name] for name in ("url", "published_on") if seen.get(name)}
    updated = dict(stored) | {"publication": after} | facts
    if updated == dict(stored):
        return None
    return updated | {REFRESHES: stored.get(REFRESHES, 0) + 1}


def changed_by_mcc(video: Mapping[str, Any]) -> bool:
    legacy = video.get("legacy") or {}
    return bool(video["revision"] > 1 + legacy.get(REFRESHES, 0))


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
    names = [n for n in ("title", "length_class") if existing.get(n) != wanted[n]]
    legacy = dict(existing.get("legacy") or {})
    legacy.pop(REFRESHES, None)
    if legacy != wanted["legacy"]:
        names.append("legacy")
    prints = [[r["sha256"] for r in video["renders"]] for video in (wanted, existing)]
    if prints[0] != prints[1]:
        names.append("renders")
    return tuple(names)
