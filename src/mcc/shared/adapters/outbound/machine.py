"""Probes of the real machine: processes and hook files."""

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from mcc.shared.application.health import ProcessResult

# What a shell answers when an order cannot be run.
CANNOT_RUN = 126
# A version order answers at once; a tool that does not is broken.
PROBE_TIMEOUT_SECONDS = 5


def repository_root(start: Path) -> Path:
    """The closest folder from `start` upwards that holds `.git`, or `start` if none does."""
    for folder in (start, *start.parents):
        try:
            if (folder / ".git").exists():
                return folder
        except OSError:
            break
    return start


class SubprocessRunner:
    def __init__(self, timeout: float = PROBE_TIMEOUT_SECONDS) -> None:
        self._timeout = timeout

    def find(self, name: str, local: Path | None = None) -> str | None:
        found = shutil.which(name, path=str(local.resolve())) if local else None
        return found or shutil.which(name)

    def run(self, command: Sequence[str]) -> ProcessResult:
        try:
            done = subprocess.run(
                list(command),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=self._timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ProcessResult(CANNOT_RUN, "")
        return ProcessResult(done.returncode, done.stdout)


class HookFolder:
    def read(self, path: Path) -> str | None:
        try:
            if not (path.is_file() and os.access(path, os.X_OK)):
                return None
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
