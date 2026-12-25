"""The three-way comparison: here, the cloud, and what the last synchronization saw (AD-12).

Files are compared by size and SHA-256. Dates do not exist here.
"""

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from mcc.storage.domain.exclusions import (
    VOICE_CACHE,
    Reason,
    path_exclusion,
    shown_path,
)


@dataclass(frozen=True)
class FileState:
    sha256: str
    size_bytes: int


class Side(StrEnum):
    LOCAL = "local"
    REMOTE = "remote"


@dataclass(frozen=True)
class Base:
    """What the last synchronization saw on both sides."""

    remote: str
    revision: int
    files: Mapping[str, FileState]


class Change(StrEnum):
    # Only here or changed only here; and the other way round.
    PUSH = "push"
    PULL = "pull"
    CONFLICT = "conflict"
    REMOTE_DUPLICATE = "remote_duplicate"
    # A paid voice made twice: neither is ever replaced.
    KEPT_BOTH = "kept_both"
    # Reported, never propagated (INV-12).
    DELETED_LOCAL = "deleted_local"
    DELETED_REMOTE = "deleted_remote"
    DELETED_BOTH = "deleted_both"


@dataclass(frozen=True)
class Difference:
    path: str
    change: Change
    # None where there is no file, or where the cloud has more than one.
    local: FileState | None
    remote: FileState | None


@dataclass(frozen=True)
class Exclusion:
    # `[oculto]` if the path itself looks like a key.
    path: str
    reason: Reason


@dataclass(frozen=True)
class Comparison:
    differences: tuple[Difference, ...]
    excluded: tuple[Exclusion, ...]


# Whether the file at `path` on `side` begins with all the bytes of `shorter`.
Extends = Callable[[str, Side, FileState], bool]
_GROWING: Final = ".jsonl"


def compare(
    local: Mapping[str, FileState],
    remote: Iterable[tuple[str, FileState]],
    *,
    base: Base | None,
    remote_name: str,
    include_raw: bool,
    excluded: Mapping[str, Reason],
    extends: Extends,
) -> Comparison:
    """What differs, in the order of the paths.

    `remote` is the listing of the cloud, where a path may come twice. `excluded` holds what
    was left out by looking at the files, such as links: it is left out on both sides, with
    everything under it. A base of another `remote_name` does not count.
    """
    listed: dict[str, FileState] = {}
    repeated: set[str] = set()
    for path, state in remote:
        if path in listed:
            repeated.add(path)
        listed[path] = state
    seen = base.files if base is not None and base.remote == remote_name else {}
    out: dict[str, Reason] = dict(excluded)
    differences: list[Difference] = []
    for path in sorted(local.keys() | listed.keys() | seen.keys()):
        reason = path_exclusion(path, include_raw=include_raw) or _inherited(path, excluded)
        if reason is not None:
            # What is only remembered by the base is not in any side to be told about.
            if path in local or path in listed:
                out[path] = reason
            continue
        here, there = local.get(path), listed.get(path)
        if path in repeated:
            differences.append(Difference(path, Change.REMOTE_DUPLICATE, here, None))
        elif change := _change(path, here, there, seen.get(path), extends):
            differences.append(Difference(path, change, here, there))
    left_out = tuple(Exclusion(shown_path(path), out[path]) for path in sorted(out))
    return Comparison(tuple(differences), left_out)


def _inherited(path: str, excluded: Mapping[str, Reason]) -> Reason | None:
    """The reason of the path or of a folder above it."""
    parts = path.split("/")
    for end in range(len(parts), 0, -1):
        if reason := excluded.get("/".join(parts[:end])):
            return reason
    return None


def _change(
    path: str,
    local: FileState | None,
    remote: FileState | None,
    seen: FileState | None,
    extends: Extends,
) -> Change | None:
    if local is None:
        if remote is None:
            return Change.DELETED_BOTH
        return Change.PULL if seen is None else Change.DELETED_LOCAL
    if remote is None:
        return Change.PUSH if seen is None else Change.DELETED_REMOTE
    if local == remote:
        return None
    if path.startswith(VOICE_CACHE):
        return Change.KEPT_BOTH
    # Before the base: a log cut short on one side never replaces the whole one.
    if path.lower().endswith(_GROWING) and local.size_bytes != remote.size_bytes:
        if local.size_bytes > remote.size_bytes:
            if extends(path, Side.LOCAL, remote):
                return Change.PUSH
        elif extends(path, Side.REMOTE, local):
            return Change.PULL
    if local == seen:
        return Change.PULL
    if remote == seen:
        return Change.PUSH
    return Change.CONFLICT


def starts_with(chunks: Iterable[bytes], shorter: FileState) -> bool:
    """Whether the content read in `chunks` begins with all the bytes of `shorter`."""
    digest, missing = hashlib.sha256(), shorter.size_bytes
    for chunk in chunks:
        if not missing:
            break
        digest.update(chunk[:missing])
        missing -= min(len(chunk), missing)
    return not missing and digest.hexdigest() == shorter.sha256
