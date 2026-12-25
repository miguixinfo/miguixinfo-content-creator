"""What of a folder of clips is registered, and as what (E07-REQ-02.1 and 03)."""

import hashlib
import re
import unicodedata
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import accumulate
from typing import Any, Final, Literal

# The chapters of GoPro: `GHccnnnn` and `GXccnnnn` count from 01; of the old names, the first
# chapter is `GOPRnnnn` and those after it `GPccnnnn`. SP-7 checks them with a real recording.
_CHAPTER: Final = re.compile(r"(G[HX])(\d{2})(\d{4})\.MP4", re.IGNORECASE)
_OLD_FIRST: Final = re.compile(r"GOPR(\d{4})\.MP4", re.IGNORECASE)
_OLD_NEXT: Final = re.compile(r"GP(\d{2})(\d{4})\.MP4", re.IGNORECASE)
_OLD: Final = "GOPR"

# Left out by their name alone: a low-resolution copy is a video for whoever reads it.
_LEFT_OUT: Final = {
    "lrv": "low_res_copy",
    "thm": "thumbnail",
    "wav": "audio_sidecar",
    "jpg": "photo",
    "jpeg": "photo",
    "gpr": "photo",
    "dng": "photo",
    "png": "photo",
    "heic": "photo",
    "360": "video_360",
}

_BATCH: Final = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_BATCH_LENGTH: Final = 64


def excluded_reason(name: str, *, is_folder: bool) -> str | None:
    """Why a file or folder is not looked into, or None."""
    # iCloud leaves `.<name>.icloud` in place of what it has not downloaded.
    if name.lower().endswith(".icloud"):
        return "not_downloaded"
    if name.startswith("."):
        return "hidden"
    if is_folder:
        return None
    return _LEFT_OUT.get(name.rpartition(".")[2].lower()) if "." in name else None


def printable(text: str) -> str:
    """For a line that a person reads: a control, format or line separator character of a name
    is shown escaped, so that no name writes a line of its own or moves the cursor."""
    return "".join(
        char.encode("unicode_escape").decode("ascii")
        if unicodedata.category(char)[0] == "C" or unicodedata.category(char) in ("Zl", "Zp")
        else char
        for char in text
    )


def is_utf8(path: str) -> bool:
    """Whether the name on the disk was UTF-8: its other bytes arrive as lone surrogates."""
    return not any("\ud800" <= char <= "\udfff" for char in path)


def escaped_path(path: str) -> str:
    """A path that is not UTF-8, so that it can be written and read back byte by byte: `\\`
    is a backslash and `\\xNN` a byte of the name."""
    return "".join(
        "\\\\" if char == "\\"
        else char if is_utf8(char)
        else f"\\x{ord(char) - 0xDC00:02x}"
        for char in path
    )  # fmt: skip


def is_batch_id(value: str) -> bool:
    return len(value) <= _BATCH_LENGTH and _BATCH.fullmatch(value) is not None


def batch_name(folder: str) -> str:
    """The name of the folder in kebab-case."""
    plain = unicodedata.normalize("NFKD", folder).encode("ascii", "ignore").decode("ascii")
    name = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return name[:_BATCH_LENGTH].rstrip("-") or "batch"


def clip_sha256(hashes: Sequence[str]) -> str:
    """That of its file, or of the hashes of its files, one per line and in order."""
    if len(hashes) == 1:
        return hashes[0]
    return hashlib.sha256("\n".join(hashes).encode("ascii")).hexdigest()


def name_key(path: str) -> str:
    """The same for two names that one disk of a Mac would take as one."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", path).casefold())


def numbered(path: str, number: int) -> str:
    """The `number`th place for a copy of `path`: `a/b.MP4`, then `a/b~2.MP4`."""
    if number == 1:
        return path
    folder, slash, name = path.rpartition("/")
    stem, dot, extension = name.rpartition(".")
    if not stem:
        stem, dot, extension = name, "", ""
    return f"{folder}{slash}{stem}~{number}{dot}{extension}"


@dataclass(frozen=True)
class Found:
    """A video of the folder; `path` is relative to it, with `/`."""

    path: str
    size_bytes: int
    duration_s: float
    # What two chapters of one recording share.
    technical: Hashable
    # What is only carried to the inventory.
    probe: Mapping[str, Any]
    recorded_at: str | None
    device: str | None
    has_location: bool | Literal["unknown"]
    completeness: Literal["complete", "truncated", "unverified"] = "unverified"


@dataclass(frozen=True)
class Clip:
    """One recording, or one continuous span of it: its files, in order."""

    files: tuple[Found, ...]
    chapter_missing: bool = False

    @property
    def starts_s(self) -> tuple[float, ...]:
        """Where each file begins inside the clip."""
        ends = accumulate((f.duration_s for f in self.files), initial=0.0)
        return tuple(round(start, 6) for start in ends)[:-1]

    @property
    def duration_s(self) -> float:
        return round(sum(f.duration_s for f in self.files), 6)

    @property
    def has_location(self) -> bool | Literal["unknown"]:
        said = [f.has_location for f in self.files]
        return True if True in said else "unknown" if "unknown" in said else False

    @property
    def completeness(self) -> Literal["complete", "truncated", "unverified"]:
        said = {f.completeness for f in self.files}
        if "truncated" in said:
            return "truncated"
        return "unverified" if "unverified" in said else "complete"

    @property
    def size_bytes(self) -> int:
        return sum(f.size_bytes for f in self.files)


def group_clips(files: Iterable[Found]) -> list[Clip]:
    """Joins the chapters of each recording (E07-REQ-03.1); sorted by their first file."""
    clips: list[Clip] = []
    recordings: dict[tuple[str, str, str], list[tuple[int, Found]]] = {}
    for found in sorted(files, key=lambda f: f.path):
        folder, _, name = found.path.rpartition("/")
        chapter = _chapter(name)
        if chapter is None:
            clips.append(Clip((found,)))
        else:
            family, number, position = chapter
            recordings.setdefault((folder, family, number), []).append((position, found))
    for (_, family, _), chapters in recordings.items():
        clips += _spans(family, sorted(chapters, key=lambda c: (c[0], c[1].path)))
    return sorted(clips, key=lambda clip: clip.files[0].path)


def _chapter(name: str) -> tuple[str, str, int] | None:
    """The family, the number of the recording and the position in it."""
    if (named := _CHAPTER.fullmatch(name)) and int(named[2]):
        return named[1].upper(), named[3], int(named[2])
    if first := _OLD_FIRST.fullmatch(name):
        return _OLD, first[1], 0
    if (after := _OLD_NEXT.fullmatch(name)) and int(after[1]):
        return _OLD, after[2], int(after[1])
    return None


def _spans(family: str, chapters: list[tuple[int, Found]]) -> list[Clip]:
    """Each run of consecutive chapters with the same technical data."""
    present = {position for position, _ in chapters}
    missing = not present.issuperset(range(0 if family == _OLD else 1, max(present) + 1))
    spans: list[list[Found]] = []
    previous: tuple[int, Found] | None = None
    for position, found in chapters:
        follows = previous is not None and position == previous[0] + 1
        if follows and previous is not None and found.technical == previous[1].technical:
            spans[-1].append(found)
        else:
            spans.append([found])
        previous = position, found
    return [Clip(tuple(span), missing) for span in spans]
