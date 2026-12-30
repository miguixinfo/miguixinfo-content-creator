"""What the queue would do at a given time if the account were on (story 5.8, E05-REQ-02).

It neither sends, nor opens an attempt, nor contacts a network (INV-7.9). Its queue already
sees the account as on and this machine as the one that sends.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.publishing.application.preflight import NOT_SCHEDULED, Examination
from mcc.publishing.application.queue import ALREADY_SCHEDULED, Queue
from mcc.publishing.domain.publication import Status
from mcc.workspace.api import Impediment

# What the old system made was never through the quality control of `mcc`.
_QUALITY: Final = Impediment.QUALITY_NOT_PASSED.value


@dataclass(frozen=True)
class ShadowDecision:
    publishes: bool
    # What it would send, or the due one that something stops; None with nothing due.
    publication: dict[str, Any] | None
    # What stops it: (code, detail).
    impediments: tuple[tuple[str, str], ...] = ()
    # The codes left aside because this is a rehearsal.
    ignored: tuple[str, ...] = ()


@dataclass(frozen=True)
class Shadow:
    # Its clock says the time that is rehearsed.
    queue: Queue

    def decide(self, account_id: str) -> ShadowDecision:
        turn = self.queue.turn(account_id)
        own = [(i["code"], i["detail"]) for i in turn.own]
        if turn.chosen is not None and turn.found is not None:
            return _decision(turn.chosen.project_id, turn.found, own, "queue")
        if not turn.gap:
            return ShadowDecision(False, None, tuple(own))
        first: ShadowDecision | None = None
        for project_id, video_id in self.queue.reserves(account_id).videos:
            found = self.queue.examine(project_id, video_id, account_id)
            decision = _decision(project_id, found, [], "reserve")
            if decision.publishes:
                return decision
            first = first or decision
        return first or ShadowDecision(False, None)


def _decision(
    project_id: str, found: Examination, own: Sequence[tuple[str, str]], kind: str
) -> ShadowDecision:
    publication = found.publication
    stopping = [*own, *found.impediments]
    if kind == "reserve" and publication is not None:
        # As `Queue.reserve`: a draft is what a reserve has to be.
        if publication["status"] == Status.DRAFT:
            stopping = [(code, detail) for code, detail in stopping if code != NOT_SCHEDULED]
        elif publication["status"] == Status.SCHEDULED:
            stopping.append((ALREADY_SCHEDULED, "está programada para otro momento"))
    ignored: tuple[str, ...] = ()
    imported = publication is not None and publication.get("legacy_digest") is not None
    if imported and any(code == _QUALITY for code, _ in stopping):
        stopping = [(code, detail) for code, detail in stopping if code != _QUALITY]
        ignored = (_QUALITY,)
    stopping += [(v.rule, f"{v.measured} (límite: {v.limit})") for v in found.violations]
    shown = None
    if publication is not None:
        fields = ("publication_id", "video_id", "scheduled_at", "caption", "sha256")
        shown = {"kind": kind, "project_id": project_id} | {k: publication[k] for k in fields}
    return ShadowDecision(
        not stopping and shown is not None, shown, tuple(dict.fromkeys(stopping)), ignored
    )
