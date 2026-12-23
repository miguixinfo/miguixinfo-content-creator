"""What a health check says about the machine (E01-REQ-12)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InstallHint:
    """The order that installs or repairs something on each supported system."""

    linux: str
    macos: str

    def for_system(self, system: str) -> str:
        """`system` as `platform.system()` names it; anything but macOS gets the Linux order."""
        return self.macos if system == "Darwin" else self.linux


@dataclass(frozen=True)
class Probe:
    ok: bool
    detail: str
