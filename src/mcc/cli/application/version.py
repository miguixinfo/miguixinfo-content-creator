"""Report the installed version."""

from typing import Protocol

from mcc.shared.api import CommandResult


class VersionSource(Protocol):
    def installed_version(self) -> str: ...


def report_version(source: VersionSource) -> CommandResult:
    version = source.installed_version()
    return CommandResult(data={"version": version}, text=f"mcc {version}")
