"""What a pull would change of permissions, caps, the remote or the accounts (INV-5, INV-6).

Whoever can write in the folder of the cloud can change them, so they are told apart. Only
paths and the names of fields are said, never a value.
"""

import json
from collections.abc import Callable, Mapping
from typing import Any

from mcc.storage.application.book import is_manifest

# The lines of the history that give a permission.
_GRANTS = ("authorization.granted", "video.approved", "budget.approved")
_PROJECT = ("authorizations", "budgets", "accounts")

# The manifest that a content is at a path, None if the path is none; raises if not valid.
Parse = Callable[[str, bytes], object]


def is_watched(path: str) -> bool:
    log = path.startswith(("events/", "spend/")) and path.endswith(".jsonl")
    return log or is_manifest(path)


def changed_fields(
    path: str, before: bytes | None, after: bytes, parse: Parse, host_id: str | None
) -> list[str]:
    if path.startswith(("events/", "spend/")):
        return _granted(path, before or b"", after, host_id)
    new = _document(path, after, parse)
    if new is None:
        return []
    old = _document(path, before, parse) if before is not None else None
    old = old or {}
    if path == "project.yaml":
        found = [name for name in _PROJECT if (old.get(name) or []) != (new.get(name) or [])]
        if _inside(old, "sync", "remote") != _inside(new, "sync", "remote"):
            found.append("sync.remote")
        return found
    if path.startswith("accounts/"):
        found = []
        if _inside(old, "publishing", "enabled") != _inside(new, "publishing", "enabled"):
            found.append("publishing.enabled")
        if _without_enabled(old) != _without_enabled(new):
            found.append("accounts")
        return found
    return ["approval"] if old.get("approval") != new.get("approval") else []


def _granted(path: str, before: bytes, after: bytes, host_id: str | None) -> list[str]:
    """Among the new lines of another machine."""
    found = set()
    seen = set(before.split(b"\n"))
    for line in after.split(b"\n"):
        if line in seen:
            continue
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(entry, dict) or (host_id and entry.get("host_id") == host_id):
            continue
        if path.startswith("spend/"):
            if entry.get("kind") == "approved":
                found.add("spend.approved")
        elif entry.get("type") in _GRANTS:
            found.add(f"events.{entry['type']}")
    return sorted(found)


def _document(path: str, content: bytes, parse: Parse) -> Mapping[str, Any] | None:
    try:
        document = parse(path, content)
    except Exception:  # what cannot be read is said by whoever checks it
        return None
    return document if isinstance(document, Mapping) else None


def _inside(document: Mapping[str, Any], group: str, name: str) -> object:
    found = document.get(group)
    return found.get(name) if isinstance(found, Mapping) else None


def _without_enabled(document: Mapping[str, Any]) -> dict[str, Any]:
    publishing = document.get("publishing")
    if isinstance(publishing, Mapping):
        publishing = {k: v for k, v in publishing.items() if k != "enabled"}
    return {**document, "publishing": publishing}
