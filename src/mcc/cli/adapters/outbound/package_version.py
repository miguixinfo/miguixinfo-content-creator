"""Version of the installed distribution."""

from importlib.metadata import version

DISTRIBUTION = "miguixinfo-content-creator"


class PackageVersion:
    def installed_version(self) -> str:
        return version(DISTRIBUTION)
