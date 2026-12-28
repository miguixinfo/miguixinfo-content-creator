"""Which published videos may be recommended to leave the cloud (E06-REQ-10).

Only rules: what the files and the publications say arrives already read, and the moment of
asking is given. Where there is a doubt, the video is not recommended.
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from mcc.storage.domain.compare import FileState

_PUBLISHED: Final = ("published", "measured")
_KEPT_STATUSES: Final = ("approved", "archived")
# The videos of `renders/`; their `vNNN.json` stay in the cloud.
_VIDEO_SUFFIXES: Final = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
# The version that the name of a render tells.
_VERSIONED: Final = re.compile(r"v([0-9]{3,9})(?:-proxy)?\.[^.]+", re.IGNORECASE)


class Why(StrEnum):
    """Why a published video is not recommended, in the order in which they are listed."""

    NOT_PUBLISHED = "not_published"
    TOO_RECENT = "too_recent"
    NO_DATE = "no_date"
    NOT_IDENTICAL = "not_identical"
    CLOUD_ONLY = "cloud_only"
    PENDING_SYNC = "pending_sync"
    CONFLICT = "conflict"
    PROJECT_CONFLICT = "project_conflict"
    NEWER_RENDER = "newer_render"
    NOT_APPROVED = "not_approved"
    NO_EVIDENCE = "no_evidence"
    CLOUD_DUPLICATE = "cloud_duplicate"
    CLOUD_CLEANED = "cloud_cleaned"


@dataclass(frozen=True)
class Publication:
    account_id: str
    # None if the file is not a valid publication of this video and account.
    status: str | None
    published_at: str | None = None
    # Only the day of `published_at` is known.
    time_unknown: bool = False
    post_id: str | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class Render:
    kind: str
    version: int
    # Relative to the folder of the video.
    path: str
    sha256: str


@dataclass(frozen=True)
class Video:
    video_id: str
    folder: str
    title: str
    status: str
    renders: tuple[Render, ...]
    publications: tuple[Publication, ...]
    # Some publication could not be read: it may be published, or about to be.
    unreadable: bool = False
    # Another folder holds a video with the same identifier.
    shared_id: bool = False


@dataclass(frozen=True)
class Sides:
    """Both sides of the project by path, and what the comparison found about one video."""

    local: Mapping[str, FileState]
    remote: Mapping[str, FileState]
    # What holds for this video, or for the whole project.
    found: frozenset[Why]
    # What a mark says was already taken out of the cloud, with the hash it had.
    cleaned: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Freed:
    path: str
    size_bytes: int


@dataclass(frozen=True)
class Verdict:
    video: Video
    accounts: tuple[str, ...]
    # The most recent `published_at`, as it is written; None if there is none.
    published_at: str | None
    # Whole days since then.
    days: int | None
    # Empty: it is recommended.
    reasons: tuple[Why, ...]
    files: tuple[Freed, ...]


def is_removable(path: str) -> bool:
    """Whether a path of the project is a video of `videos/<video>/renders/`: nothing else
    may ever be taken out of the cloud."""
    parts = path.split("/")
    return (
        len(parts) == 4
        and (parts[0], parts[2]) == ("videos", "renders")
        and all(part not in ("", ".", "..") for part in parts)
        and is_video_file(parts[3])
    )


def plan_id_of(
    project_id: str,
    remote: str,
    videos: Iterable[str],
    files: Iterable[tuple[str, str, int]],
) -> str:
    """One name for the exact list: the project, its cloud, the videos asked for and the path,
    hash and size of each file. Whatever changes of that, it is another one."""
    whole = json.dumps([project_id, remote, sorted(set(videos)), sorted(files)])
    return "plan_" + hashlib.sha256(whole.encode()).hexdigest()[:32]


def is_published(video: Video) -> bool:
    """Whether it has, or may have, a publication that reached its network."""
    return video.unreadable or any(
        p.status is None or p.status in _PUBLISHED for p in video.publications
    )


def judge(video: Video, sides: Sides, *, now: datetime, after_days: int) -> Verdict:
    why = set(sides.found)
    prefix = f"videos/{video.folder}/"
    found = sorted(
        path
        for path in sides.local.keys() | sides.remote.keys()
        if _is_render(path, f"{prefix}renders/")
    )
    # Only what `video.json` knows may leave: the renders and the proxy of each version.
    known = {prefix + render.path for render in video.renders}
    known |= {f"{prefix}renders/v{render.version:03}-proxy.mp4" for render in video.renders}
    # What is already out of the cloud is not judged again, nor freed twice.
    gone = [path for path in sides.cleaned if _is_render(path, f"{prefix}renders/")]
    found = [path for path in found if path not in sides.cleaned]
    if gone and not any(path in sides.remote for path in found):
        why.add(Why.CLOUD_CLEANED)
    files = [path for path in found if path in known]
    newest = max((render.version for render in video.renders), default=0)
    for path in found:
        if path not in known:
            named = _VERSIONED.fullmatch(path.rpartition("/")[2])
            why.add(Why.NEWER_RENDER if named and int(named[1]) > newest else Why.PENDING_SYNC)
        here, there = sides.local.get(path), sides.remote.get(path)
        if here is None:
            why.add(Why.CLOUD_ONLY)
        elif there is None:
            why.add(Why.PENDING_SYNC)
        elif here != there:
            why.add(Why.NOT_IDENTICAL)
    # The final renders that would leave the cloud and are what `video.json` says.
    proven = {
        render.sha256
        for render in video.renders
        if render.kind == "final"
        and (
            # It was there when it was taken out.
            sides.cleaned.get(prefix + render.path) == render.sha256
            or (
                prefix + render.path in files
                and _has(sides.local, prefix + render.path, render.sha256)
                and _has(sides.remote, prefix + render.path, render.sha256)
            )
        )
    }
    latest: tuple[timedelta, str] | None = None
    if video.unreadable or video.shared_id:
        why.add(Why.NO_EVIDENCE)
    for publication in video.publications:
        if publication.status is None:
            why.add(Why.NO_EVIDENCE)
            continue
        if publication.status not in _PUBLISHED:
            why.add(Why.NOT_PUBLISHED)
            continue
        if not (publication.post_id or "").strip() or publication.sha256 not in proven:
            why.add(Why.NO_EVIDENCE)
        if publication.published_at is None:
            why.add(Why.NO_DATE)
            continue
        age = _age(publication.published_at, publication.time_unknown, now)
        if latest is None or age < latest[0]:
            latest = age, publication.published_at
    days = None if latest is None else latest[0] // timedelta(days=1)
    if days is not None and days < after_days:
        why.add(Why.TOO_RECENT)
    if video.status not in _KEPT_STATUSES:
        why.add(Why.NOT_APPROVED)
    if _has_newer_render(video):
        why.add(Why.NEWER_RENDER)
    reasons = tuple(reason for reason in Why if reason in why)
    freed = () if reasons else tuple(Freed(path, sides.local[path].size_bytes) for path in files)
    accounts = tuple(sorted({p.account_id for p in video.publications}))
    return Verdict(video, accounts, None if latest is None else latest[1], days, reasons, freed)


def _is_render(path: str, folder: str) -> bool:
    name = path.removeprefix(folder)
    return path.startswith(folder) and "/" not in name and is_video_file(name)


def is_video_file(name: str) -> bool:
    return name.casefold().endswith(_VIDEO_SUFFIXES)


def _has(side: Mapping[str, FileState], path: str, sha256: str) -> bool:
    state = side.get(path)
    return state is not None and state.sha256 == sha256


def _age(published_at: str, time_unknown: bool, now: datetime) -> timedelta:
    moment = datetime.fromisoformat(published_at)
    if not time_unknown:
        return now - moment
    # From the end of that day, without building a date that may not exist.
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return now - start - timedelta(days=1)


def _has_newer_render(video: Video) -> bool:
    """A final render, other than what was published, with a later version than any of the
    published ones (E06-REQ-10.12)."""
    sent = {p.sha256 for p in video.publications if p.status in _PUBLISHED}
    finals = [render for render in video.renders if render.kind == "final"]
    published = min((r.version for r in finals if r.sha256 in sent), default=None)
    return published is not None and any(
        r.version > published and r.sha256 not in sent for r in finals
    )
