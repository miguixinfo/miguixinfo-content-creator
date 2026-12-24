"""The check of `mcc doctor --profile studio` of the filters of ffmpeg: listed, and tried."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from mcc.shared.api import InstallHint, Probe, ProcessRunner

FILTERS: Final = ("alimiter", "ebur128", "volume")


@dataclass(frozen=True)
class FiltersCheck:
    install: InstallHint
    runner: ProcessRunner
    # Runs the chain that levels the voices on a short tone.
    levels: Callable[[], bool]
    name: str = "ffmpeg-filters"
    profile: str = "studio"
    required: bool = True

    def probe(self) -> Probe:
        executable = self.runner.find("ffmpeg")
        if executable is None:
            return Probe(False, "no se encuentra ffmpeg")
        result = self.runner.run([executable, "-hide_banner", "-filters"])
        if result.returncode != 0:
            return Probe(False, f"{executable} no responde")
        # Each line is ` flags name in->out description`.
        found = {parts[1] for line in result.stdout.splitlines() if len(parts := line.split()) > 2}
        if missing := [name for name in FILTERS if name not in found]:
            return Probe(False, f"faltan los filtros: {', '.join(missing)}")
        if not self.levels():
            return Probe(False, "los filtros están, pero no igualan una señal de prueba")
        return Probe(True, f"filtros: {', '.join(FILTERS)}")
