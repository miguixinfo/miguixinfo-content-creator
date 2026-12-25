"""`mcc media ingest` without `--execute`: what is there, how much it takes and what is left
out (E07-REQ-01.1). It reads the folder and writes nothing anywhere (INV-4, INV-13).

Neither the folder of the source nor the place where a clip was filmed is ever said.
"""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from mcc.editing.domain.intake import (
    Clip,
    Found,
    batch_name,
    group_clips,
    is_batch_id,
)
from mcc.media.api import ClipFacts, Track, VideoUnreadable
from mcc.shared.api import (
    INVALID_IDENTIFIER,
    LOCAL_ONLY,
    SOURCE_OVERLAPS_STORE,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import FootageSite

CHAPTER_MISSING = "CHAPTER_MISSING"
UNREADABLE = "unreadable"
NO_VIDEO = "no_video"


@dataclass(frozen=True)
class Candidate:
    """A file that may be a video. `descriptor` is open to read, only for this step."""

    path: str
    size_bytes: int
    descriptor: int


@dataclass(frozen=True)
class LeftOut:
    path: str
    reason: str


class SourceFolder(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def path(self) -> str: ...

    def walk(self) -> Iterator[Candidate | LeftOut]: ...


@dataclass(frozen=True)
class Planning:
    site: Callable[[str], FootageSite]
    # `SOURCE_FOLDER_INVALID` unless it is a folder that can be read.
    source: Callable[[str], AbstractContextManager[SourceFolder]]
    inspect: Callable[[int], ClipFacts]

    def plan(self, project_id: str, folder: str, batch: str | None) -> CommandResult:
        site = self.site(project_id)
        if site.local_only and site.cloud:
            raise CommandError(
                LOCAL_ONLY,
                "El material de este proyecto no sale de su máquina.",
                "Repite la orden en la máquina que tiene los clips (`MCC_HOST_ROLE=local`).",
            )
        if batch is not None and not is_batch_id(batch):
            raise CommandError(
                INVALID_IDENTIFIER,
                "El nombre de la tanda no está en kebab-case.",
                "Usa minúsculas, números y guiones, con 64 caracteres como mucho.",
                details={"field": "batch"},
            )
        with self.source(folder) as source:
            if site.overlaps_store(source.path):
                raise CommandError(
                    SOURCE_OVERLAPS_STORE,
                    "La carpeta de los clips se cruza con el almacén.",
                    "Indica una carpeta de fuera del almacén, que tampoco lo contenga.",
                )
            found: list[Found] = []
            skipped: list[LeftOut] = []
            for entry in source.walk():
                if isinstance(entry, LeftOut):
                    skipped.append(entry)
                    continue
                video = self._video(entry)
                if isinstance(video, Found):
                    found.append(video)
                else:
                    skipped.append(video)
            batch_id = batch or batch_name(source.name)
        return _report(batch_id, group_clips(found), sorted(skipped, key=lambda s: s.path))

    def _video(self, entry: Candidate) -> Found | LeftOut:
        """A clip that cannot be read is noted and the rest goes on (E07-REQ-02)."""
        try:
            facts = self.inspect(entry.descriptor)
        except VideoUnreadable:
            return LeftOut(entry.path, UNREADABLE)
        if not facts.has_picture or not facts.duration_s:
            return LeftOut(entry.path, NO_VIDEO)
        return Found(
            entry.path,
            entry.size_bytes,
            facts.duration_s,
            tuple(_shared(t) for t in facts.tracks if t.kind in ("video", "audio")),
            {"start_s": facts.start_s, "tracks": [asdict(t) for t in facts.tracks]},
            facts.recorded_at,
            facts.device,
            facts.has_location,
        )


def _shared(track: Track) -> tuple[object, ...]:
    """What the chapters of one recording have alike; not what varies, such as the length."""
    return (
        track.kind, track.codec, track.profile, track.width, track.height, track.pix_fmt,
        track.color_range, track.color_space, track.color_transfer, track.color_primaries,
        track.rate_nominal, track.rotation, track.channels, track.sample_rate,
    )  # fmt: skip


def _clip(clip: Clip) -> dict[str, Any]:
    first = clip.files[0]
    return {
        "files": [
            {
                "path": found.path,
                "size_bytes": found.size_bytes,
                "start_s": start,
                "duration_s": found.duration_s,
            }
            for found, start in zip(clip.files, clip.starts_s, strict=True)
        ],
        "size_bytes": clip.size_bytes,
        "duration_s": clip.duration_s,
        "recorded_at": first.recorded_at,
        "clock": None if first.recorded_at is None else "claimed",
        "device": first.device,
        "has_location": any(f.has_location for f in clip.files),
        "probe": dict(first.probe),
        "warnings": [CHAPTER_MISSING] if clip.chapter_missing else [],
    }


def _report(batch_id: str, clips: list[Clip], skipped: list[LeftOut]) -> CommandResult:
    total = sum(clip.size_bytes for clip in clips)
    data = {
        "batch_id": batch_id,
        "changed": False,
        "clips": [_clip(clip) for clip in clips],
        "skipped": [asdict(entry) for entry in skipped],
        "total_bytes": total,
    }
    warnings = tuple(
        WarningInfo(
            CHAPTER_MISSING,
            f"Falta algún capítulo de la grabación de «{clip.files[0].path}»: "
            "cada tramo continuo cuenta como un clip.",
        )
        for clip in clips
        if clip.chapter_missing
    )
    lines = [f"Tanda {batch_id}: {len(clips)} clips, {total} bytes. No se ha escrito nada."]
    lines += [
        f"  {' + '.join(f.path for f in clip.files)} ({clip.duration_s} s, {clip.size_bytes} bytes)"
        for clip in clips
    ]
    lines += [f"  fuera: {entry.path} ({entry.reason})" for entry in skipped]
    return CommandResult(data=data, warnings=warnings, text="\n".join(lines))
