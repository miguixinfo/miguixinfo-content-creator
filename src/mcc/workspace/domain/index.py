"""What the local index keeps about a video, and the questions it answers (E02-REQ-11).

The index only saves reading again what has not changed: the manifests are the truth.
"""

import base64
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from mcc.workspace.domain.project import is_project_id

# Raise it when the tables, what a row holds or what makes a manifest valid changes.
INDEX_VERSION: Final = 1
DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 500
# It becomes part of the name of the index file.
STORE_ID_PATTERN: Final = r"[A-Za-z0-9_-]{1,64}"
_VIDEO_FIELDS: Final = (
    "project_id",
    "slug",
    "title",
    "kind",
    "status",
    "length_class",
    "aspect",
    "reserve",
    "revision",
)
# What a row of the index says of a video, besides its folder and accounts.
SUMMARY_KEYS: Final = frozenset(("video_id", *_VIDEO_FIELDS))

# The project and the folder of a video.
Key = tuple[str, str]


@dataclass(frozen=True)
class Entry:
    project_id: str
    folder: str
    # What the file looked like before it was read; empty if that cannot be trusted yet.
    stamp: str
    summary: Mapping[str, Any]
    accounts: tuple[str, ...] = ()

    @property
    def key(self) -> Key:
        return self.project_id, self.folder


@dataclass(frozen=True)
class Query:
    """Every filter given must hold. `after` is the last video of the previous page."""

    project_id: str | None = None
    account_id: str | None = None
    status: str | None = None
    after: Key | None = None
    limit: int = DEFAULT_LIMIT


def video_summary(video: Mapping[str, Any]) -> dict[str, Any]:
    return {"video_id": video["id"], **{name: video[name] for name in _VIDEO_FIELDS}}


def is_store_id(value: str) -> bool:
    return re.fullmatch(STORE_ID_PATTERN, value) is not None


def encode_cursor(key: Key) -> str:
    return base64.urlsafe_b64encode("/".join(key).encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> Key | None:
    """None if it is not one that `encode_cursor` gives."""
    try:
        text = base64.b64decode(cursor.encode("ascii"), altchars=b"-_", validate=True)
        project_id, folder = text.decode("utf-8").split("/")
    except ValueError:
        return None
    date, _, slug = folder.partition("-")
    if not (is_project_id(project_id) and re.fullmatch(r"[0-9]{8}", date) and is_project_id(slug)):
        return None
    return project_id, folder
