"""The history of a project: one JSONL file per machine and day (AD-7).

A machine appends only to its own files, so no rule depends on appends across machines.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from mcc.shared.api import Event
from mcc.workspace.adapters.outbound.lines import append_line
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
        append_line(target, _line(event), self._disk)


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
