"""`publishing.enabled` of an account: the only thing here that changes it (INV-6.10, INV-8.4).

Who asks says what has to be true to switch it on. To switch it off nothing has to be.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Final

from mcc.shared.api import CONTENT_ROOT_NOT_WRITABLE, Actor, CommandError, WarningInfo
from mcc.workspace.application.accounts import (
    AccountPublishing,
    projects_of,
    publishing_of,
    require_account,
    require_account_identifier,
)
from mcc.workspace.application.history import EVENT_NOT_RECORDED
from mcc.workspace.application.projects import Manifests, Projects, sync_warnings
from mcc.workspace.application.status import ProjectChange
from mcc.workspace.domain import send_permission as rules
from mcc.workspace.domain.permissions import ACCOUNT_FILE, EVERY_FORMAT
from mcc.workspace.domain.project import PROJECT_FILE, Status

ENABLED: Final = "account.publishing_enabled"
DISABLED: Final = "account.publishing_disabled"


@dataclass(frozen=True)
class SwitchOrder:
    account_id: str
    enabled: bool
    # Where the decision came from.
    source: str
    actor: Actor
    request_id: str
    # The type of the event that a switch makes worthless, which it is always noted after.
    spends: str


_LOST: Final = (
    WarningInfo(EVENT_NOT_RECORDED, "El cambio está hecho, pero no se ha anotado en el historial."),
)


@dataclass(frozen=True)
class PublishingSwitch:
    projects: Projects
    # Adds the event of a change to the history of a project.
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    # The history of a project, given its folder.
    history: Callable[[str], rules.History]
    now: Callable[[], datetime]

    def authorized(self, account_id: str) -> bool:
        """INV-6.11: whether a standing authorization is in force in some project that uses it."""
        manifests, _ = self.projects.open_store(writes=False)
        for project_id in projects_of(manifests, account_id):
            store = manifests.project(project_id)
            project, history = store.read(PROJECT_FILE), self.history(store.path(""))
            if project is None or project["status"] == Status.ARCHIVED or history.unreadable:
                continue
            formats = {
                None if name == EVERY_FORMAT else name
                for entry in project["authorizations"]
                if entry["account_id"] == account_id
                for name in entry["scope"]
            }
            if any(
                not rules.standing_impediments(project, history, account_id, name, self.now())
                for name in formats
            ):
                return True
        return False

    def standing(self, account_id: str, event_type: str) -> datetime | None:
        """When the last event of that type of the account was, if it was not switched since.

        None also if some history cannot be read whole: it may say that it was.
        """
        manifests, _ = self.projects.open_store(writes=False)
        found, switched = [], []
        for project_id in projects_of(manifests, account_id):
            history = self.history(manifests.project(project_id).path(""))
            if history.unreadable:
                return None
            events = [e for e in history.events if e.subject_id == account_id]
            found += [e.at for e in events if e.type == event_type]
            switched += [e.at for e in events if e.type in (ENABLED, DISABLED)]
        last = max(found, default=None)
        return None if last is None or any(at >= last for at in switched) else last

    def turn(
        self, order: SwitchOrder, check: Callable[[AccountPublishing], None] | None
    ) -> tuple[bool, tuple[WarningInfo, ...]]:
        """Whether it changed. `check` raises if it may not, with the account already held."""
        require_account_identifier(order.account_id)
        manifests, settings = self.projects.open_store(writes=True)
        folder = manifests.account(order.account_id)
        with self.projects.lock(settings, folder.path(ACCOUNT_FILE)):
            require_account(manifests, order.account_id)
            found = folder.load(ACCOUNT_FILE)
            assert found is not None  # it was just required, under the lock
            publishing = found.document["publishing"]
            if publishing["enabled"] is order.enabled:
                return False, ()
            if check is not None:
                check(publishing_of(found.document))
            document = found.document | {"publishing": publishing | {"enabled": order.enabled}}
            if not order.enabled:
                # Off before anything else: nothing may get in the way (INV-8.4).
                written = folder.replace(ACCOUNT_FILE, document, found.fingerprint)
                noted = self._noted(manifests, order)
                return True, sync_warnings(written) + (_LOST if noted is None else noted)
            # Noted before it is on: cut short, it stays off with its check spent (INV-7.12).
            if (noted := self._noted(manifests, order)) is None:
                raise CommandError(
                    CONTENT_ROOT_NOT_WRITABLE,
                    "No se ha podido anotar el cambio en el historial, así que sigue apagada.",
                    "Revisa los permisos y el espacio del almacén y repite la orden.",
                )
            try:
                written = folder.replace(ACCOUNT_FILE, document, found.fingerprint)
            except Exception:
                self._noted(manifests, replace(order, enabled=False))
                raise
            return True, sync_warnings(written) + noted

    def _noted(self, manifests: Manifests, order: SwitchOrder) -> tuple[WarningInfo, ...] | None:
        """The warnings of its events, or None if none was written.

        The account has no history of its own: it goes in that of each project that uses it.
        """
        warnings: tuple[WarningInfo, ...] = ()
        noted = False
        try:
            projects = projects_of(manifests, order.account_id)
            histories = [self.history(manifests.project(p).path("")) for p in projects]
        except (CommandError, OSError):
            return None
        spent = [
            event.at
            for history in histories
            for event in history.events
            if (event.type, event.subject_id) == (order.spends, order.account_id)
        ]
        change = ProjectChange(
            ENABLED if order.enabled else DISABLED,
            order.account_id,
            "disabled" if order.enabled else "enabled",
            "enabled" if order.enabled else "disabled",
            order.actor,
            order.request_id,
            source=order.source,
            after=max(spent, default=None),
        )
        for project_id in projects:
            try:
                added = self.note(project_id, change)
            except CommandError as error:
                added = (WarningInfo(EVENT_NOT_RECORDED, error.message),)
            noted = noted or all(warning.code != EVENT_NOT_RECORDED for warning in added)
            warnings += added
        return warnings if noted else None
