"""`mcc migrate relief-check`: whether the account may go over to `mcc` (story 5.10, part b).

It switches nothing on. It reads both sides, and only when every criterion is met it notes so
in the history, which is what `mcc publish enable` asks for (INV-7.12).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Any, Final

from mcc.migration.application.import_legacy import NOT_HANDED_OVER, register_of, routine_of
from mcc.migration.application.shadow_report import ReportOrder
from mcc.migration.application.source import LegacySource, Unreadable
from mcc.migration.domain import legacy, queue
from mcc.publishing.api import RELIEF_READY, SentPublication, text_problem, too_late
from mcc.shared.api import (
    ACCOUNT_ENABLED,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import AccountPublishing, ProjectChange

CLEAN_DAYS: Final = 7
FREE_WINDOW: Final = timedelta(hours=4)
NOT_RECORDED: Final = "EVENT_NOT_RECORDED"
PAUSE: Final = f"{legacy.DAILY}/PAUSA"
# What `mcc` cannot measure: each needs a reference to where it was proved.
REFERENCED: Final = {
    "videos_rebuilt": "dos vídeos rehechos con 0 créditos e igual duración",
    "upload_rehearsed": "el ensayo de subida contra la cuenta real, sin publicar",
    "metrics_equal": "los mismos valores en `metrics collect` y en `medir.py` el mismo día",
    "cut_simulated": "un corte simulado tras la orden de publicar, que no se repite",
}
# Besides what the import itself does not hand over: when it went out.
_LACKING: Final = NOT_HANDED_OVER | {"missing_published_time"}
_TO_BRING: Final = ("created", "updated", "failed", "excluded")
# A publication that `mcc` will send, or that it sent or may have.
_GONE: Final = ("publishing", "published", "measured")
_IN_HAND: Final = ("scheduled", *_GONE)


@dataclass(frozen=True)
class CheckOrder:
    folder: str
    project_id: str
    account_id: str
    # The times of the routine, `HH:MM`.
    times: tuple[str, ...]
    # `<criterion>=<reference>`.
    done: tuple[str, ...]
    actor: Actor
    request_id: str


@dataclass(frozen=True)
class ReliefCheck:
    account: Callable[[str], AccountPublishing]
    open_source: Callable[[str], LegacySource]
    report: Callable[[ReportOrder], CommandResult]
    # What the import would do now; it writes nothing.
    plan_import: Callable[[CheckOrder], CommandResult]
    sent: Callable[[str], tuple[SentPublication, ...]]
    # (publication, when) of what `mcc` has scheduled.
    scheduled: Callable[[str], tuple[tuple[str, datetime], ...]]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    now: Callable[[], datetime]

    def run(self, order: CheckOrder) -> CommandResult:
        references = _references(order.done)
        account = self.account(order.account_id)
        if account.enabled:
            raise CommandError(
                ACCOUNT_ENABLED,
                f"«{order.account_id}» ya publica desde mcc: no hay relevo que comprobar.",
                "El relevo es para una cuenta apagada.",
                details={"account_id": order.account_id},
            )
        source = self.open_source(order.folder)
        routine = routine_of(source, (order.project_id, order.account_id))
        own = (routine.handle, routine.account_id)
        # First of all: with the routine stopped, what is read next does not change.
        paused = _is_paused(source)
        report = self.report(
            ReportOrder(order.folder, order.project_id, order.account_id, order.times)
        )
        days = int(report.data["clean_days"])
        sent = self.sent(order.account_id)
        now = self.now()
        missing = _missing(self.plan_import(order).data, source, own, sent, now)
        doubts = [s.publication_id for s in sent if not s.certain]
        near = [
            *_near_here(self.scheduled(order.account_id), account, now),
            *_near_there(source, own, now),
        ]
        criteria = [
            _criterion("shadow_days", days >= CLEAN_DAYS, clean_days=days, needed=CLEAN_DAYS),
            *(
                _criterion(name, name in references, reference=references.get(name))
                for name in REFERENCED
            ),
            _criterion("import_complete", not missing, missing=missing),
            _criterion("no_doubts", not doubts, publications=doubts),
            _criterion("routine_paused", paused, file=PAUSE),
            _criterion("free_window", not near, publications=near),
        ]
        ready = all(c["met"] for c in criteria)
        warnings = report.warnings
        noted = ready
        if ready:
            change = ProjectChange(
                RELIEF_READY,
                order.account_id,
                "legacy",
                "ready",
                order.actor,
                order.request_id,
                # With the folder: a copy of it may be stopped while the live one is not.
                reason="; ".join(
                    f"{k}={v}" for k, v in {"from": source.root, **references}.items()
                ),
            )
            added = self.note(order.project_id, change)
            if noted := all(w.code != NOT_RECORDED for w in added):
                warnings = (*warnings, *added)
            else:
                said = "No se ha podido anotar que está listo, y sin eso no se enciende. Repítelo."
                warnings = (*warnings, WarningInfo(NOT_RECORDED, said))
        data = {
            "changed": noted,
            "source": source.root,
            "account_id": order.account_id,
            "ready": ready,
            "criteria": criteria,
        }
        return CommandResult(data, _text(ready, criteria), warnings=warnings, executed=noted)


def _references(done: Sequence[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for given in done:
        name, _, reference = given.partition("=")
        if name not in REFERENCED or name in found:
            raise CommandError(
                USAGE_ERROR,
                "`--done` nombra un criterio que no existe, que mide mcc o que está repetido.",
                f"Usa `<criterio>=<referencia>` con: {', '.join(REFERENCED)}.",
            )
        if not reference.strip() or text_problem(reference):
            raise CommandError(
                USAGE_ERROR,
                f"La referencia de `{name}` está vacía o no se puede guardar.",
                "Escribe dónde consta: un mensaje, una PR o un informe.",
            )
        found[name] = reference.strip()
    return found


def _is_paused(source: LegacySource) -> bool:
    """As the old queue looks at it. One that cannot be read stops nothing for sure."""
    try:
        return source.is_dir(PAUSE) or source.file(PAUSE) is not None
    except Unreadable:
        return False


def _missing(
    plan: Mapping[str, Any],
    source: LegacySource,
    own: tuple[str, str],
    sent: Sequence[SentPublication],
    now: datetime,
) -> list[dict[str, Any]]:
    """What the source has and the store lacks (E05-REQ-01.12)."""
    found: list[dict[str, Any]] = []

    def lacks(where: str | None, *reasons: str, sha256: str | None = None) -> None:
        entries = [{"source": where, "reason": r, "sha256": sha256} for r in reasons]
        found.extend(e for e in entries if e not in found)

    excluded: list[dict[str, Any]] = []
    records = register_of(source, legacy.PUBLISHED, legacy.publication, excluded)
    queued = register_of(source, legacy.QUEUE, legacy.queue_entry, excluded)
    foreign = {
        f"{name}#{number}"
        for name, lines in ((legacy.PUBLISHED, records), (legacy.QUEUE, queued))
        for number, raw, _ in lines
        if legacy.of_another_account(raw, *own)
    }
    held = {s.sha256 for s in sent}
    for number, _, record in records:
        where = f"{legacy.PUBLISHED}#{number}"
        if record.sha256 not in (None, *held) and where not in foreign:
            lacks(where, "fingerprint", sha256=record.sha256)
    for unmatched in plan["unmatched_publications"]:
        if unmatched["source"] not in foreign:
            lacks(unmatched["source"], "no_video")
    for line in excluded:
        lacks(line["source"], line["reason"])
    expected = []
    for number, _, waiting in queued:
        where = f"{legacy.QUEUE}#{number}"
        at = queue.instant(waiting.when)
        dead = at is not None and too_late(at.isoformat(), None, now) is not None
        if where not in foreign and (waiting.published or not dead):
            expected.append((where, waiting))
    # The videos that only a line of another account, or one that expired, names.
    idle = {e.card for _, _, e in queued} - {e.card for _, e in expected}
    # One that the register names went out, or may have, whatever its queue says.
    ours_sent = [r for n, _, r in records if f"{legacy.PUBLISHED}#{n}" not in foreign]
    files = {r.file for r in ours_sent if r.file}
    links = {r.url for r in ours_sent if r.url}
    for _, _, e in queued:
        if files & {f"{e.card}.mp4", PurePosixPath(e.video or "").name} or e.url in links:
            idle.discard(e.card)
    # Those that went out with that very link, whatever the card says.
    urls = {s.url for s in sent if s.url}
    linked = {e.card for _, e in expected if e.published and e.url in urls}
    linked -= {e.card for _, e in expected if not (e.published and e.url in urls)}
    for name in plan["without_publication"]:
        if PurePosixPath(name).stem not in idle | linked:
            lacks(name, "publication")
    entries = {PurePosixPath(e["source"]).stem: e for e in plan["publications"]}
    for stem, entry in entries.items():
        reasons = _LACKING & set(entry["reasons"])
        if entry["status"] in _GONE or stem in idle:
            # Another account has it too, which takes nothing from this one.
            reasons -= {"unknown_account"}
        if entry["outcome"] in _TO_BRING and not (entry["outcome"] == "excluded" and stem in idle):
            lacks(entry["source"], "not_up_to_date")
        lacks(entry["source"], *sorted(reasons))
    # Lines that the import does not place, and that need no place.
    settled = bool(foreign or idle or linked - set(entries))
    for where, waiting in expected:
        # What came of it, and not why: with the routine stopped, nobody else would send it.
        ours = entries.get(waiting.card)
        status = None if ours is None else ours["status"]
        gone = status in _GONE or waiting.card in linked
        if not gone and (waiting.published or status not in _IN_HAND):
            why = [] if ours is None else ours["reasons"]
            lacks(where, *(why or ["not_scheduled"]))
    if plan["failures"]:
        lacks(None, "import_failed")
    if plan["plan"]["changes"]:
        lacks(None, "import_again")
    elif not (found or settled or plan["ready"]):
        lacks(None, "import_not_ready")
    return found


def _near_here(
    scheduled: Sequence[tuple[str, datetime]], account: AccountPublishing, now: datetime
) -> list[dict[str, Any]]:
    """Also what is overdue: it would go out as soon as the account is on."""
    return [
        {"reference": publication_id, "scheduled_at": at.isoformat()}
        for publication_id, at in scheduled
        if at <= now + FREE_WINDOW and too_late(at.isoformat(), account.stale_after_h, now) is None
    ]


def _near_there(source: LegacySource, own: tuple[str, str], now: datetime) -> list[dict[str, Any]]:
    """What the old queue would send, also if `mcc` has it as a draft: nobody would then."""
    found = []
    for _, raw, entry in register_of(source, legacy.QUEUE, legacy.queue_entry, []):
        if entry.published or legacy.of_another_account(raw, *own):
            continue
        at = queue.instant(entry.when)
        if (
            at is not None
            and at <= now + FREE_WINDOW
            and too_late(at.isoformat(), None, now) is None
        ):
            found.append({"reference": entry.card, "scheduled_at": at.isoformat()})
    return found


def _criterion(name: str, met: bool, **details: Any) -> dict[str, Any]:
    return {"criterion": name, "met": met, "details": details}


_NAMES: Final = {
    "shadow_days": f"{CLEAN_DAYS} días de ensayo limpios",
    **REFERENCED,
    "import_complete": "todo lo antiguo está en mcc",
    "no_doubts": "ningún envío dudoso",
    "routine_paused": f"la rutina antigua, parada con `{PAUSE}`",
    "free_window": "ninguna publicación prevista en 4 horas",
}


def _text(ready: bool, criteria: Sequence[Mapping[str, Any]]) -> str:
    lines = [f"{'Listo' if ready else 'No está listo'} para el relevo."]
    lines += [f"{'sí' if c['met'] else 'NO'}: {_NAMES[c['criterion']]}" for c in criteria]
    return "\n".join(lines)
