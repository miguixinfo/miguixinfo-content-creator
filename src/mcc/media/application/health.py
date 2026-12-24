"""The check of `mcc doctor --profile studio` that asks ffmpeg for its filters."""

from dataclasses import dataclass
from typing import Final

from mcc.shared.api import InstallHint, Probe, ProcessRunner

FILTERS: Final = ("alimiter", "ebur128", "volume")


@dataclass(frozen=True)
class FiltersCheck:
    install: InstallHint
    runner: ProcessRunner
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
        return Probe(True, f"filtros: {', '.join(FILTERS)}")
