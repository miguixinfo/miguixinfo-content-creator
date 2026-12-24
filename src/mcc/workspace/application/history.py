"""Add a line to the history of a project; a lost one is a warning, never a reason to undo."""

from typing import Protocol

from mcc.shared.api import CommandError, Event, WarningInfo

EVENT_NOT_RECORDED = "EVENT_NOT_RECORDED"


class EventLog(Protocol):
    def append(self, event: Event) -> None:
        """Adds a line to the file of the day of the machine that the event names."""
        ...


def record(log: EventLog, event: Event) -> tuple[WarningInfo, ...]:
    """E02-REQ-06.2: the manifest is already written and rules."""
    try:
        log.append(event)
    except (CommandError, OSError):
        message = (
            "El cambio está escrito, pero no se ha podido anotar en el historial. "
            "Revisa la carpeta `events` del proyecto."
        )
        return (WarningInfo(EVENT_NOT_RECORDED, message),)
    return ()
