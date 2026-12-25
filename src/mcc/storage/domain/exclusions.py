"""What never takes part in a synchronization (E06-REQ-05).

Paths are relative to what is synchronized, a project or what every project shares, with `/`.
The same rules apply to both sides.
"""

import unicodedata
from enum import StrEnum
from fnmatch import fnmatchcase
from typing import Final

from mcc.shared.domain.secrets import REDACTED, looks_secret

# Its entries are paid voices, whose audio is text: nothing in them is a key.
VOICE_CACHE: Final = "shared/voice-cache/"
_SCANNED: Final = (".json", ".jsonl", ".yaml", ".md", ".js", ".txt")
_SCAN_LIMIT: Final = 8 * 1024 * 1024


class Reason(StrEnum):
    UNSAFE_PATH = "unsafe_path"
    SECRET_NAME = "secret_name"
    HIDDEN = "hidden"
    PARTIAL = "partial"
    TEMPORARY = "temporary"
    DATABASE = "database"
    CREDENTIALS_FILE = "credentials_file"
    PROXIES = "proxies"
    RAW = "raw"
    # These two are found by looking at the file, not at its name.
    LINK = "link"
    SECRET_CONTENT = "secret_content"


# Against each part of the path, in lower case: Drive and a Mac may change the case.
_NAMES: Final = (
    (".*", Reason.HIDDEN),
    ("*.partial", Reason.PARTIAL),
    ("*.tmp", Reason.TEMPORARY),
    ("*.sqlite*", Reason.DATABASE),
    ("rclone.conf", Reason.CREDENTIALS_FILE),
    ("*.pem", Reason.CREDENTIALS_FILE),
    ("*.key", Reason.CREDENTIALS_FILE),
    ("client_secret*.json", Reason.CREDENTIALS_FILE),
)


def path_exclusion(path: str, *, include_raw: bool) -> Reason | None:
    """Why that path is left out by its name alone; None if it takes part."""
    parts = path.split("/")
    # An absolute path, an empty one and a double slash all have an empty part.
    if any(part in ("", "..") for part in parts) or any(
        unicodedata.category(char) in ("Cc", "Cs") for char in path
    ):
        return Reason.UNSAFE_PATH
    if looks_secret(path):
        return Reason.SECRET_NAME
    lowered = path.lower()
    for part in lowered.split("/"):
        for pattern, reason in _NAMES:
            if fnmatchcase(part, pattern):
                return reason
    if f"{lowered}/".startswith("library/proxies/"):
        return Reason.PROXIES
    if not include_raw and f"{lowered}/".startswith("library/raw/"):
        return Reason.RAW
    return None


def scans_content(path: str, size_bytes: int) -> bool:
    """Whether the content of the file has to be read in search of a key."""
    return (
        path.lower().endswith(_SCANNED)
        and size_bytes <= _SCAN_LIMIT
        and not path.startswith(VOICE_CACHE)
    )


def holds_secret(content: bytes) -> bool:
    return looks_secret(content.decode("utf-8", "replace"))


def shown_path(path: str) -> str:
    """A path as it can be said back: a key in a name is not repeated."""
    return REDACTED if looks_secret(path) else path
