"""Probes of the real machine: processes and hook files."""

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from mcc.shared.application.health import ProcessResult

# What a shell answers when an order cannot be run.
CANNOT_RUN = 126


class SubprocessRunner:
    def __init__(self, timeout: float = 20) -> None:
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
        if not (path.is_file() and os.access(path, os.X_OK)):
            return None
        return path.read_text(encoding="utf-8", errors="replace")
