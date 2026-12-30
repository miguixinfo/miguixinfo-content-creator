"""What sending needs of a network (AD-14)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from mcc.shared.api import CommandError


@dataclass(frozen=True)
class Target:
    """The account on the network, and the name of the credential that reaches it."""

    handle: str
    credential_ref: str


@dataclass(frozen=True)
class Post:
    caption: str
    ai_label: bool
    cover_at_s: float | None


@dataclass(frozen=True)
class Sent:
    """What is on the account: `caption` as the network gives it, empty if it has none."""

    post_id: str
    url: str | None
    caption: str = ""
    at: datetime | None = None


@dataclass(frozen=True)
class Recent:
    """The last ones of an account, the newest first, and whether it has more."""

    posts: list[Sent]
    more: bool


class UploadFailed(Exception):
    """Nothing was made public. `again` is whether uploading once more may work."""

    def __init__(self, error: CommandError, *, again: bool) -> None:
        super().__init__(error.message)
        self.error = error
        self.again = again


class CommitRejected(Exception):
    """The network said no: it is known that nothing was made public."""

    def __init__(self, error: CommandError) -> None:
        super().__init__(error.message)
        self.error = error


class CommitUnknown(Exception):
    """Nobody knows whether it was made public. Its text can be stored.

    `error` is what the answer would mean in any other request, if there was one.
    """

    def __init__(self, said: str, error: CommandError | None = None) -> None:
        super().__init__(said)
        self.error = error


class Publisher(Protocol):
    def check(self, target: Target) -> None:
        """One read that proves that the credential reaches the account. Raises `UploadFailed`."""
        ...

    def prepare(self, target: Target, post: Post, content: bytes) -> str:
        """Uploads without making it public, once, and gives the handle to publish it with.

        Raises `UploadFailed`.
        """
        ...

    def find_recent(self, target: Target, limit: int) -> Recent:
        """The last ones of the account. Raises `UploadFailed` if it cannot be asked."""
        ...

    def commit(self, target: Target, handle: str) -> str:
        """Makes it public, and gives its identifier. The order goes out at most once (AD-14).

        Raises `CommitRejected` only when the network says no, and `CommitUnknown` otherwise.
        """
        ...

    def was_published(self, target: Target, handle: str) -> bool:
        """Whether the network says that what was uploaded is public. A no only means
        that it does not say so. Raises `UploadFailed` if it cannot be asked."""
        ...

    def link(self, target: Target, post_id: str) -> str | None:
        """Where it can be seen; None if the network does not say. It never raises."""
        ...


def post_of(publication: dict[str, Any]) -> Post:
    return Post(publication["caption"], publication["ai_label"], publication["cover_at_s"])
