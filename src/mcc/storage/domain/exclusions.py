"""What never takes part in a synchronization (E06-REQ-05).

Paths are relative to what is synchronized, a project or what every project shares, with `/`.
The same rules apply to both sides.
"""

import re
import unicodedata
from enum import StrEnum
from fnmatch import fnmatchcase
from typing import Final

from mcc.shared.domain.secrets import REDACTED, looks_secret

# Its entries are paid voices, whose audio is text: nothing in them is a key.
VOICE_CACHE: Final = "shared/voice-cache/"
_SCANNED: Final = (".json", ".jsonl", ".yaml", ".yml", ".md", ".js", ".txt")
# A text is searched a window at a time, whatever its size. What two windows share is far
# longer than any key.
_WINDOW: Final = 1024 * 1024
_OVERLAP: Final = 64 * 1024
# `<yyyymmdd>-<slug>`, as `mcc` names the folder of a video: lower case words and hyphens.
_VIDEO_FOLDER: Final = re.compile(r"[0-9]{8}-([a-z0-9]+(?:-[a-z0-9]+)*)")
_SLUG_LENGTH: Final = 64
# What Drive or an operating system adds to the name of a second copy.
_COPY: Final = re.compile(r".* \([0-9]+\)\.[^./]+")


class Reason(StrEnum):
    UNSAFE_PATH = "unsafe_path"
    SECRET_NAME = "secret_name"
    HIDDEN = "hidden"
    PARTIAL = "partial"
    TEMPORARY = "temporary"
    DATABASE = "database"
    CREDENTIALS_FILE = "credentials_file"
    PROXIES = "proxies"
    SYSTEM_FILE = "system_file"
    # A second copy of a log. It is not copied, and it has to be looked at.
    CONFLICT_COPY = "conflict_copy"
    RAW = "raw"
    # These three are found by looking at the file, not at its name.
    LINK = "link"
    # A pipe, a socket or a device: it is never opened.
    SPECIAL = "special_file"
    SECRET_CONTENT = "secret_content"


# Against each part of the path, folded: Drive and a Mac may change the case.
_NAMES: Final = (
    ("thumbs.db", Reason.SYSTEM_FILE),
    ("desktop.ini", Reason.SYSTEM_FILE),
    (".ds_store", Reason.SYSTEM_FILE),
    ("._*", Reason.SYSTEM_FILE),
    (".*", Reason.HIDDEN),
    ("*.partial", Reason.PARTIAL),
    ("*.tmp", Reason.TEMPORARY),
    ("*.sqlite*", Reason.DATABASE),
    ("rclone.conf", Reason.CREDENTIALS_FILE),
    ("*.pem", Reason.CREDENTIALS_FILE),
    ("*.p12", Reason.CREDENTIALS_FILE),
    ("id_rsa*", Reason.CREDENTIALS_FILE),
    ("*.key", Reason.CREDENTIALS_FILE),
    ("client_secret*.json", Reason.CREDENTIALS_FILE),
)


def path_key(path: str) -> str:
    """What makes two names one file on a Mac: neither case nor the form of an accent."""
    folded = unicodedata.normalize("NFC", path).casefold()
    return unicodedata.normalize("NFC", folded)


def _video_slug(path: str) -> str | None:
    """The slug of the video folder that the path is inside of, if any."""
    parts = path.split("/")
    if len(parts) < 3 or parts[0] != "videos":
        return None
    found = _VIDEO_FOLDER.fullmatch(parts[1])
    return found[1] if found and len(found[1]) <= _SLUG_LENGTH else None


def _names_a_key(path: str) -> bool:
    """A video may be called `hf-escenas-noruega`: its folder is a title, not a key."""
    if _video_slug(path) is not None:
        parts = path.split("/")
        path = "/".join([parts[0], "_", *parts[2:]])
    return looks_secret(path)


def path_exclusion(path: str, *, include_raw: bool) -> Reason | None:
    """Why that path is left out by its name alone; None if it takes part."""
    parts = path.split("/")
    # An absolute path, an empty one and a double slash all have an empty part.
    if any(part in ("", "..") for part in parts) or any(
        unicodedata.category(char) in ("Cc", "Cs") for char in path
    ):
        return Reason.UNSAFE_PATH
    if _names_a_key(path):
        return Reason.SECRET_NAME
    folded = path_key(path)
    for part in folded.split("/"):
        for pattern, reason in _NAMES:
            if fnmatchcase(part, pattern):
                return reason
    if folded.startswith(("spend/", "events/")) and _COPY.fullmatch(folded.rsplit("/", 1)[-1]):
        return Reason.CONFLICT_COPY
    if f"{folded}/".startswith("library/proxies/"):
        return Reason.PROXIES
    if not include_raw and f"{folded}/".startswith("library/raw/"):
        return Reason.RAW
    return None


def scans_content(path: str) -> bool:
    """Whether the content of the file has to be read in search of a key."""
    return path.lower().endswith(_SCANNED) and not path.startswith(VOICE_CACHE)


class SecretScan:
    """`holds_secret` over a content that arrives in pieces."""

    def __init__(self, path: str = "") -> None:
        self._path = path
        self._window = bytearray()
        self._found = False

    def feed(self, chunk: bytes) -> None:
        self._window += chunk
        if len(self._window) < _WINDOW:
            return
        self._found = self._found or holds_secret(bytes(self._window), self._path)
        tail = bytes(self._window[-_OVERLAP:])
        # From a space, if there is one, so that no word is read from its middle.
        space = re.search(rb"\s", tail[: _OVERLAP // 2])
        self._window = bytearray(tail[space.start() :] if space else tail)

    def found(self) -> bool:
        return self._found or holds_secret(bytes(self._window), self._path)


def holds_secret(content: bytes, path: str = "") -> bool:
    """Whether there is a key in the content of the file at `path`."""
    text = content.decode("utf-8", "replace")
    # A video's own manifests name its slug.
    if slug := _video_slug(path):
        text = re.sub(rf"(?<![A-Za-z0-9_])(?:[0-9]{{8}}-)?{slug}(?![A-Za-z0-9_-])", "_", text)
    return looks_secret(text)


def shown_path(path: str) -> str:
    """A path as it can be said back: a key in a name is not repeated."""
    return REDACTED if _names_a_key(path) else path
