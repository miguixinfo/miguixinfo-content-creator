"""What another system says about one publication, and what that may change here (story 5.7).

A send, or a doubt about one, is a fact about the outside world: it is added and never taken
back (INV-7). What is pending follows the source only while `mcc` has not changed it.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from mcc.publishing.domain.publication import SCHEMA_VERSION, Status, may_have_gone_out

# What the source says: it went out, it may have, it is pending, or it says nothing.
PUBLISHED: Final = "published"
SENDING: Final = "sending"
SCHEDULED: Final = "scheduled"
DRAFT: Final = "draft"
ABSENT: Final = "absent"
# Where an imported doubtful send was made: no machine of `mcc`.
LEGACY_HOST: Final = "legacy"
# What `mcc` may change of a pending publication.
_CONTENT: Final = (
    "status",
    "render_id",
    "sha256",
    "caption",
    "title",
    "privacy",
    "ai_label",
    "cover_at_s",
    "scheduled_at",
    "experiment",
    "source",
)


@dataclass(frozen=True)
class Legacy:
    """One video in one account, as the source has it. `state` is one of the above."""

    state: str
    render_id: str | None = None
    sha256: str | None = None
    caption: str | None = None
    scheduled_at: str | None = None
    post_id: str | None = None
    url: str | None = None
    published_at: str | None = None
    time_unknown: bool = False
    remote_handle: str | None = None
    # When a doubtful send was made, or first seen.
    seen_at: str | None = None


@dataclass(frozen=True)
class Adopted:
    """`outcome`: `created`, `updated`, `unchanged`, `kept_changed` (`mcc` changed a pending
    one), `kept_sent` (the source takes back a send) or `absent` (nothing on either side)."""

    outcome: str
    status: str | None
    publication_id: str | None
    changed: bool = False
    synced: bool = True
    history_recorded: bool = True
    # A send that names its file, or that Miguel confirmed without it.
    identified: bool = True


def merge(
    existing: Mapping[str, Any] | None,
    seed: Legacy,
    *,
    publication_id: str,
    video_id: str,
    account_id: str,
) -> tuple[str, dict[str, Any] | None]:
    """The outcome and the document that should be stored (None: none at all)."""
    if existing is None:
        if seed.state == ABSENT:
            return "absent", None
        empty: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "publication_id": publication_id,
            "video_id": video_id,
            "account_id": account_id,
            "status": Status.DRAFT.value,
            "render_id": None,
            "sha256": None,
            "caption": None,
            "title": None,
            "privacy": None,
            "ai_label": True,
            "cover_at_s": None,
            "scheduled_at": None,
            "experiment": None,
            "source": None,
            "attempts": [],
            "post_id": None,
            "url": None,
            "published_at": None,
            "imported": False,
        }
        if seed.state in (PUBLISHED, SENDING):
            return "created", _sent(empty, seed)
        return "created", _pending(empty, seed)
    document = dict(existing)
    if may_have_gone_out(existing):
        return _after_send(document, seed)
    if seed.state in (PUBLISHED, SENDING):
        return "updated", _sent(document, seed)
    if seed.state == ABSENT:
        if document["status"] != Status.SCHEDULED:
            return "unchanged", document
        # Taken out of the queue by hand: it must not go out from here either.
        wanted = document | {"status": Status.DRAFT.value, "scheduled_at": None}
        wanted["experiment"] = None
    else:
        wanted = _pending(document, seed)
    if _content(wanted) == _content(document):
        return "unchanged", document
    if document.get("legacy_digest") != digest(document):
        return "kept_changed", document
    return "updated", wanted | {"legacy_digest": digest(wanted)}


def digest(document: Mapping[str, Any]) -> str:
    content = json.dumps(_content(document), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _content(document: Mapping[str, Any]) -> list[Any]:
    return [document[name] for name in _CONTENT]


def _pending(base: Mapping[str, Any], seed: Legacy) -> dict[str, Any]:
    scheduled = seed.state == SCHEDULED
    document = dict(base) | {
        "status": (Status.SCHEDULED if scheduled else Status.DRAFT).value,
        # A file that is gone does not erase which one it was.
        "render_id": seed.render_id or base["render_id"],
        "sha256": seed.sha256 or base["sha256"],
        "caption": seed.caption or "",
        "scheduled_at": seed.scheduled_at if scheduled else None,
        "experiment": None,
        "source": None,
    }
    return document | {"legacy_digest": digest(document)}


def _sent(base: Mapping[str, Any], seed: Legacy) -> dict[str, Any]:
    published = seed.state == PUBLISHED
    document = dict(base) | {
        "status": (Status.PUBLISHED if published else Status.PUBLISHING).value,
        "render_id": seed.render_id,
        "sha256": seed.sha256,
        "caption": seed.caption if seed.caption is not None else base["caption"],
        "scheduled_at": seed.scheduled_at or base["scheduled_at"],
        "post_id": seed.post_id,
        "url": seed.url,
        "published_at": seed.published_at,
        "imported": True,
    }
    if seed.time_unknown:
        document["time_unknown"] = True
    if not published:
        document["attempts"] = [
            *base["attempts"],
            {
                "attempt_id": f"legacy-{base['publication_id']}",
                "host_id": LEGACY_HOST,
                "started_at": seed.seen_at,
                "remote_handle": seed.remote_handle,
                "commit_started_at": seed.seen_at,
                "outcome": "unknown",
                "error": None,
            },
        ]
    document.pop("legacy_digest", None)
    return document


def _after_send(document: dict[str, Any], seed: Legacy) -> tuple[str, dict[str, Any]]:
    """Only what was unknown is filled in; a send is never taken back."""
    status = Status(document["status"])
    # The file of a send that had none, once the source has it again.
    file = {}
    if document["imported"] and document["sha256"] is None and seed.sha256 is not None:
        file = {"sha256": seed.sha256, "render_id": seed.render_id}
    if seed.state == SENDING and status == Status.PUBLISHING:
        return ("updated", document | file) if file else ("unchanged", document)
    if seed.state == ABSENT and not document["imported"]:
        return "unchanged", document
    if seed.state != PUBLISHED or (
        seed.post_id and document["post_id"] and seed.post_id != document["post_id"]
    ):
        return "kept_sent", document
    facts = {
        name: getattr(seed, name)
        for name in ("post_id", "url", "published_at", "caption")
        if document[name] is None and getattr(seed, name) is not None
    } | file
    if status == Status.PUBLISHING:
        wanted = document | facts | {"status": Status.PUBLISHED.value, "imported": True}
        wanted["attempts"] = [
            a | {"outcome": "published"} if a["host_id"] == LEGACY_HOST else a
            for a in document["attempts"]
        ]
    elif document["imported"]:
        wanted = document | facts
        # A day with its time replaces the day alone.
        if document.get("time_unknown") and seed.published_at and not seed.time_unknown:
            wanted["published_at"] = seed.published_at
            wanted.pop("time_unknown")
    else:
        return "unchanged", document
    if "published_at" in facts and seed.time_unknown:
        wanted["time_unknown"] = True
    return ("unchanged", document) if wanted == document else ("updated", wanted)
