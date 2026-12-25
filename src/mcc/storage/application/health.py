"""`mcc doctor --profile sync`, without the network (E01-REQ-12.5).

It asks rclone for its version, the names and types of its remotes and where its
configuration is. That file is never opened.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from mcc.shared.api import CommandError, InstallHint, Probe, printable

RCLONE_VERSION = (1, 76, 1)


@dataclass(frozen=True)
class ConfigFileState:
    path: str
    # None if there is no file.
    private: bool | None
    # What holds it that should not: the store or the repository.
    inside: str | None


class RcloneProbes(Protocol):
    def version(self) -> str: ...

    def remotes(self) -> Mapping[str, str]:
        """Name of each remote and its type."""
        ...

    def config_file(self, forbidden: Mapping[str, str]) -> ConfigFileState: ...


# The remote of every project of the store that has one.
ConnectedRemotes = Callable[[], Mapping[str, str]]


@dataclass(frozen=True)
class RcloneVersionCheck:
    rclone: RcloneProbes
    install: InstallHint
    name: str = "rclone"
    profile: str = "sync"
    required: bool = True

    def probe(self) -> Probe:
        try:
            version = self.rclone.version()
        except CommandError as error:
            return Probe(False, error.message)
        found = version.removeprefix("v").split("-")[0].split(".")
        wanted = ".".join(map(str, RCLONE_VERSION))
        if not all(part.isdigit() for part in found) or tuple(map(int, found)) < RCLONE_VERSION:
            return Probe(False, f"rclone {version}, se necesita {wanted}")
        return Probe(True, f"rclone {version}")


@dataclass(frozen=True)
class RcloneConfigCheck:
    rclone: RcloneProbes
    # The folders that must not hold the configuration, by what they are.
    forbidden: Callable[[], Mapping[str, str]]
    install: InstallHint
    name: str = "rclone-config"
    profile: str = "sync"
    required: bool = True

    def probe(self) -> Probe:
        try:
            state = self.rclone.config_file(self.forbidden())
        except CommandError as error:
            return Probe(False, error.message)
        if state.private is None:
            return Probe(False, f"no hay configuración en {state.path}")
        if state.inside:
            return Probe(False, f"{state.path} está dentro del {state.inside}")
        if not state.private:
            return Probe(False, f"{state.path} la pueden leer otros usuarios")
        return Probe(True, f"{state.path}: solo la lee su dueño")


@dataclass(frozen=True)
class RemotesCheck:
    rclone: RcloneProbes
    connected: ConnectedRemotes
    install: InstallHint
    name: str = "sync-remotes"
    profile: str = "sync"
    required: bool = True

    def probe(self) -> Probe:
        try:
            wanted = self.connected()
            if not wanted:
                return Probe(True, "ningún proyecto está conectado a la nube")
            types = self.rclone.remotes()
        except CommandError as error:
            return Probe(False, f"{error.code}: {error.message}")
        wrong = [
            f"{project} ({'no existe' if name not in types else 'no es de Drive'})"
            for project, name in ((p, r.partition(":")[0]) for p, r in wanted.items())
            if types.get(name) != "drive"
        ]
        if wrong:
            return Probe(False, printable(f"remoto no válido en: {', '.join(wrong)}"))
        return Probe(True, printable(f"remotos de Drive para: {', '.join(wanted)}"))
