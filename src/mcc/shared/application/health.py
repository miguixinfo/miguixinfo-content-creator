"""The `HealthCheck` port, the checks shared by every module, and the ports they probe with.

Each module offers its own checks and `cli` gathers them for `mcc doctor`. A check never uses
the network (E01-REQ-12.5).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from mcc.shared.domain.health import InstallHint, Probe


class HealthCheck(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def profile(self) -> str: ...

    @property
    def required(self) -> bool:
        """A failed required check makes `doctor` fail; any other one only warns."""
        ...

    @property
    def install(self) -> InstallHint: ...

    def probe(self) -> Probe: ...


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str


class ProcessRunner(Protocol):
    def find(self, name: str, local: Path | None = None) -> str | None:
        """Path of an executable, looking in `local` before the PATH."""
        ...

    def run(self, command: Sequence[str]) -> ProcessResult:
        """A command that cannot start or hangs returns a non-zero code."""
        ...


class HookReader(Protocol):
    def read(self, path: Path) -> str | None:
        """Content of an executable hook, or None if git would not run it."""
        ...


@dataclass(frozen=True)
class ToolCheck:
    """An executable that must be found and answer its version order."""

    name: str
    install: InstallHint
    runner: ProcessRunner
    version_argument: str = "--version"
    local: Path | None = None
    profile: str = "core"
    required: bool = True

    def probe(self) -> Probe:
        executable = self.runner.find(self.name, self.local)
        if executable is None:
            return Probe(False, "no se encuentra")
        result = self.runner.run([executable, self.version_argument])
        if result.returncode != 0:
            return Probe(False, f"{executable} no responde")
        return Probe(True, result.stdout.strip().partition("\n")[0])


@dataclass(frozen=True)
class PythonCheck:
    """The interpreter that runs `mcc`."""

    version: tuple[int, int]
    minimum: tuple[int, int]
    install: InstallHint
    name: str = "python"
    profile: str = "core"
    required: bool = True

    def probe(self) -> Probe:
        found = "Python {}.{}".format(*self.version)
        if self.version >= self.minimum:
            return Probe(True, found)
        return Probe(False, "{}, se necesita {}.{}".format(found, *self.minimum))


@dataclass(frozen=True)
class GitHooksCheck:
    """The local guards of lefthook, in the repository of the current folder."""

    runner: ProcessRunner
    hooks: HookReader
    install: InstallHint
    expected: tuple[str, ...]
    name: str = "git-hooks"
    profile: str = "core"
    # The guarantee is in CI, so a machine without hooks can still work.
    required: bool = False

    def probe(self) -> Probe:
        git = self.runner.find("git")
        result = self.runner.run([git, "rev-parse", "--git-path", "hooks"]) if git else None
        if result is None or result.returncode != 0:
            return Probe(False, "no se puede comprobar: falta git o no es un repositorio")
        folder = Path(result.stdout.strip())
        missing = [
            n for n in self.expected if "lefthook" not in (self.hooks.read(folder / n) or "")
        ]
        if missing:
            return Probe(False, f"sin instalar: {', '.join(missing)}")
        return Probe(True, f"instalados: {', '.join(self.expected)}")
