"""The three-way comparison: here, the cloud, and what the last synchronization saw (AD-12).

Files are compared by size and SHA-256. Dates do not exist here. Files will be replaced on the
strength of this: where there is a doubt, it is a conflict, never a change of one side.
"""

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from mcc.storage.domain.exclusions import (
    VOICE_CACHE,
    Reason,
    path_exclusion,
    path_key,
    shown_path,
)

_SHA256: Final = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class FileState:
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        # A missing hash must never be equal to another missing one.
        if not _SHA256.fullmatch(self.sha256) or self.size_bytes < 0:
            raise ValueError("not the state of a file")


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
    # Taken out of the cloud by a cleanup: `compare` never says it, its mark does.
    CLOUD_CLEANED = "cloud_cleaned"


class BaseRelation(StrEnum):
    """How what there is now stands to what the last synchronization saw."""

    # The base says nothing about the file, or cannot be trusted to.
    NONE = "none"
    # A side still has what was seen, or neither side has the file.
    UNCHANGED = "unchanged"
    CHANGED = "changed"


@dataclass(frozen=True)
class Difference:
    path: str
    change: Change
    # None where there is no file, or where the cloud has more than one.
    local: FileState | None
    remote: FileState | None
    base: BaseRelation = BaseRelation.NONE
    # The names that collide, if the conflict is one of names.
    spellings: tuple[str, ...] = ()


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
    every = local.keys() | listed.keys() | seen.keys()
    out: dict[str, Reason] = dict(excluded)
    marked = {path_key(path): reason for path, reason in excluded.items()}
    # A reason found for one spelling holds for all of them.
    reasons: dict[str, Reason] = {}
    for path in sorted(every):
        key = path_key(path)
        if reason := path_exclusion(path, include_raw=include_raw) or _inherited(key, marked):
            reasons.setdefault(key, reason)
    current: dict[str, set[str]] = {}
    remembered: dict[str, set[str]] = {}
    known: dict[str, list[str]] = {}
    for path in sorted(seen):
        known.setdefault(path_key(path), []).append(path)
    for path in every:
        key = path_key(path)
        present = path in local or path in listed
        if key not in reasons:
            (current if present else remembered).setdefault(key, set()).add(path)
        elif present:
            # What is only remembered by the base is not in any side to be told about.
            out[path] = reasons[key]
    clashes = _clashes(current)
    differences: list[Difference] = []
    for key in current.keys() | remembered.keys():
        spelled = sorted(current.get(key) or remembered[key])
        path = spelled[0]
        here = _only(local, spelled)
        there = _only(listed, spelled)
        old = known.get(key, [])
        names = set(clashes.get(key, ()))
        equal = len(spelled) == 1 and here is not None and here == there
        # A base that knows the file by another name cannot be trusted about it.
        if current.get(key) and old and old != [path]:
            names.update(spelled, old)
        if repeated.intersection(spelled):
            differences.append(
                Difference(
                    path, Change.REMOTE_DUPLICATE, here, None, spellings=tuple(sorted(names))
                )
            )
        elif names:
            if not equal:
                differences.append(
                    Difference(path, Change.CONFLICT, here, there, spellings=tuple(sorted(names)))
                )
        else:
            was = seen[old[0]] if old else None
            if change := _change(path, here, there, was, extends):
                relation = _relation(here, there, was)
                differences.append(Difference(path, change, here, there, relation))
    differences.sort(key=lambda difference: difference.path)
    left_out = tuple(Exclusion(shown_path(path), out[path]) for path in sorted(out))
    return Comparison(tuple(differences), left_out)


def _only(side: Mapping[str, FileState], spelled: list[str]) -> FileState | None:
    """The file of that side; None if it has none, or more than one."""
    found = [side[path] for path in spelled if path in side]
    return found[0] if len(found) == 1 else None


def _clashes(current: Mapping[str, set[str]]) -> dict[str, set[str]]:
    """By file, the names that would be one and the same on a Mac, or a file and a folder."""
    names: dict[str, set[str]] = {}
    under: dict[str, set[str]] = {}
    for spelled in current.values():
        for path in spelled:
            parts = path.split("/")
            for end in range(1, len(parts) + 1):
                prefix = "/".join(parts[:end])
                names.setdefault(path_key(prefix), set()).add(prefix)
                if end < len(parts):
                    under.setdefault(path_key(prefix), set()).add(path)
    clashes: dict[str, set[str]] = {}
    for key, spelled in current.items():
        parts = key.split("/")
        for end in range(1, len(parts) + 1):
            prefix = "/".join(parts[:end])
            if len(names[prefix]) > 1:
                clashes.setdefault(key, set()).update(names[prefix])
            if end < len(parts) and prefix in current:
                clashes.setdefault(key, set()).update(current[prefix], spelled)
        if key in under:
            clashes.setdefault(key, set()).update(spelled, under[key])
    return clashes


def _inherited(key: str, excluded: Mapping[str, Reason]) -> Reason | None:
    """The reason of the path or of a folder above it."""
    parts = key.split("/")
    for end in range(len(parts), 0, -1):
        if reason := excluded.get("/".join(parts[:end])):
            return reason
    return None


def _relation(
    local: FileState | None, remote: FileState | None, seen: FileState | None
) -> BaseRelation:
    if seen is None:
        return BaseRelation.NONE
    present = [state for state in (local, remote) if state is not None]
    if not present or seen in present:
        return BaseRelation.UNCHANGED
    return BaseRelation.CHANGED


def _change(
    path: str,
    local: FileState | None,
    remote: FileState | None,
    seen: FileState | None,
    extends: Extends,
) -> Change | None:
    key = path_key(path)
    voice = key.startswith(VOICE_CACHE)
    if local is None:
        if remote is None:
            return Change.DELETED_BOTH
        if seen is None:
            return Change.PULL
        # Deleted here and changed there is not a deletion. A voice is copied back anyway.
        return Change.DELETED_LOCAL if voice or remote == seen else Change.CONFLICT
    if remote is None:
        if seen is None:
            return Change.PUSH
        return Change.DELETED_REMOTE if voice or local == seen else Change.CONFLICT
    if local == remote:
        return None
    if voice:
        return Change.KEPT_BOTH
    # A log only grows: the base has no say, and a rewritten one replaces nothing.
    if key.endswith(_GROWING):
        if local.size_bytes > remote.size_bytes and extends(path, Side.LOCAL, remote):
            return Change.PUSH
        if remote.size_bytes > local.size_bytes and extends(path, Side.REMOTE, local):
            return Change.PULL
        return Change.CONFLICT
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
