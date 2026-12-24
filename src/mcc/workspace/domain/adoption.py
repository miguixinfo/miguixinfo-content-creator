"""What can be brought in from another system, and what it may not overwrite (AD-28).

A seed only adds what is missing. Nothing that is already in the store is rewritten, a
permission that was revoked is not granted again, and publishing is never enabled.
"""

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.workspace.domain import permissions

VIDEO_IMPORTED: Final = "video.imported"
KNOWLEDGE_IMPORTED: Final = "knowledge.imported"
PUBLICATION_RECORDED: Final = "video.publication_recorded"
MEASUREMENTS_IMPORTED: Final = "video.measurements_imported"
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


@dataclass(frozen=True)
class AdoptedMeasurements:
    """What happened to the measurements of one card."""

    added: int = 0
    # The ages of those that the source now says differently; the stored ones stay.
    changed: tuple[float | None, ...] = ()
    # The ages that another source had already measured; nothing is added for them.
    measured_by_mcc: tuple[float | None, ...] = ()
    synced: bool = True
    history_recorded: bool = True


@dataclass(frozen=True)
class Appended:
    content: bytes
    added: int
    changed: tuple[float | None, ...]
    measured_by_mcc: tuple[float | None, ...]
    # How many lines of this source the file already had.
    before: int


def append_measurements(
    previous: bytes | None, rows: Sequence[Mapping[str, Any]]
) -> Appended | None:
    """`previous` with the rows it lacks at the end; what it holds is never rewritten.

    A measurement is told apart by its source, its age and how many of that age come
    before it. An age that another source measured is not added again. None if a stored line
    cannot be read: nothing could be told apart then.
    """
    stored: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    seen: Counter[tuple[Any, ...]] = Counter()
    try:
        for line in (previous or b"").decode("utf-8").split("\n"):
            if line.strip():
                row = json.loads(line)
                key = (row["source"], row["age_days"])
                stored[(*key, seen[key])] = row
                seen[key] += 1
    except (ValueError, TypeError, KeyError, RecursionError):
        return None
    sources = {row["source"] for row in rows}
    others = {age for source, age, _ in stored if source not in sources}
    wanted: Counter[tuple[Any, ...]] = Counter()
    measured: list[float | None] = []
    added: list[str] = []
    changed: list[float | None] = []
    for row in rows:
        key = (row["source"], row["age_days"])
        found = stored.get((*key, wanted[key]))
        wanted[key] += 1
        if found is None and row["age_days"] in others:
            measured.append(row["age_days"])
        elif found is None:
            added.append(json.dumps(row, ensure_ascii=False) + "\n")
        elif _canonical({name: found.get(name) for name in row}) != _canonical(row):
            changed.append(row["age_days"])
    content = previous or b""
    if added and content and not content.endswith(b"\n"):
        content += b"\n"
    before = sum(number for key, number in seen.items() if key[0] in sources)
    return Appended(
        content + "".join(added).encode("utf-8"),
        len(added),
        tuple(changed),
        tuple(measured),
        before,
    )


def _canonical(row: Mapping[str, Any]) -> str:
    return json.dumps(row, sort_keys=True)
