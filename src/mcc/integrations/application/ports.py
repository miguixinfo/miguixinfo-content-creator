"""What the gate needs from the store of a project."""

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from mcc.integrations.domain.spend import Entry, Located, Problem


@dataclass(frozen=True)
class Cap:
    daily: Decimal
    monthly: Decimal


class Ledger(Protocol):
    """The spend of one project, during one turn."""

    host_id: str | None
    archived: bool
    budgets: Mapping[tuple[str, str], Cap]

    def blocked(self) -> str | None:
        """Why nothing may be spent now."""
        ...

    def read(self) -> tuple[list[Located], list[Problem]]:
        """The lines of every machine and of every month."""
        ...

    def append(self, entry: Entry) -> None:
        """One line in the file of this machine, on disk before returning."""
        ...


# The ledger of a project; the second value says whether it will be written.
Ledgers = Callable[[str, bool], AbstractContextManager[Ledger]]
