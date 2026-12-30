"""`mcc migrate shadow-run`: what `mcc` would publish today, next to the old system (story 5.8).

It brings the import up to date, decides as if it were the time of the routine and writes the
decision down. It contacts no network and publishes nothing; the account has to be off.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from mcc.migration.application.import_legacy import IMPORT_INCOMPLETE, OF_ANOTHER
from mcc.migration.domain import legacy
from mcc.publishing.api import ShadowDecision
from mcc.shared.api import (
    ACCOUNT_ENABLED,
    MANIFEST_INVALID,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import AccountPublishing, local_clock

DECISION = "decision"


@dataclass(frozen=True)
class ShadowOrder:
    folder: str
    project_id: str
    account_id: str
    # `HH:MM` of today, in the zone of the account.
    at: str
    request_id: str


class ShadowBook(Protocol):
    def append(self, project_id: str, moment: datetime, line: dict[str, Any]) -> dict[str, Any]:
        """Adds it to `shadow/` of the project. Nothing there is ever rewritten.
        It gives the line as it was written."""
        ...


@dataclass(frozen=True)
class ShadowRun:
    account: Callable[[str], AccountPublishing]
    # The import of the folder into that project, and no other project or account.
    bring: Callable[[ShadowOrder], CommandResult]
    decide: Callable[[str, datetime], ShadowDecision]
    book: ShadowBook
    now: Callable[[], datetime]

    def run(self, order: ShadowOrder) -> CommandResult:
        began = self.now()
        at = self._time(order, self._off(order.account_id), began)
        line: dict[str, Any] = {
            "schema_version": 1,
            "type": DECISION,
            "account_id": order.account_id,
            "day": at.date().isoformat(),
            "at": at.isoformat(),
            "decided_at": began.astimezone(at.tzinfo).isoformat(),
            "late": False,
            "imported": True,
            "problem": None,
            "publishes": False,
            "publication": None,
            "impediments": [],
            "ignored": [],
            "left_out": [],
        }
        warnings: tuple[WarningInfo, ...] = ()
        failure: CommandError | None = None
        try:
            brought = self.bring(order)
            warnings = brought.warnings
            line["left_out"] = _left_out(brought.data)
            if brought.data["failures"]:
                line |= {"imported": False, "problem": IMPORT_INCOMPLETE}
        except CommandError as error:
            if (error.details or {}).get("reason") == OF_ANOTHER:
                # A mistaken order says nothing of the day.
                raise
            # E05-REQ-03.2: a day without its import is an incomplete one, not a clean one.
            line |= {"imported": False, "problem": error.code}
            failure = error
        if failure is None:
            # Somebody may have switched it on while it was importing.
            self._off(order.account_id)
            decision = self.decide(order.account_id, at)
            line |= {
                "publishes": decision.publishes,
                "publication": decision.publication,
                "impediments": [{"code": c, "detail": d} for c, d in decision.impediments],
                "ignored": list(decision.ignored),
            }
        # The routine may have acted while this read: there is nothing to compare.
        line["late"] = self.now() > at
        line = self.book.append(order.project_id, at, line)
        data = {"changed": True, "decision": line}
        if failure is not None:
            raise CommandError(
                failure.code,
                f"El ensayo queda incompleto: {failure.message}",
                failure.hint,
                details=failure.details,
                data=data,
            )
        if line["late"]:
            said = "La hora de la rutina ya había pasado: el informe dará el día por incompleto."
            warnings = (WarningInfo("SHADOW_LATE", said), *warnings)
        return CommandResult(data=data, text=_text(line), warnings=warnings, executed=True)

    def _off(self, account_id: str) -> AccountPublishing:
        """E05-REQ-02.1: while both are looked at, only the old system publishes."""
        account = self.account(account_id)
        if account.enabled:
            raise CommandError(
                ACCOUNT_ENABLED,
                f"«{account_id}» ya publica desde mcc: no hay nada que ensayar.",
                "El ensayo es para una cuenta con `publishing.enabled: false`.",
                details={"account_id": account_id},
            )
        return account

    @staticmethod
    def _time(order: ShadowOrder, account: AccountPublishing, now: datetime) -> datetime:
        clock = local_clock(order.at)
        if clock is None:
            raise CommandError(
                USAGE_ERROR, "`--at` no es una hora `HH:MM`.", "Escríbela como `20:48`."
            )
        if account.timezone is None:
            raise CommandError(
                MANIFEST_INVALID,
                f"La zona horaria de «{order.account_id}» no existe.",
                "Corrige `timezone` en `account.yaml`.",
                details={"field": "timezone"},
            )
        zone = ZoneInfo(account.timezone)
        return datetime.combine(now.astimezone(zone).date(), clock, zone)


def _left_out(brought: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What the old system may publish and `mcc` would not, and why: what waits and stayed as
    a draft, and what could not be read or matched."""
    drafts = [
        {"source": e["source"], "publication_id": e["publication_id"], "reasons": e["reasons"]}
        for e in brought["publications"]
        if e["status"] not in ("published", "scheduled") and e["reasons"]
    ]
    registers = (f"{legacy.QUEUE}#", f"{legacy.PUBLISHED}#", f"{legacy.CARDS}/")
    lost = [
        {"source": e["source"], "publication_id": None, "reasons": [e["reason"]]}
        for e in brought["videos"]
        if e["outcome"] == "excluded" and e["source"].startswith(registers)
    ]
    missing = [
        {"source": source, "publication_id": None, "reasons": ["without_publication"]}
        for source in brought["without_publication"]
    ]
    return [*drafts, *lost, *missing]


def _text(line: dict[str, Any]) -> str:
    if line["publishes"]:
        return f"A las {line['at'][11:16]} saldría {line['publication']['publication_id']}."
    codes = ", ".join(i["code"] for i in line["impediments"])
    if line["publication"] is None:
        return f"A las {line['at'][11:16]} no saldría nada: {codes or 'no hay nada pendiente'}."
    return f"A las {line['at'][11:16]} no saldría {line['publication']['publication_id']}: {codes}."
