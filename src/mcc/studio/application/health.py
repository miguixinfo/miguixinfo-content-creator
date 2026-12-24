"""The checks of `mcc doctor --profile studio`: what it takes to draw a composition."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from mcc.shared.api import InstallHint, Probe, ProcessRunner

# The same as `engines` in `studio/package.json`.
MINIMUM_NODE: Final = (22, 19, 0)
CHROME_VARIABLE: Final = "MCC_CHROME_PATH"
# Where a Chrome usually is, on Linux and on macOS.
CHROME_PLACES: Final = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)


@dataclass(frozen=True)
class NodeCheck:
    install: InstallHint
    runner: ProcessRunner
    name: str = "node"
    profile: str = "studio"
    required: bool = True

    def probe(self) -> Probe:
        wanted = ".".join(map(str, MINIMUM_NODE))
        executable = self.runner.find("node")
        if executable is None:
            return Probe(False, f"no se encuentra Node; se necesita {wanted} o más")
        result = self.runner.run([executable, "--version"])
        said = result.stdout.strip()
        found = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", said)
        if result.returncode != 0 or found is None:
            return Probe(False, f"{executable} no dice su versión; se necesita {wanted} o más")
        if tuple(map(int, found.groups())) < MINIMUM_NODE:
            return Probe(False, f"Node {said[1:]} es antiguo; se necesita {wanted} o más")
        return Probe(True, f"Node {said[1:]}")


def find_chrome(runner: ProcessRunner, named: str) -> tuple[str, str] | None:
    """The browser and its version. What `MCC_CHROME_PATH` names, or the first usual place:
    a variable that does not work is never replaced by another browser."""
    for place in (named,) if named else CHROME_PLACES:
        executable = runner.find(place)
        if executable is None:
            continue
        result = runner.run([executable, "--version"])
        if result.returncode == 0:
            return executable, result.stdout.strip().partition("\n")[0]
    return None


@dataclass(frozen=True)
class ChromeCheck:
    install: InstallHint
    runner: ProcessRunner
    # The value of `MCC_CHROME_PATH`, empty if it is not set.
    named: str
    name: str = "chrome"
    profile: str = "studio"
    required: bool = True

    def probe(self) -> Probe:
        found = find_chrome(self.runner, self.named)
        if found is not None:
            return Probe(True, f"{found[1]} ({found[0]})")
        if self.named:
            return Probe(
                False, f"{CHROME_VARIABLE} dice «{self.named}», que no es un navegador que responda"
            )
        return Probe(
            False,
            f"no se encuentra; {CHROME_VARIABLE} sin definir y probado: {', '.join(CHROME_PLACES)}",
        )


@dataclass(frozen=True)
class PackagesCheck:
    """`studio/node_modules` against the lock."""

    install: InstallHint
    # The packages that are not as the lock says; it fails if the lock cannot be read.
    differences: Callable[[], Sequence[str]]
    name: str = "studio-packages"
    profile: str = "studio"
    required: bool = True

    def probe(self) -> Probe:
        wrong = self.differences()
        if not wrong:
            return Probe(True, "studio/node_modules es el del lock")
        more = f" y {len(wrong) - 3} más" if len(wrong) > 3 else ""
        return Probe(
            False,
            f"studio/node_modules falta o no es el del lock: {', '.join(wrong[:3])}{more}",
        )


@dataclass(frozen=True)
class NamespaceCheck:
    """Whether a render can have a network namespace of its own."""

    install: InstallHint
    available: Callable[[], bool]
    name: str = "network-namespace"
    profile: str = "studio"
    # Without it a render still runs, behind the proxy alone, and says so.
    required: bool = False

    def probe(self) -> Probe:
        if self.available():
            return Probe(True, "`unshare` da al render un espacio de red propio")
        return Probe(
            False,
            "sin `unshare`, al render solo lo aísla el *proxy*, que no corta el UDP directo "
            "ni a un proceso que no lo use",
        )
