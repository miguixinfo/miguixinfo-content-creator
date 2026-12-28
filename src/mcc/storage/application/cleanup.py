"""`mcc sync cleanup` (E06-REQ-10): which published videos could leave the cloud.

Nothing here writes, on either side (E06-REQ-10.1). The two sides are looked at and compared
as `status` does; this only reads what that found.
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from mcc.shared.api import (
    REDACTED,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
    printable,
    shown,
)
from mcc.storage.application.book import MANIFEST, freezes, video_key
from mcc.storage.application.pull import own_log, unexpected
from mcc.storage.application.status import Looked
from mcc.storage.domain.cleanup import (
    Publication,
    Render,
    Sides,
    Verdict,
    Video,
    Why,
    is_published,
    judge,
)
from mcc.storage.domain.compare import Change, Difference
from mcc.storage.domain.exclusions import Reason, holds_secret, path_key, shown_path

# Raises unless the content is a valid publication document.
PublicationCheck = Callable[[str, bytes], object]
_PENDING = (Change.PUSH, Change.PULL, Change.DELETED_LOCAL, Change.DELETED_REMOTE)


@dataclass(frozen=True)
class SourcePublication:
    file_stem: str
    path: str
    content: bytes


@dataclass(frozen=True)
class SourceVideo:
    video_id: str
    folder: str
    title: str
    status: str
    renders: tuple[Render, ...]
    publications: tuple[SourcePublication, ...]
    # The SHA-256 of the `video.json` that was read.
    manifest_sha256: str
    unreadable: bool
    shared_id: bool


@dataclass(frozen=True)
class Source:
    """What was read of the project to judge it."""

    videos: tuple[SourceVideo, ...]
    # The SHA-256 of the `project.yaml` that was read.
    project_sha256: str


def videos_of(
    sources: Iterable[SourceVideo], check: PublicationCheck
) -> tuple[list[Video], list[WarningInfo]]:
    """The publications, read as data of their contract: what is not valid proves nothing."""
    videos, notes = [], []
    for source in sources:
        publications = []
        for file in source.publications:
            try:
                check(file.path, file.content)
            except CommandError as error:
                notes.append(note(error.code, error.message))
                publications.append(Publication(file.file_stem, None))
                continue
            publications.append(_publication(source, file, json.loads(file.content)))
        videos.append(
            Video(
                source.video_id,
                source.folder,
                source.title,
                source.status,
                source.renders,
                tuple(publications),
                source.unreadable,
                source.shared_id,
            )
        )
    return videos, notes


def note(code: str, message: str) -> WarningInfo:
    """A warning that repeats no key that a name or a path may hold (INV-2)."""
    if looks_secret(message):
        message = "Hay un archivo que no sirve y cuyo nombre no se repite: tiene forma de clave."
    return WarningInfo(code, message)


def _publication(
    video: SourceVideo, file: SourcePublication, document: dict[str, Any]
) -> Publication:
    # One that is of another video or account says nothing about this one.
    if (document["video_id"], document["account_id"]) != (video.video_id, file.file_stem):
        return Publication(file.file_stem, None)
    return Publication(
        file.file_stem,
        document["status"],
        document["published_at"],
        document.get("time_unknown", False),
        document["post_id"],
        document["sha256"],
    )


def recommend(
    source: Source,
    check: PublicationCheck,
    looked: Looked,
    *,
    host_id: str | None,
    now: datetime,
    after_days: int,
) -> tuple[list[Verdict], list[WarningInfo]]:
    """The published videos of the project, the recommended and the rest, and what to warn."""
    videos, notes = videos_of(source.videos, check)
    project, by_video = _findings(looked, host_id)
    # The term and the permissions were read from a `project.yaml` that has to be both sides'.
    if not _as_read(looked, MANIFEST, source.project_sha256):
        project.add(Why.PROJECT_CONFLICT)
    verdicts = []
    for read, video in zip(source.videos, videos, strict=True):
        if not is_published(video):
            continue
        found = project | by_video.get(path_key(f"videos/{video.folder}"), set())
        sides = Sides(
            looked.local, looked.remote, frozenset(found | _doubts(read, looked)), looked.cleaned
        )
        verdicts.append(judge(video, sides, now=now, after_days=after_days))
    return verdicts, notes + _only_in_the_cloud(looked)


def _as_read(looked: Looked, path: str, sha256: str) -> bool:
    """Whether what was read is what both sides had when they were compared."""
    states = looked.local.get(path), looked.remote.get(path)
    return all(state is not None and state.sha256 == sha256 for state in states)


def _doubts(video: SourceVideo, looked: Looked) -> set[Why]:
    """Whether what was read of a video is all, and the same, that was compared."""
    found: set[Why] = set()
    folder = f"videos/{video.folder}"
    read = {f"{folder}/video.json": video.manifest_sha256}
    publications = {p.path: hashlib.sha256(p.content).hexdigest() for p in video.publications}
    # Something may have been copied between the reading and the comparison.
    if not all(_as_read(looked, path, sha256) for path, sha256 in (read | publications).items()):
        found.add(Why.PENDING_SYNC)
    above = path_key(f"{folder}/publications/")
    there = {path for path in looked.local if path_key(path).startswith(above)}
    if there != publications.keys():
        found.add(Why.NO_EVIDENCE)
    key = path_key(folder)
    for excluded in looked.comparison.excluded:
        # What is left out was not compared. A hidden path may be of any video.
        out = path_key(excluded.path)
        if (
            excluded.path == REDACTED
            or f"{out}/".startswith(f"{key}/")
            or key.startswith(f"{out}/")
        ):
            found.add(Why.PENDING_SYNC)
    return found


def _only_in_the_cloud(looked: Looked) -> list[WarningInfo]:
    here = {video_key(path) for path in looked.local}
    there = {video_key(path): "/".join(path.split("/")[:2]) for path in looked.remote}
    missing = sorted(name for key, name in there.items() if key is not None and key not in here)
    if not missing:
        return []
    names = ", ".join(printable(shown_path(name)) for name in missing[:5])
    return [
        WarningInfo(
            "VIDEO_ONLY_IN_CLOUD",
            f"Hay {len(missing)} carpetas de vídeo que solo están en la nube ({names}): no se "
            "miran. Tráelas con `mcc sync pull`.",
        )
    ]


def _findings(looked: Looked, host_id: str | None) -> tuple[set[Why], dict[str, set[Why]]]:
    """What the comparison says about the whole project, and about each video folder. The
    conflicts are those that `push` or `pull` would find."""
    project: set[Why] = set()
    videos: dict[str, set[Why]] = {}
    conflicting = [e.path for e in looked.comparison.excluded if e.reason is Reason.CONFLICT_COPY]
    for difference in looked.comparison.differences:
        paths = (difference.path, *difference.spellings)
        if difference.change is Change.REMOTE_DUPLICATE:
            project.add(Why.CLOUD_DUPLICATE)
            continue
        if _conflicts(difference, host_id):
            conflicting += paths
            why = Why.CONFLICT
        elif difference.change in _PENDING:
            why = Why.PENDING_SYNC
        else:
            continue
        for path in paths:
            if folder := video_key(path):
                videos.setdefault(folder, set()).add(why)
    if freezes(conflicting):
        project.add(Why.PROJECT_CONFLICT)
    return project, videos


def _conflicts(difference: Difference, host_id: str | None) -> bool:
    if difference.change is Change.CONFLICT:
        return True
    # What `pull` would refuse to bring.
    return difference.change is Change.PULL and (
        unexpected(difference.path)
        or (difference.local is not None and own_log(difference.path, host_id))
    )


def report(
    project_id: str, verdicts: list[Verdict], after_days: int, offset: int, limit: int
) -> CommandResult:
    """One page of the recommended ones and then the rest; the total is of all of them."""
    recommended = [v for v in verdicts if not v.reasons]
    ordered = recommended + [v for v in verdicts if v.reasons]
    page = ordered[offset : offset + limit]
    total = sum(file.size_bytes for v in recommended for file in v.files)
    end = offset + limit
    data = {
        "configured": True,
        "after_days": after_days,
        "summary": {"videos": len(recommended), "bytes": total},
        "recommended": [_recommended(v) for v in page if not v.reasons],
        "not_recommended": [_refused(v) for v in page if v.reasons],
        "next_cursor": str(end) if end < len(ordered) else None,
    }
    lines = [
        f"«{project_id}»: {len(recommended)} vídeos para quitar de la nube, {total} bytes "
        f"(publicados hace {after_days} días o más). No se ha cambiado nada."
    ]
    for verdict in page:
        name = printable(_title(verdict.video))
        if verdict.reasons:
            lines.append(f"  no: {name} ({', '.join(verdict.reasons)})")
        else:
            size = sum(file.size_bytes for file in verdict.files)
            lines.append(f"  sí: {name}, {size} bytes, publicado {verdict.published_at}")
    if data["next_cursor"]:
        lines.append(f"Hay más: `--cursor {data['next_cursor']}`.")
    return CommandResult(data=data, text="\n".join(lines))


def _title(video: Video) -> str:
    """Free text: a key in it is not repeated (INV-2). The slug of the folder is not one."""
    path = f"videos/{video.folder}/video.json"
    return REDACTED if holds_secret(video.title.encode("utf-8", "replace"), path) else video.title


def _common(verdict: Verdict) -> dict[str, Any]:
    return {
        "video_id": verdict.video.video_id,
        "title": _title(verdict.video),
        "accounts": [shown(account) for account in verdict.accounts],
        "published_at": verdict.published_at,
    }


def _recommended(verdict: Verdict) -> dict[str, Any]:
    return _common(verdict) | {
        "files": [{"path": shown_path(f.path), "size_bytes": f.size_bytes} for f in verdict.files],
        "bytes": sum(f.size_bytes for f in verdict.files),
        "reason": f"Publicado hace {verdict.days} días y la copia de la nube es idéntica "
        "a la local.",
    }


def _refused(verdict: Verdict) -> dict[str, Any]:
    return _common(verdict) | {"reasons": [reason.value for reason in verdict.reasons]}
