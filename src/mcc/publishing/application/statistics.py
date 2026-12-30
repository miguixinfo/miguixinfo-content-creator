"""What is published on an account, and what its network says of it (story 5.6, E05-REQ-11)."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from mcc.publishing.application.credential import Rejected, Use
from mcc.publishing.application.draft import Codec
from mcc.publishing.application.ports import Figures, Statistics, UploadFailed
from mcc.publishing.domain.publication import MEASURED, VIDEO_ID_PATTERN, Status, can_move
from mcc.shared.api import (
    MANIFEST_INVALID,
    REVISION_CONFLICT,
    Actor,
    CommandError,
    WarningInfo,
)
from mcc.workspace.api import ProjectChange, StoredPublications, TextStore, sync_warnings


@dataclass(frozen=True)
class PublishedPost:
    """A publication that went out and is not closed yet."""

    project_id: str
    video_id: str
    account_id: str
    publication_id: str
    # None where the old system did not keep it.
    post_id: str | None
    published_at: str | None
    # Only the day of `published_at` is known.
    time_unknown: bool
    render_id: str | None


@dataclass(frozen=True)
class PublishedPosts:
    posts: tuple[PublishedPost, ...]
    # (project, why): one that cannot be read does not hide the others.
    failures: tuple[tuple[str, CommandError], ...]


@dataclass(frozen=True)
class Publishings:
    """The publications of an account, for who measures them."""

    stored: Callable[[str], StoredPublications]
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec

    def published(self, account_id: str) -> PublishedPosts:
        posts, failures = [], []
        for stored in self.stored(account_id).files:
            try:
                document = self.codec.parse(stored.path, stored.content)
                if document["status"] != Status.PUBLISHED:
                    continue
                known = re.fullmatch(VIDEO_ID_PATTERN, document["video_id"])
                if known is None or document["account_id"] != account_id:
                    raise CommandError(
                        MANIFEST_INVALID,
                        f"«{stored.path}» dice que es de otro vídeo o de otra cuenta.",
                        "Corrígelo a mano; mcc no lo ha cambiado.",
                        details={"path": stored.path},
                    )
            except CommandError as error:
                failures.append((stored.project_id, error))
                continue
            posts.append(_post(stored.project_id, document))
        return PublishedPosts(tuple(posts), tuple(failures))

    def close(
        self, post: PublishedPost, actor: Actor, request_id: str
    ) -> tuple[WarningInfo, ...] | None:
        """E05-REQ-11.5: with its last measurement, the publication is finished.

        None if another run has closed it already.
        """
        name = f"{post.account_id}.json"
        store = self.folder(post.project_id, post.video_id, True)
        content = store.read(name)
        document = None if content is None else self.codec.parse(name, content)
        if (
            document is not None
            and document["publication_id"] == post.publication_id
            and document["status"] == Status.MEASURED
        ):
            return None
        if (
            document is None
            or document["publication_id"] != post.publication_id
            or not can_move(Status(document["status"]), Status.MEASURED)
        ):
            raise CommandError(
                REVISION_CONFLICT,
                f"{post.publication_id} ha cambiado mientras se medía.",
                "Repite la orden.",
            )
        closed = document | {"status": Status.MEASURED.value}
        written = store.write(name, self.codec.dump(name, closed), content)
        change = ProjectChange(
            MEASURED,
            post.publication_id,
            Status.PUBLISHED.value,
            Status.MEASURED.value,
            actor,
            request_id,
        )
        try:
            noted = self.note(post.project_id, change)
        except CommandError as error:
            # The manifest rules (E02-REQ-06.2).
            noted = (WarningInfo("EVENT_NOT_RECORDED", error.message),)
        return (*sync_warnings(written), *noted)


class ReadRefused(Exception):
    """The network did not give a figure. `halt`: nor would it give any other now. `lacks` is
    the permission that it found missing before that."""

    def __init__(self, error: CommandError, *, halt: bool, lacks: str | None = None) -> None:
        super().__init__(error.message)
        self.error = error
        self.halt = halt
        self.lacks = lacks


@dataclass(frozen=True)
class AccountFigures:
    """What the network says of one account. A rejected credential stops it (E05-REQ-12)."""

    network: Statistics
    rejected: Rejected
    use: Use

    def followers(self) -> int | None:
        return self._asked(lambda: self.network.followers(self.use.target))

    def fetch(self, post_id: str, *, private: bool) -> Figures:
        """Lacking only the permission of the statistics is not a rejection (INV-2.4)."""
        return self._asked(lambda: self.network.figures(self.use.target, post_id, private=private))

    def _asked[T](self, ask: Callable[[], T]) -> T:
        try:
            return ask()
        except UploadFailed as failure:
            error = self.rejected(failure.error, self.use)
            raise ReadRefused(error, halt=failure.halt, lacks=failure.lacks) from None


def _post(project_id: str, document: Mapping[str, Any]) -> PublishedPost:
    return PublishedPost(
        project_id,
        document["video_id"],
        document["account_id"],
        document["publication_id"],
        document["post_id"],
        document["published_at"],
        document.get("time_unknown", False),
        document["render_id"],
    )
