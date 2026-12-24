"""The npm packages of `studio/` as installed, against its lock. Nothing here writes."""

import json
import platform
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from mcc.studio.adapters.outbound.studio_folder import FONT_FILE, GSAP_FILE

# Files that a composition takes from the packages.
_NEEDED: Final = (GSAP_FILE, FONT_FILE)
# The names npm gives to what Python reports.
_CPUS: Final = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "armv7l": "arm",
                "i686": "ia32", "loongarch64": "loong64", "ppc64le": "ppc64"}  # fmt: skip


@dataclass(frozen=True)
class Platform:
    os: str
    cpu: str
    # `glibc` or `musl` on Linux, empty elsewhere.
    libc: str


def current_platform() -> Platform:
    machine = platform.machine().lower()
    libc = ""
    if sys.platform == "linux":
        libc = "glibc" if platform.libc_ver()[0] == "glibc" else "musl"
    return Platform(sys.platform, _CPUS.get(machine, machine), libc)


def differences(studio: Path, here: Platform | None = None) -> tuple[str, ...]:
    """The packages of the lock that are not installed with its version, and the files a
    composition needs that are not there. Only an optional package of another platform may
    be missing."""
    here = here or current_platform()
    lock = json.loads((studio / "package-lock.json").read_bytes())
    wrong = []
    for path, entry in lock["packages"].items():
        if not path:
            continue
        try:
            version = json.loads((studio / path / "package.json").read_bytes())["version"]
        except FileNotFoundError:
            if entry.get("optional") and not _for(entry, here):
                continue
            version = None
        if version != entry["version"]:
            wrong.append(path.removeprefix("node_modules/"))
    wrong += [
        name.removeprefix("node_modules/") for name in _NEEDED if not (studio / name).is_file()
    ]
    return tuple(wrong)


def _for(entry: Mapping[str, Any], here: Platform) -> bool:
    """Whether npm installs it here, by the `os`, `cpu` and `libc` of its entry."""
    values = (("os", here.os), ("cpu", here.cpu), ("libc", here.libc))
    return all(_allows(entry.get(field), value) for field, value in values)


def _allows(listed: list[str] | None, value: str) -> bool:
    if not listed:
        return True
    if f"!{value}" in listed:
        return False
    named = [item for item in listed if not item.startswith("!")]
    return not named or value in named
