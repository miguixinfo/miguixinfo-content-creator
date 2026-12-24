"""The history of a project: one JSONL file per machine and day (AD-7).

A machine appends only to its own files, so no rule depends on appends across machines.
"""

import json
import os
import stat
from datetime import UTC, datetime
from pathlib import Path

from mcc.shared.api import Event
from mcc.workspace.adapters.outbound.manifest_models import EventModel
from mcc.workspace.adapters.outbound.manifests import Disk, is_writable_inside
from mcc.workspace.domain.project import EVENTS, SCHEMA_VERSION


class FileEventLog:
    """`folder` is the folder of the project; nothing here can leave it (INV-13)."""

    def __init__(self, folder: str, disk: Disk | None = None) -> None:
        self._folder = Path(folder)
        self._disk = disk or Disk()

    def append(self, event: Event) -> None:
        """Raises `OSError` or `CommandError` if the line cannot be added."""
        day = datetime.fromisoformat(event.at).astimezone(UTC).strftime("%Y%m%d")
        target = self._folder / EVENTS / f"{day}-{event.host_id}.jsonl"
        if not is_writable_inside(self._folder, target):
            raise PermissionError(f"the history cannot be written: {target}")
        target.parent.mkdir(exist_ok=True)
        # Never through a link, and a pipe never blocks.
        flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        handle = os.open(target, flags, 0o644)
        try:
            status = os.fstat(handle)
            if not stat.S_ISREG(status.st_mode):
                raise OSError(f"not a regular file: {target}")
            line = _line(event)
            # A line that was cut short must not swallow this one.
            if status.st_size and os.pread(handle, 1, status.st_size - 1) != b"\n":
                line = b"\n" + line
            if os.write(handle, line) != len(line):
                raise OSError(f"the line was not written whole: {target}")
            self._disk.sync(handle)
        finally:
            os.close(handle)


def _line(event: Event) -> bytes:
    model = EventModel.model_validate(
        {
            "schema_version": SCHEMA_VERSION,
            "event_id": event.event_id,
            "at": event.at,
            "host_id": event.host_id,
            "actor": event.actor.value,
            "type": event.type,
            "subject_id": event.subject_id,
            "from": str(event.from_state),
            "to": str(event.to_state),
            "request_id": event.request_id,
            "reason": event.reason,
            "source": event.source,
        }
    )
    # Only the lines about permissions carry a source.
    document = model.model_dump(by_alias=True, exclude={"source"} if event.source is None else None)
    return (json.dumps(document, ensure_ascii=False) + "\n").encode("utf-8")
