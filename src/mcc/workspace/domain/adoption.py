"""What can be brought in from another system, and what it may not overwrite (AD-28).

A seed only adds what is missing. Nothing that is already in the store is rewritten, a
permission that was revoked is not granted again, and publishing is never enabled.
"""

import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.shared.domain.errors import MANIFEST_INVALID, CommandError
from mcc.workspace.domain import permissions

VIDEO_IMPORTED: Final = "video.imported"
KNOWLEDGE_IMPORTED: Final = "knowledge.imported"
PUBLICATION_RECORDED: Final = "video.publication_recorded"
MEASUREMENTS_IMPORTED: Final = "video.measurements_imported"
# How much each legacy publication state commits; the last three are never taken back.
# `unknown` is that of a video no record speaks of: not knowing is not "never went out".
_PUBLICATION_RANK: Final = {
    "none": 0,
    "queued": 1,
    "unknown": 2,
    "sent_unknown": 3,
    "published": 4,
}
# How many revisions of a video are only the migration writing down a publication.
REFRESHES: Final = "refreshes"
# Where the first version of an adopted video is copied to, inside its folder.
FIRST_RENDER: Final = "renders/v001.mp4"
# The fields of a line of `metrics/` that are not figures of the video.
_NOT_FIGURES: Final = frozenset(
    {"publication_id", "window_day", "age_days", "fetched_at", "missing", "source"}
)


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
    # Nothing has been produced: it comes in as an idea, with no file and nothing approved.
    idea: bool = False
    # The spare video of the old routine.
    reserve: bool = False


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
    # In a dry run, whether it would write.
    pending: bool = False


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
    # In a dry run, whether it would write.
    pending: bool = False


# What may be added next to the manifests: the inputs of a video, the typeface of the
# project and, outside it, a voice already paid. Nothing else can be written through here.
_VIDEO_INPUT: Final = re.compile(
    r"videos/\d{8}-[a-z0-9]+(?:-[a-z0-9]+)*/(?:script\.json|scenes\.js)", re.ASCII
)
_FONT: Final = "library/assets/f.woff2"
_VOICE: Final = re.compile(r"voice-cache/(?:fernando|tony)-[0-9a-f]{16}\.json", re.ASCII)


def is_voice_file(path: str) -> bool:
    """Whether it goes to the cache that every project shares."""
    return _VOICE.fullmatch(path) is not None


def is_project_file(path: str) -> bool:
    return path == _FONT or _VIDEO_INPUT.fullmatch(path) is not None


@dataclass(frozen=True)
class StoredVideo:
    folder: str
    video_id: str
    title: str
    status: str
    # The legacy record it was adopted from; None for one made here.
    source: str | None
    # (render_id, sha256) of every render, and that of the approval in force.
    renders: tuple[tuple[str, str], ...] = ()
    approved: tuple[str, str] | None = None


@dataclass(frozen=True)
class AddedFile:
    """`outcome` is `copied`, `identical` or `conflict`: another content is there, and stays."""

    outcome: str
    changed: bool
    synced: bool = True


def with_publication(stored: Mapping[str, Any], seen: Mapping[str, Any]) -> dict[str, Any] | None:
    """`legacy` with what the source now says was published; None if that adds nothing.

    A publication is a fact about the outside world: what went out, or may have, stays.
    """
    before, after = stored.get("publication"), seen["publication"]
    new_rank = _rank(after)
    rank = None if before is None else _rank(before)
    if rank is None:
        if new_rank < _PUBLICATION_RANK["unknown"]:
            after = before
    elif rank >= _PUBLICATION_RANK["unknown"] and new_rank < rank:
        after = before
    facts = {name: seen[name] for name in ("url", "published_on") if seen.get(name)}
    updated = dict(stored) | {"publication": after} | facts
    if updated == dict(stored):
        return None
    return updated | {REFRESHES: stored.get(REFRESHES, 0) + 1}


def _rank(publication: object) -> int:
    """A state that this version does not know stops the write: it could be a publication."""
    rank = _PUBLICATION_RANK.get(publication) if isinstance(publication, str) else None
    if rank is None:
        raise CommandError(
            MANIFEST_INVALID,
            "Un vídeo dice un estado de publicación que no se conoce; no se cambia.",
            "Revisa `legacy.publication` de su `video.json` o actualiza `mcc`.",
            details={"field": "legacy.publication"},
        )
    return rank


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
    source_changed: tuple[float | None, ...] = ()
    # The ages of those that the source no longer has; they stay too.
    removed_at_source: tuple[float | None, ...] = ()
    # The ages of those not added because another source has all their figures.
    measured_by_mcc: tuple[float | None, ...] = ()
    synced: bool = True
    history_recorded: bool = True


@dataclass(frozen=True)
class Appended:
    content: bytes
    found: AdoptedMeasurements
    # How many lines of this source the file already had.
    before: int


def append_measurements(
    previous: bytes | None, source: str, rows: Sequence[Mapping[str, Any]]
) -> Appended | None:
    """`previous` with the rows of `source` that it lacks; what it holds is never rewritten.

    Among those of one source and age, identical lines are matched first, wherever they are;
    only the rest are paired in order, as a change at the source. A row is not added when
    another source already has every figure it brings. None if a stored line cannot be read:
    nothing could be told apart then.
    """
    # The lines of this source not matched yet, by age; the figures of the others.
    stored: defaultdict[Any, list[Mapping[str, Any]]] = defaultdict(list)
    others: defaultdict[Any, set[str]] = defaultdict(set)
    try:
        for line in (previous or b"").decode("utf-8").split("\n"):
            if line.strip():
                row = json.loads(line)
                if row["source"] == source:
                    stored[row["age_days"]].append(row)
                else:
                    others[row["age_days"]] |= _figures(row)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None
    before = sum(map(len, stored.values()))
    unmatched = []
    for row in rows:
        lines = stored[row["age_days"]]
        wanted = _canonical(row)
        for position, kept in enumerate(lines):
            if _canonical({name: kept.get(name) for name in row}) == wanted:
                del lines[position]
                break
        else:
            unmatched.append(row)
    added: list[str] = []
    changed: list[float | None] = []
    measured: list[float | None] = []
    for row in unmatched:
        age = row["age_days"]
        theirs = others.get(age)
        if stored[age]:
            del stored[age][0]
            changed.append(age)
        elif theirs and _figures(row) <= theirs:
            measured.append(age)
        else:
            added.append(json.dumps(row, ensure_ascii=False) + "\n")
    removed = tuple(age for age, lines in stored.items() for _ in lines)
    content = previous or b""
    if added and content and not content.endswith(b"\n"):
        content += b"\n"
    found = AdoptedMeasurements(len(added), tuple(changed), removed, tuple(measured))
    return Appended(content + "".join(added).encode("utf-8"), found, before)


def _figures(row: Mapping[str, Any]) -> set[str]:
    """The figures that a line does have."""
    return {
        name
        for name, value in row.items()
        if name not in _NOT_FIGURES
        and isinstance(value, int | float)
        and not isinstance(value, bool)
    }


def _canonical(row: Mapping[str, Any]) -> str:
    return json.dumps(row, sort_keys=True)
