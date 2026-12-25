"""Small clips made with ffmpeg on the spot, and the proof that a source folder was not touched.

Shared by the stories of E07: no real clip is ever in git.
"""

import hashlib
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from tests.support.video_files import ffmpeg

# Flags with which a descriptor could change what it opens.
_WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def clip(
    target: Path,
    *,
    seconds: float = 1,
    size: str = "320x180",
    fps: int = 30,
    audios: int = 1,
    location: str | None = None,
) -> Path:
    """A tiny H.264 clip in an MP4, whatever the name of `target` says."""
    target.parent.mkdir(parents=True, exist_ok=True)
    sources = ["-f", "lavfi", "-i", f"testsrc=s={size}:r={fps}:d={seconds}"]
    maps = ["-map", "0:v"]
    for number in range(1, audios + 1):
        sources += ["-f", "lavfi", "-i", f"sine=f={220 * number}:d={seconds}"]
        maps += ["-map", f"{number}:a"]
    tags = [] if location is None else ["-metadata", f"location={location}"]
    ffmpeg(
        *sources, *maps, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-metadata", "creation_time=2026-05-04T10:11:12Z", *tags,
        "-f", "mp4", str(target),
    )  # fmt: skip
    return target


def fingerprint(folder: Path) -> dict[str, tuple[Any, ...]]:
    """Listing, content, mode, dates and file number of everything; links are not followed.

    The access time is left out: reading may move it.
    """
    found = {}
    for path in [folder, *sorted(folder.rglob("*"))]:
        status = path.lstat()
        content = ""
        if stat.S_ISREG(status.st_mode):
            content = hashlib.sha256(path.read_bytes()).hexdigest()
        elif stat.S_ISLNK(status.st_mode):
            content = str(path.readlink())
        found[path.relative_to(folder).as_posix()] = (
            status.st_mode,
            status.st_ino,
            status.st_size,
            status.st_mtime_ns,
            status.st_ctime_ns,
            content,
        )
    return found


@contextmanager
def untouched(source: Path) -> Iterator[None]:
    """INV-4: the folder is the same afterwards, however it ends."""
    before = fingerprint(source)
    try:
        yield
    finally:
        assert fingerprint(source) == before


def spy_on_opens(monkeypatch: pytest.MonkeyPatch, source: Path) -> list[tuple[str, int]]:
    """Every `os.open` of something inside `source`, by descriptor of its folder or by path."""
    seen: list[tuple[str, int]] = []
    real = os.open
    root = str(source.resolve())

    def opened(path: Any, flags: int, mode: int = 0o777, *, dir_fd: int | None = None) -> int:
        if dir_fd is not None or str(path).startswith(root):
            seen.append((str(path), flags))
        return real(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", opened)
    return seen


def only_reads(opens: list[tuple[str, int]]) -> bool:
    return all(not flags & _WRITING and flags & os.O_NOFOLLOW for _, flags in opens)
