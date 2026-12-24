"""Pause, resume and archive a project, and say whether it may send (E02-REQ-05, 06, 08, 12).

The manifest rules and the events explain: it is written first, and a lost event is a warning,
never a reason to undo (E02-REQ-06.2).
"""

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Protocol

from mcc.shared.api import (
    INVALID_TRANSITION,
    Actor,
    CommandError,
    CommandResult,
    Event,
    WarningInfo,
)
from mcc.workspace.application.projects import Projects, sync_warnings
from mcc.workspace.domain.config import HOST_ID
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    STATUS_EVENTS,
    TRANSITIONS,
    SendBlock,
    Status,
    send_block,
)

EVENT_NOT_RECORDED = "EVENT_NOT_RECORDED"


class EventLog(Protocol):
    def append(self, event: Event) -> None:
        """Adds a line to the file of the day of the machine that the event names."""
        ...


@dataclass(frozen=True)
class SendStatus:
    """The answer of the project about sending; `block` is why it may not."""

    block: SendBlock | None

    @property
    def allowed(self) -> bool:
        return self.block is None


@dataclass(frozen=True)
class ProjectStatus:
    projects: Projects
    # The history of one project, given its folder.
    events: Callable[[str], EventLog]
    new_event_id: Callable[[], str]
    now: Callable[[], str]

    def change(
        self, project_id: str, target: Status, actor: Actor, request_id: str, dry_run: bool
    ) -> CommandResult:
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        store = manifests.project(project_id)
        warnings: tuple[WarningInfo, ...] = ()
        # The manifest is read once the lock is held, so that it is the latest one.
        lock = nullcontext() if dry_run else self.projects.lock(settings, store.path(PROJECT_FILE))
        with lock:
            snapshot = self.projects.snapshot(store, project_id)
            current = Status(snapshot.document["status"])
            # Asking for what is already there is not a change (AD-4).
            changes = current != target
            if changes:
                _require_allowed(project_id, current, target)
            document = snapshot.document | {"status": target.value}
            if changes and dry_run:
                store.check(PROJECT_FILE, document)
            elif changes:
                written = store.replace(PROJECT_FILE, document, snapshot.fingerprint)
                host_id = settings[HOST_ID].value
                assert host_id is not None  # the store was opened to write
                event = Event(
                    event_id=self.new_event_id(),
                    at=self.now(),
                    host_id=host_id,
                    actor=actor,
                    type=STATUS_EVENTS[target],
                    subject_id=project_id,
                    from_state=current,
                    to_state=target,
                    request_id=request_id,
                )
                warnings = sync_warnings(written) + self._record(store.path(""), event)
        data = {"changed": changes and not dry_run, "project": document}
        if dry_run:
            data["plan"] = {"from": current.value, "to": target.value}
        if not changes:
            text = f"El proyecto «{project_id}» ya estaba en {target}: no cambia nada."
        elif dry_run:
            text = f"El proyecto «{project_id}» pasaría de {current} a {target}."
        else:
            text = f"El proyecto «{project_id}» pasa de {current} a {target}."
        return CommandResult(data=data, text=text, warnings=warnings)

    def can_send(self, project_id: str) -> SendStatus:
        """INV-8.1. Raises, rather than allow, when the project cannot be read."""
        manifests, _ = self.projects.open_project(project_id, writes=False)
        snapshot = self.projects.snapshot(manifests.project(project_id), project_id)
        return SendStatus(send_block(snapshot.document["status"], manifests.paused()))

    def _record(self, folder: str, event: Event) -> tuple[WarningInfo, ...]:
        try:
            self.events(folder).append(event)
        except (CommandError, OSError):
            message = (
                "El estado ha cambiado, pero no se ha podido anotar en el historial. "
                "Revisa la carpeta `events` del proyecto."
            )
            return (WarningInfo(EVENT_NOT_RECORDED, message),)
        return ()


def _require_allowed(project_id: str, current: Status, target: Status) -> None:
    allowed = TRANSITIONS[current]
    if target in allowed:
        return
    options = ", ".join(allowed) or "ninguno"
    raise CommandError(
        INVALID_TRANSITION,
        f"El proyecto «{project_id}» no puede pasar de {current} a {target}. "
        f"Destinos posibles: {options}.",
        "Elige uno de los destinos posibles; un proyecto archivado ya no cambia.",
        details={"from": current.value, "to": target.value, "allowed": [s.value for s in allowed]},
    )
