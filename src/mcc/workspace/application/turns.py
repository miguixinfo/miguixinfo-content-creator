"""Add lines to a project while holding its turn (AD-7), for what counts what it adds.

A turn is the lock of the project manifest, which only holds back this machine: every machine
appends to files of its own, and whoever counts must read them all.
"""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from typing import Protocol

from mcc.workspace.application.projects import Manifests, Projects
from mcc.workspace.domain import permissions as rules
from mcc.workspace.domain.config import HOST_ID
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    STORE_FILE,
    SendBlock,
    Status,
    send_block,
)


@dataclass(frozen=True)
class LineFile:
    """One file of lines; `content` is None if it cannot be read."""

    name: str
    path: str
    content: bytes | None


class LineStore(Protocol):
    """The folders of lines of one project; nothing here can leave it (INV-13)."""

    def files(self, group: str) -> list[LineFile]:
        """Everything in the folder, by name. Raises if the folder cannot be listed."""
        ...

    def append(self, group: str, name: str, line: bytes) -> None:
        """Adds one whole line, durably; raises if it cannot."""
        ...


@dataclass(frozen=True)
class ProjectTurn:
    """What may be read and added while the turn lasts."""

    # None in a turn that only reads.
    host_id: str | None
    archived: bool
    # The confirmed caps, whether or not the project may spend now: see `block`.
    budgets: Mapping[tuple[str, str], rules.SpendingLimit]
    # Why nothing may be spent now; asked again every time, as `PAUSE` may appear.
    blocked: Callable[[], SendBlock | None]
    _group: str
    _lines: LineStore
    _open: Callable[[], bool]

    def files(self) -> list[LineFile]:
        return self._lines.files(self._group)

    def append(self, month: str, line: bytes) -> None:
        """Adds `line` to the file of this machine for that `yyyymm`."""
        if not self._open():
            raise RuntimeError("the turn is over")
        if self.host_id is None:
            raise RuntimeError("a turn that only reads adds nothing")
        if len(month) != 6 or not (month.isascii() and month.isdigit()):
            raise ValueError("the month is not yyyymm")
        if not line.endswith(b"\n") or line.count(b"\n") != 1:
            raise ValueError("not one line")
        self._lines.append(self._group, f"{month}-{self.host_id}.jsonl", line)


@dataclass(frozen=True)
class Turns:
    projects: Projects
    # The lines of one project, given its folder.
    lines: Callable[[str], LineStore]

    @contextmanager
    def take(self, project_id: str, group: str, writes: bool) -> Iterator[ProjectTurn]:
        """With `writes`, holds back every other order that changes the project."""
        manifests, settings = self.projects.open_project(project_id, writes)
        manifests.root().read(STORE_FILE)
        store = manifests.project(project_id)
        lock = self.projects.lock(settings, store.path(PROJECT_FILE)) if writes else nullcontext()
        with lock:
            # Read once the lock is held, so that it is the latest one.
            project = self.projects.snapshot(store, project_id).document
            budgets = {
                (entry["provider"], entry["unit"]): rules.spending_limit(
                    project, entry["provider"], entry["unit"], None
                )
                for entry in project["budgets"]
            }
            held = [True]
            turn = ProjectTurn(
                settings[HOST_ID].value if writes else None,
                project["status"] == Status.ARCHIVED,
                budgets,
                _blocked(manifests, project["status"]),
                group,
                self.lines(store.path("")),
                lambda: held[0],
            )
            try:
                yield turn
            finally:
                held[0] = False


def _blocked(manifests: Manifests, status: str) -> Callable[[], SendBlock | None]:
    return lambda: send_block(status, manifests.paused())
