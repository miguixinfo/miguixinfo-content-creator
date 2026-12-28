"""The cloud copy that a project may have: `sync` of `project.yaml` (E06-REQ-01)."""

import hashlib
import re
import unicodedata
from collections.abc import Mapping
from typing import Any, Final

from mcc.shared.domain.secrets import looks_secret
from mcc.workspace.domain.permissions import PermissionChange

# A remote of rclone by name: nothing that could be a connection string or an option.
_NAME: Final = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")
_LENGTH: Final = 256
# E06-REQ-10.3: what applies where `sync.cleanup_after_days` says nothing.
CLEANUP_AFTER_DAYS: Final = 14
# `<folder>/projects/<id>`, `accounts`, `shared` and `_versions` are what `mcc` puts in a
# remote folder: one inside another would mix two projects (INV-13).
_RESERVED: Final = ("projects", "accounts", "shared", "_versions")


def is_sync_remote(value: str) -> bool:
    """Whether it is `<name>:<folder>`, the only shape that is stored and used."""
    name, _, folder = value.partition(":")
    if len(value) > _LENGTH or not _NAME.fullmatch(name) or looks_secret(value):
        return False
    return all(_is_folder(part) for part in folder.split("/"))


def _is_folder(part: str) -> bool:
    return (
        part != ""
        and part == part.strip()
        and not part.startswith(".")
        and part.casefold() not in _RESERVED
        and all(char.isalnum() or char in " _-." for char in part)
    )


def is_decomposed_remote(value: str) -> bool:
    """Whether only the form of its accents (NFD) keeps it from being a remote."""
    composed = unicodedata.normalize("NFC", value)
    return composed != value and is_sync_remote(composed)


def _recorded(remote: str) -> str:
    """A remote for the history: one edited by hand may hold a key."""
    if is_sync_remote(remote):
        return remote
    return "sha256:" + hashlib.sha256(remote.encode("utf-8", "replace")).hexdigest()[:12]


def set_sync(
    project: Mapping[str, Any], remote: str | None, include_raw: bool, at: str
) -> PermissionChange | None:
    """Connect, or disconnect with no `remote`. None if it was already so."""
    current = project["sync"]
    if (current["remote"], current["include_raw"]) == (remote, include_raw):
        return None
    document = dict(project) | {"sync": current | {"remote": remote, "include_raw": include_raw}}
    before, after = (
        "off" if sync["remote"] is None else "on_with_raw" if sync["include_raw"] else "on"
        for sync in (current, document["sync"])
    )
    old = current["remote"]
    if old is not None and remote is not None and old != remote:
        before, after = f"{before} {_recorded(old)}", f"{after} {_recorded(remote)}"
    return PermissionChange(
        document, "project.sync_changed", project["project_id"], before, after, at
    )


def set_cleanup(project: Mapping[str, Any], after_days: int, at: str) -> PermissionChange | None:
    """The days after which published videos are recommended. None if it was already so."""
    current = project["sync"]
    if current.get("cleanup_after_days", CLEANUP_AFTER_DAYS) == after_days:
        return None
    document = dict(project) | {"sync": current | {"cleanup_after_days": after_days}}
    return PermissionChange(
        document,
        "project.cleanup_changed",
        project["project_id"],
        str(current.get("cleanup_after_days", CLEANUP_AFTER_DAYS)),
        str(after_days),
        at,
    )
