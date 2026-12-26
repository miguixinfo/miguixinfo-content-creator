"""`mcc doctor --profile sync`, without the network (E01-REQ-12.5).

It asks rclone for its version, the names and types of its remotes and where its
configuration is. That file is never opened, and of the variables that define a remote only
the type is looked at: of the others, the names.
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

    def remotes(self, *names: str) -> Mapping[str, str]:
        """The type of each of those remotes that exists."""
        ...

    def defined_in_environment(self, remote: str) -> bool: ...

    def defined_in_file(self, remote: str) -> bool: ...

    def ignored_variables(self, remote: str) -> tuple[str, ...]:
        """The names of the variables of that remote that rclone does not get."""
        ...

    def environment_remotes(self) -> tuple[str, ...]: ...

    def config_file(self, forbidden: Mapping[str, str]) -> ConfigFileState: ...


# The remote of every project of the store that has one.
ConnectedRemotes = Callable[[], Mapping[str, str]]


def _names(connected: Mapping[str, str]) -> tuple[str, ...]:
    return tuple(sorted({remote.partition(":")[0] for remote in connected.values()}))


def _where(rclone: RcloneProbes, name: str) -> str:
    """By name alone: nothing of what a variable or the file says."""
    if not rclone.defined_in_environment(name):
        return f"«{name}» en archivo"
    if rclone.defined_in_file(name):
        return f"ATENCIÓN: «{name}» en variables de entorno (tapan al archivo)"
    return f"«{name}» en variables de entorno"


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
    connected: ConnectedRemotes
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
            if defined := self._without_file():
                return Probe(True, printable(f"sin archivo: {defined}"))
            return Probe(False, f"no hay configuración en {state.path}")
        if state.inside:
            return Probe(False, f"{state.path} está dentro del {state.inside}")
        if not state.private:
            return Probe(False, f"{state.path} la pueden leer otros usuarios")
        return Probe(True, f"{state.path}: solo la lee su dueño")

    def _without_file(self) -> str | None:
        """Which remotes need no file, or None if one that is wanted does."""
        try:
            wanted = _names(self.connected())
        except CommandError:
            return None
        wanted = wanted or self.rclone.environment_remotes()
        if not wanted or not all(map(self.rclone.defined_in_environment, wanted)):
            return None
        # There is no file that they could cover.
        return ", ".join(f"«{name}» en variables de entorno" for name in wanted)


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
            names = _names(wanted)
            types = self.rclone.remotes(*names)
            where = ", ".join(_where(self.rclone, name) for name in names)
        except CommandError as error:
            return Probe(False, f"{error.code}: {error.message}")
        if ignored := [v for name in names for v in self.rclone.ignored_variables(name)]:
            where += f"; ATENCIÓN: rclone no recibe {', '.join(ignored)}"
        wrong = [
            f"{project} ({'no existe' if name not in types else 'no es de Drive'})"
            for project, name in ((p, r.partition(":")[0]) for p, r in wanted.items())
            if types.get(name) != "drive"
        ]
        if wrong:
            return Probe(False, printable(f"remoto no válido en: {', '.join(wrong)}; {where}"))
        return Probe(True, printable(f"remotos de Drive para: {', '.join(wanted)}; {where}"))
