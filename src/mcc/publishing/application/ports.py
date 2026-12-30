"""What sending needs of a network (AD-14)."""

from dataclasses import dataclass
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


class UploadFailed(Exception):
    """Nothing was made public. `again` is whether uploading once more may work."""

    def __init__(self, error: CommandError, *, again: bool) -> None:
        super().__init__(error.message)
        self.error = error
        self.again = again


class Publisher(Protocol):
    def prepare(self, target: Target, post: Post, content: bytes) -> str:
        """Uploads without making it public, once, and gives the handle to publish it with.

        Raises `UploadFailed`.
        """
        ...


def post_of(publication: dict[str, Any]) -> Post:
    return Post(publication["caption"], publication["ai_label"], publication["cover_at_s"])
