"""The legacy folder as the use cases see it: a port with no way to write."""

from dataclasses import dataclass
from typing import Protocol


class Unreadable(Exception):
    """A file that is there but cannot be used; `reason` never repeats its content."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class FoundFile:
    path: str
    size_bytes: int
    sha256: str
    # Seconds since the epoch of its last change.
    modified: float = 0.0


class LegacySource(Protocol):
    """The legacy folder. It has no way to write."""

    @property
    def root(self) -> str:
        """The resolved folder."""
        ...

    @property
    def given(self) -> str:
        """The folder as the order named it, made absolute; links are not resolved."""
        ...

    def is_dir(self, path: str) -> bool: ...

    def text(self, path: str) -> str | None:
        """None if there is no such file."""
        ...

    def content(self, path: str, limit: int) -> bytes | None:
        """The bytes of a file of at most `limit`; None if there is no such file."""
        ...

    def data(self, path: str) -> object:
        """The JSON of a file; None if there is no such file."""
        ...

    def names(self, folder: str, suffix: str) -> list[str]:
        """The names of one folder, not of those inside it."""
        ...

    def entries(self, folder: str) -> list[tuple[str, str]]:
        """What one folder holds, by name: `file`, `folder` or `outside` (a link that leaves).

        Raises `Unreadable` if it cannot be listed.
        """
        ...

    def file(self, path: str) -> FoundFile | None:
        """A file inside the source, hashed by pieces; None if there is none."""
        ...
