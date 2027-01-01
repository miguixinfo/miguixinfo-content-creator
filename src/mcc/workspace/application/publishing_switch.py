"""`publishing.enabled` of an account: the only thing here that changes it (INV-6.10, INV-8.4).

Who asks says what has to be true to switch it on. To switch it off nothing has to be.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from mcc.shared.api import Actor, CommandError, WarningInfo
from mcc.workspace.application.accounts import (
    AccountPublishing,
    projects_of,
    publishing_of,
    require_account,
    require_account_identifier,
)
from mcc.workspace.application.projects import Projects, sync_warnings
from mcc.workspace.application.status import ProjectChange
from mcc.workspace.domain import send_permission as rules
from mcc.workspace.domain.permissions import ACCOUNT_FILE, EVERY_FORMAT
from mcc.workspace.domain.project import PROJECT_FILE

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
            if project is None or history.unreadable:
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

    def last(self, account_id: str, *types: str) -> datetime | None:
        """When the last of those events of the account was, in any project that uses it."""
        manifests, _ = self.projects.open_store(writes=False)
        found = [
            event.at
            for project_id in projects_of(manifests, account_id)
            for event in self.history(manifests.project(project_id).path("")).events
            if event.subject_id == account_id and event.type in types
        ]
        return max(found, default=None)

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
            written = folder.replace(ACCOUNT_FILE, document, found.fingerprint)
        warnings = sync_warnings(written)
        states = ("disabled", "enabled") if order.enabled else ("enabled", "disabled")
        change = ProjectChange(
            ENABLED if order.enabled else DISABLED,
            order.account_id,
            *states,
            order.actor,
            order.request_id,
            source=order.source,
        )
        # The account has no history of its own: it goes in that of each project that uses it.
        for project_id in projects_of(manifests, order.account_id):
            try:
                warnings += self.note(project_id, change)
            except CommandError as error:
                # The manifest rules (E02-REQ-06.2).
                warnings += (WarningInfo("EVENT_NOT_RECORDED", error.message),)
        return True, warnings
