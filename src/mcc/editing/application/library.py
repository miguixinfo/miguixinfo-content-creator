"""What the copy and the check ask of the disk, and of the records of a project."""

from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Literal, Protocol

Document = dict[str, Any]
# What an original or its copy is found to be.
State = Literal["ok", "missing", "changed", "unreadable"]


class ClipFailed(Exception):
    """One clip could not be taken; the others go on. `reason` goes to `skipped`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Staged:
    """A copy written aside, read back and found identical; not yet under its name."""

    temporary: str
    sha256: str
    size_bytes: int


class Library(Protocol):
    """`library/raw/` of one project, which only takes new files. Paths are relative to it."""

    def free_bytes(self) -> int: ...

    def sweep(self, batch_id: str) -> None:
        """Removes the temporaries that a cut run left."""
        ...

    def size(self, path: str) -> int | None:
        """None if nothing is there; what is not a file has size -1."""
        ...

    def state(self, path: str, size_bytes: int, sha256: str) -> State: ...

    def shared(self, path: str, sources: set[tuple[int, int]]) -> bool:
        """Whether the file has other names, or is one of `sources` (device and number)."""
        ...

    def stage(self, path: str, source: int) -> Staged:
        """Copies an open file next to `path`, hashing it as it is read, and reads the copy
        back. `ClipFailed` if it cannot be written or is not identical."""
        ...

    def place(self, staged: Staged, path: str) -> bool:
        """Gives the copy its name, never over another; False if the name is taken."""
        ...

    def discard(self, staged: Staged) -> None: ...

    def protect(self, path: str) -> bool:
        """Takes away the permission to write; False if it cannot."""
        ...

    def files(self) -> Iterator[str]:
        """Everything that is not a folder below `library/raw/`."""
        ...


class Inventories(Protocol):
    """`library/ingest/<batch>.json` of one project."""

    def read_all(self) -> dict[str, Document]:
        """Every batch by name; `MANIFEST_INVALID` if one cannot be understood."""
        ...

    def write(self, document: Document, previous: Document | None) -> None:
        """Only if the file is still `previous`; `REVISION_CONFLICT` otherwise."""
        ...


class Volume(Protocol):
    """A configured disk where originals stay (`--reference`)."""

    def state(self, path: str, size_bytes: int, sha256: str) -> State: ...


@dataclass(frozen=True)
class ProjectLibrary:
    library: Library
    inventories: Inventories


class OpenLibrary(Protocol):
    def __call__(self, project_id: str, *, writes: bool) -> AbstractContextManager[ProjectLibrary]:
        """With `writes`, holds back other ingests of the project on this machine."""
        ...
