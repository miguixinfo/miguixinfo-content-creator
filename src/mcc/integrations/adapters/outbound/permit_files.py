"""The permits in `MCC_STATE_DIR/mcp-permits/<integration>/`, one file each, only for its
owner."""

import os
import tempfile
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from mcc.integrations.domain.mcp_permit import PERMITS

# How long a used or expired permit is kept.
KEPT = timedelta(days=1)
_LEFT = {".json", ".used", ".tmp"}


class PermitFiles:
    def __init__(self, state_folder: Callable[[], str]) -> None:
        self._state_folder = state_folder

    def open(self, integration: str, now: datetime) -> Callable[[str, bytes], None]:
        """Makes the folder now, before anything is spent, and returns how to add to it."""
        folder = Path(self._state_folder()) / PERMITS / integration
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        _prune(folder.parent, (now - KEPT).timestamp())

        def add(permit_id: str, content: bytes) -> None:
            # Whole or not at all: the hook only looks at `*.json`.
            handle, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(handle, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            Path(temporary).replace(folder / f"{permit_id}.json")

        return add


def _prune(permits: Path, before: float) -> None:
    """A permit lasts 15 minutes, so any this old is used or expired. Failing is harmless."""
    for file in permits.glob("*/*"):
        with suppress(OSError):
            if file.suffix in _LEFT and file.lstat().st_mtime < before:
                file.unlink()
