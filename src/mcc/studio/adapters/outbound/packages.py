"""The npm packages of `studio/` as installed, against its lock. Nothing here writes."""

import json
from pathlib import Path


def differences(studio: Path) -> tuple[str, ...]:
    """The packages of the lock that are not installed with its version. An optional one,
    of another platform, may be missing."""
    lock = json.loads((studio / "package-lock.json").read_bytes())
    wrong = []
    for path, entry in lock["packages"].items():
        if not path:
            continue
        try:
            version = json.loads((studio / path / "package.json").read_bytes())["version"]
        except FileNotFoundError:
            if entry.get("optional"):
                continue
            version = None
        if version != entry["version"]:
            wrong.append(path.removeprefix("node_modules/"))
    return tuple(wrong)
