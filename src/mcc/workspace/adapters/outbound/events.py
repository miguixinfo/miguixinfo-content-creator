"""The history of a project: one JSONL file per machine and day (AD-7).

A machine appends only to its own files, so no rule depends on appends across machines.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from mcc.shared.api import CommandError, Event
from mcc.workspace.adapters.outbound.lines import FileLines, append_line
from mcc.workspace.adapters.outbound.manifest_models import EventModel
from mcc.workspace.adapters.outbound.manifests import Disk, from_json, is_writable_inside
from mcc.workspace.domain.project import EVENTS, SCHEMA_VERSION
from mcc.workspace.domain.send_permission import History, HistoryEvent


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
            "remote": event.remote,
        }
    )
    # Only the lines about permissions carry a source, and only the marks a remote.
    absent = {name for name in ("source", "remote") if getattr(event, name) is None}
    document = model.model_dump(by_alias=True, exclude=absent)
    return (json.dumps(document, ensure_ascii=False) + "\n").encode("utf-8")


def read_history(folder: str) -> History:
    """Every file of `events/`, whatever its name: a synced copy may hold a revocation."""
    try:
        files = FileLines(folder).files(EVENTS)
    except (CommandError, OSError):
        return History(unreadable=(EVENTS,))
    events: list[HistoryEvent] = []
    unreadable: list[str] = []
    digest = hashlib.sha256()
    for file in files:
        digest.update(f"{file.name}\0{file.content!r}\0".encode("utf-8", "backslashreplace"))
        try:
            events += _events(f"{EVENTS}/{file.name}", file.content)
        except (ValueError, ValidationError, RecursionError, OverflowError):
            unreadable.append(f"{EVENTS}/{file.name}")
    return History(tuple(events), tuple(unreadable), digest.hexdigest())


def _events(name: str, content: bytes | None) -> list[HistoryEvent]:
    # Every line ends with its newline: one without it, or an empty file, was cut.
    if content is None or not content.endswith(b"\n"):
        raise ValueError("not whole")
    found = []
    for line in content[:-1].decode("utf-8").split("\n"):
        model = EventModel.model_validate(from_json(line))
        at = datetime.fromisoformat(model.at)
        found.append(
            HistoryEvent(
                at,
                model.type,
                model.subject_id,
                model.to_state,
                model.host_id,
                model.actor,
                name,
                model.source,
            )
        )
    return found
