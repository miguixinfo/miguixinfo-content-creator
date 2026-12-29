"""What the local index keeps about a video, and the questions it answers (E02-REQ-11).

The index only saves reading again what has not changed: the manifests are the truth.
"""

import base64
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.workspace.domain.project import is_project_id
from mcc.workspace.domain.video import Aspect, LengthClass, VideoKind, VideoStatus

# Raise it when the tables, what a row holds or what makes a manifest valid changes.
INDEX_VERSION: Final = 2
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
# What is said of the last render of a video (E10-REQ-01.4).
_RENDER_FIELDS: Final = ("render_id", "kind", "version", "duration_s")
_RENDER_KINDS: Final = ("preview", "final")
# What a row of the index says of a video, besides its folder and accounts.
SUMMARY_KEYS: Final = frozenset(("video_id", "latest_render", *_VIDEO_FIELDS))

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
    return {
        "video_id": video["id"],
        **{name: video[name] for name in _VIDEO_FIELDS},
        "latest_render": _latest_render(video["renders"]),
    }


def _latest_render(renders: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The one with the highest version; None if there is none."""
    if not renders:
        return None
    latest = max(renders, key=lambda render: render["version"])
    return {name: latest[name] for name in _RENDER_FIELDS}


def _is_render(value: object) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict) or set(value) != set(_RENDER_FIELDS):
        return False
    return (
        isinstance(value["render_id"], str)
        and value["kind"] in _RENDER_KINDS
        and type(value["version"]) is int
        and type(value["duration_s"]) in (int, float)
    )


def is_summary(value: object) -> bool:
    """Whether it has what `video_summary` gives, each value of its type."""
    if not isinstance(value, dict) or set(value) != SUMMARY_KEYS:
        return False
    texts = ("video_id", "project_id", "slug", "title")
    closed = {
        "kind": VideoKind,
        "status": VideoStatus,
        "length_class": LengthClass,
        "aspect": Aspect,
    }
    return (
        all(isinstance(value[name], str) for name in texts)
        and all(value[name] in tuple(allowed) for name, allowed in closed.items())
        and type(value["reserve"]) is bool
        and type(value["revision"]) is int
        and _is_render(value["latest_render"])
    )


def is_store_id(value: str) -> bool:
    return re.fullmatch(STORE_ID_PATTERN, value) is not None


def _bound(key: str, query: Query) -> str:
    """Ties a cursor to the filters it was given for; the page size may change."""
    asked = [key, query.project_id, query.account_id, query.status]
    return hashlib.sha256(json.dumps(asked).encode("utf-8")).hexdigest()[:16]


def encode_cursor(key: Key, query: Query) -> str:
    text = "/".join(key)
    bound = f"{text}/{_bound(text, query)}"
    return base64.urlsafe_b64encode(bound.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str, query: Query) -> Key | None:
    """None if it is not one that `encode_cursor` gives for these filters."""
    try:
        text = base64.b64decode(cursor.encode("ascii"), altchars=b"-_", validate=True)
        project_id, folder, bound = text.decode("utf-8").split("/")
    except ValueError:
        return None
    date, _, slug = folder.partition("-")
    if not (is_project_id(project_id) and re.fullmatch(r"[0-9]{8}", date) and is_project_id(slug)):
        return None
    if bound != _bound(f"{project_id}/{folder}", query):
        return None
    return project_id, folder
