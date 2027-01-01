"""What an account sent, or may have, whatever its video is now (E05-REQ-01.13)."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from mcc.publishing.application.draft import Codec
from mcc.publishing.domain.publication import Status, dead_closed, may_have_gone_out
from mcc.workspace.api import StoredPublications

_CERTAIN = (Status.PUBLISHED, Status.MEASURED)


@dataclass(frozen=True)
class SentPublication:
    project_id: str
    # The folder of its video, `<yyyymmdd>-<slug>`.
    folder: str
    publication_id: str
    # False for a send that nobody knows whether the network has.
    certain: bool
    # None where the old system did not keep which file it was.
    sha256: str | None
    post_id: str | None
    url: str | None
    # When it went out; for a doubtful one, when that was ordered.
    at: str | None
    # Only the day of `at` is known.
    time_unknown: bool
    remote_handle: str | None


def sent_of(
    stored: StoredPublications, codec: Codec, account_id: str, now: datetime
) -> tuple[SentPublication, ...]:
    """Raises for a file that cannot be read: leaving one out would let it go out twice."""
    found = []
    for project_id, folder, held in _of_account(stored, codec, account_id):
        document = dead_closed(held, now)
        if may_have_gone_out(document):
            found.append(_sent(project_id, folder, document))
    return tuple(sorted(found, key=lambda s: (_instant(s.at), s.publication_id)))


def scheduled_of(
    stored: StoredPublications, codec: Codec, account_id: str
) -> tuple[tuple[str, datetime], ...]:
    """(publication, when) of what waits for its time."""
    return tuple(
        (document["publication_id"], datetime.fromisoformat(document["scheduled_at"]))
        for _, _, document in _of_account(stored, codec, account_id)
        if document["status"] == Status.SCHEDULED
    )


def has_legacy(stored: StoredPublications, codec: Codec, account_id: str) -> bool:
    """Whether any came from the old system, sent or pending."""
    return any(
        document["imported"] or document.get("legacy_digest") is not None
        for _, _, document in _of_account(stored, codec, account_id)
    )


def _of_account(
    stored: StoredPublications, codec: Codec, account_id: str
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """(project, folder of the video, publication)."""
    for file in stored.files:
        document = codec.parse(file.path, file.content)
        folder, _, name = file.path.rsplit("/", 3)[1:]
        # Its name or its content: either is enough to take it as of the account.
        if account_id in (document["account_id"], name.removesuffix(".json")):
            yield file.project_id, folder, document


def _sent(project_id: str, folder: str, document: Mapping[str, Any]) -> SentPublication:
    # The one that may have gone out; a later one that was rejected says nothing.
    attempts = [a for a in document["attempts"] if a["outcome"] != "rejected"]
    last = attempts[-1] if attempts else None
    at = document["published_at"]
    if at is None and last is not None:
        at = last["commit_started_at"] or last["started_at"]
    return SentPublication(
        project_id,
        folder,
        document["publication_id"],
        document["status"] in _CERTAIN,
        document["sha256"],
        document["post_id"],
        document["url"],
        at,
        document.get("time_unknown", False),
        None if last is None else last["remote_handle"],
    )


def _instant(at: str | None) -> float:
    return 0.0 if at is None else datetime.fromisoformat(at).timestamp()
