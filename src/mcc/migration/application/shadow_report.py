"""`mcc migrate shadow-report`: the rehearsals next to what the old system published."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, Protocol
from zoneinfo import ZoneInfo

from mcc.migration.application.import_legacy import register_of, routine_of
from mcc.migration.application.import_publications import text_of
from mcc.migration.application.shadow import account_zone, routine_time
from mcc.migration.application.source import LegacySource
from mcc.migration.domain import legacy, queue
from mcc.migration.domain import shadow as rules
from mcc.publishing.api import text_problem
from mcc.shared.api import (
    DIFFERENCE_NOT_FOUND,
    LEGACY_SOURCE_INVALID,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import AccountPublishing

EXPLANATION: Final = "explanation"
# A line of the register that says no day: it is of one between those of its neighbours.
_UNPLACED: Final = "legacy_register_unreadable"
_UNCONFIRMED: Final = "legacy_unconfirmed"
_UNTIMED: Final = "legacy_time_unknown"
# Its queue says that it went out, and its register does not.
_CONTRADICTED: Final = "legacy_register_contradicted"


@dataclass(frozen=True)
class ReportOrder:
    folder: str
    project_id: str
    account_id: str
    # The times of the routine, `HH:MM`.
    times: tuple[str, ...]
    # The first day; None is that of the first rehearsal.
    since: str | None = None
    # A difference to explain, and why it is fine.
    explain: str | None = None
    reason: str | None = None
    actor: Actor = Actor.AGENT


@dataclass(frozen=True)
class ShadowPages:
    lines: list[dict[str, Any]]
    # The files that are not of the rehearsals, such as a conflict copy.
    strange: list[str]


class ShadowReader(Protocol):
    def read(self, project_id: str) -> ShadowPages:
        """Raises for a line that is not valid: a day would look like another."""
        ...

    def append(self, project_id: str, moment: datetime, line: dict[str, Any]) -> dict[str, Any]: ...


# What was due longer ago would have gone out before: the routine runs twice a day.
_LATE_AT_MOST = timedelta(days=7)


@dataclass(frozen=True)
class _Register:
    """What the old system published, by day."""

    posts: Mapping[str, list[rules.Post]]
    # What is not known of some days.
    problems: Mapping[str, set[str]]
    # What is not known of any day.
    always: frozenset[str]
    # From one day to another, both included; None has no end.
    unplaced: tuple[tuple[str | None, str | None], ...]
    # When it was due what only the queue says that went out.
    contradicted: tuple[str, ...]

    def doubts(self, day: str) -> list[str]:
        found = self.always | self.problems.get(day, set())
        if any((a is None or a <= day) and (b is None or day <= b) for a, b in self.unplaced):
            found |= {_UNPLACED}
        # It does not say when it went out, which may be later.
        latest = date.fromisoformat(day) - _LATE_AT_MOST
        if any(latest.isoformat() <= due <= day for due in self.contradicted):
            found |= {_CONTRADICTED}
        return sorted(found)


@dataclass(frozen=True)
class ShadowReport:
    account: Callable[[str], AccountPublishing]
    # Opens a folder; raises `LEGACY_SOURCE_INVALID` if it is not one.
    open_source: Callable[[str], LegacySource]
    book: ShadowReader
    now: Callable[[], datetime]

    def run(self, order: ReportOrder) -> CommandResult:
        times = tuple(dict.fromkeys(routine_time(t).isoformat("minutes") for t in order.times))
        if (order.explain is None) is not (order.reason is None):
            raise CommandError(
                USAGE_ERROR, "`--explain` y `--reason` van juntas.", "Indica las dos o ninguna."
            )
        if order.reason is not None and (not order.reason.strip() or text_problem(order.reason)):
            raise CommandError(
                USAGE_ERROR, "El motivo está vacío o no se puede guardar.", "Escríbelo de nuevo."
            )
        zone = account_zone(order.account_id, self.account(order.account_id))
        now = self.now().astimezone(zone)
        pages = self.book.read(order.project_id)
        own = [x for x in pages.lines if x["account_id"] == order.account_id]
        register = self._register(order, zone)
        lines = sorted(
            (x for x in own if x["type"] != EXPLANATION),
            key=lambda x: datetime.fromisoformat(x["decided_at"]),
        )
        days = _days(order.since, lines, now.date())
        compared = [(day, *_compared(day, lines, times, register)) for day in days]
        reasons = (x for x in own if x["type"] == EXPLANATION)
        ordered = sorted(reasons, key=lambda x: datetime.fromisoformat(x["explained_at"]))
        explained = {x["difference_id"]: x for x in ordered}
        changed = False
        if order.explain is not None:
            day = next((d for d, _, _, f in compared if order.explain in {x.id for x in f}), None)
            if day is None:
                raise CommandError(
                    DIFFERENCE_NOT_FOUND,
                    "El informe no tiene esa diferencia.",
                    "Copia su `id` del informe.",
                )
            held = explained.get(order.explain, {})
            if (held.get("reason"), held.get("actor")) != (order.reason, order.actor.value):
                line = {
                    "schema_version": 1,
                    "type": EXPLANATION,
                    "account_id": order.account_id,
                    "day": day,
                    "difference_id": order.explain,
                    "reason": order.reason,
                    "actor": order.actor.value,
                    "explained_at": now.isoformat(),
                }
                explained[order.explain] = self.book.append(order.project_id, now, line)
                changed = True
        return _result(compared, explained, register, pages.strange, changed)

    def _register(self, order: ReportOrder, zone: ZoneInfo) -> _Register:
        source = self.open_source(order.folder)
        routine = routine_of(source, (order.project_id, order.account_id))
        account = (routine.handle, routine.account_id)
        excluded: list[dict[str, Any]] = []
        entries = [
            e
            for _, raw, e in register_of(source, legacy.QUEUE, legacy.queue_entry, excluded)
            if not legacy.of_another_account(raw, *account)
        ]
        # A line of the queue that cannot be read takes a text away, which shows by itself. But
        # it may name something that went out.
        written = source.data(legacy.QUEUE)
        links = {
            str(line["enlace"])
            for e in excluded
            if isinstance(written, list)
            and isinstance(line := written[int(e["source"].rpartition("#")[2])], dict)
            and line.get("enlace")
            and not legacy.of_another_account(line, *account)
        }
        excluded.clear()
        found = register_of(source, legacy.PUBLISHED, legacy.publication, excluded)
        if source.data(legacy.PUBLISHED) is None:
            # Without it every day in which mcc does nothing would look clean.
            raise CommandError(
                LEGACY_SOURCE_INVALID,
                f"Falta {legacy.PUBLISHED} en la carpeta antigua.",
                "Sin el registro no se puede comparar nada.",
                details={"file": legacy.PUBLISHED, "reason": "missing_file"},
            )
        posts: dict[str, list[rules.Post]] = {}
        problems: dict[str, set[str]] = {}
        # The day of each line of the register; None if it says none.
        days: dict[int, str | None] = {int(e["source"].rpartition("#")[2]): None for e in excluded}
        records = [
            (number, record)
            for number, raw, record in found
            if not legacy.of_another_account(raw, *account)
        ]
        for number, record in records:
            moment = queue.instant(record.when)
            if moment is None:
                days[number] = _only_day(record.when)
                if (only := days[number]) is not None:
                    problems.setdefault(only, set()).add(_UNTIMED)
                continue
            moment = moment.astimezone(zone)
            day = days[number] = moment.date().isoformat()
            if record.state != "publicado":
                if _confirmed(record, [r for _, r in records]):
                    continue
                problems.setdefault(day, set()).add(_UNCONFIRMED)
            post = rules.Post(record.url, record.sha256, _text(source, record, entries), moment)
            # The same line twice is one publication.
            if post not in posts.setdefault(day, []):
                posts[day].append(post)
        always = set()
        contradicted: list[str] = []
        if links - {r.url for _, r in records}:
            always.add(_CONTRADICTED)
        for entry in entries:
            only = _day_in(entry.when, zone)
            if not entry.published or _recorded(entry, only, [r for _, r in records], zone):
                continue
            if only is None:
                always.add(_CONTRADICTED)
            else:
                contradicted.append(only)
        unplaced = tuple(_gaps(days))
        return _Register(posts, problems, frozenset(always), unplaced, tuple(contradicted))


def _only_day(written: str | None) -> str | None:
    try:
        return None if written is None else date.fromisoformat(written).isoformat()
    except ValueError:
        return None


def _day_in(written: str | None, zone: ZoneInfo) -> str | None:
    moment = queue.instant(written)
    if moment is None:
        return _only_day(written)
    return moment.astimezone(zone).date().isoformat()


def _gaps(days: Mapping[int, str | None]) -> list[tuple[str | None, str | None]]:
    """Where each line without a day may be: the register is only ever added to."""
    ordered = [days[number] for number in sorted(days)]
    found = []
    for place, day in enumerate(ordered):
        if day is None:
            before = [d for d in ordered[:place] if d is not None]
            after = [d for d in ordered[place + 1 :] if d is not None]
            low, high = max(before, default=None), min(after, default=None)
            # With its dates out of order nothing bounds it.
            broken = low is not None and high is not None and low > high
            found.append((None, None) if broken else (low, high))
    return found


def _confirmed(record: legacy.Publication, records: Sequence[legacy.Publication]) -> bool:
    """Whether another line says that the same send went out."""
    return record.container is not None and any(
        r.state == "publicado" and (r.container, r.sha256) == (record.container, record.sha256)
        for r in records
    )


def _recorded(
    entry: legacy.QueueEntry,
    due: str | None,
    records: Sequence[legacy.Publication],
    zone: ZoneInfo,
) -> bool:
    def same(record: legacy.Publication) -> bool:
        # The file may have gone out twice, each time with its link.
        if entry.url and record.url:
            return record.url == entry.url
        # Without the links, one of before it was due is another publication.
        sent = _day_in(record.when, zone)
        early = due is not None and sent is not None and sent < due
        return _of_the_file(entry, record) and not early

    return any(same(r) for r in records)


def _of_the_file(entry: legacy.QueueEntry, record: legacy.Publication) -> bool:
    return (
        record.file is not None
        and entry.video is not None
        and entry.video.rsplit("/", 1)[-1] == record.file
    )


def _text(
    source: LegacySource, record: legacy.Publication, entries: Sequence[legacy.QueueEntry]
) -> str | None:
    """The text that the old system sent: the one its queue names for that file."""
    found = [e for e in entries if record.url is not None and e.url == record.url]
    found = found or [e for e in entries if _of_the_file(e, record)]
    if len(found) != 1:
        return None
    text, _ = text_of(source, found[0].text)
    return text


def _days(since: str | None, lines: Sequence[Mapping[str, Any]], today: date) -> list[str]:
    """From the first one to yesterday: today has not ended."""
    if since is not None:
        try:
            first = date.fromisoformat(since)
        except ValueError:
            first = None
        if first is None or first.isoformat() != since:
            raise CommandError(
                USAGE_ERROR, "`--since` no es una fecha.", "Escríbela como `2026-12-31`."
            )
    elif lines:
        first = date.fromisoformat(min(x["day"] for x in lines))
    else:
        return []
    return [(first + timedelta(n)).isoformat() for n in range(max(0, (today - first).days))]


def _compared(
    day: str,
    lines: Sequence[Mapping[str, Any]],
    times: Sequence[str],
    register: _Register,
) -> tuple[rules.Rehearsed, list[str], list[rules.Difference]]:
    ours = rules.rehearsed([x for x in lines if x["day"] == day], times)
    problems = list(ours.problems)
    problems += register.doubts(day)
    theirs = register.posts.get(day, [])
    return ours, problems, rules.differences(day, ours.posts, theirs, ours.again)


def _result(
    compared: Sequence[tuple[str, rules.Rehearsed, list[str], list[rules.Difference]]],
    explained: Mapping[str, Mapping[str, Any]],
    register: _Register,
    strange: Sequence[str],
    changed: bool,
) -> CommandResult:
    days, statuses = [], []
    for day, ours, problems, found in compared:
        status = rules.status_of(problems, found, explained)
        statuses.append(status)
        days.append(
            {
                "day": day,
                "status": status.value,
                "problems": problems,
                "mcc": [p.document() for p in ours.posts],
                "legacy": [p.document() for p in register.posts.get(day, [])],
                "differences": [_shown(d, explained.get(d.id)) for d in found],
                "impediments": list(ours.impediments),
                "left_out": [dict(x) for x in ours.left_out],
            }
        )
    clean = rules.clean_days(statuses)
    data = {"changed": changed, "clean_days": clean, "days": days}
    warnings = [
        WarningInfo("SHADOW_FILE_IGNORED", f"No se ha leído {name}: no es del ensayo.")
        for name in strange
    ]
    if register.unplaced:
        said = f"El registro antiguo tiene {len(register.unplaced)} línea(s) sin fecha o ilegibles."
        warnings.append(WarningInfo("LEGACY_REGISTER_UNREADABLE", said))
    text = "\n".join([*(_told(d) for d in days), f"Días limpios seguidos: {clean}."])
    return CommandResult(data=data, text=text, warnings=tuple(warnings), executed=changed)


def _shown(difference: rules.Difference, why: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        "id": difference.id,
        "kind": difference.kind.value,
        "mcc": None if difference.mcc is None else difference.mcc.document(),
        "legacy": None if difference.legacy is None else difference.legacy.document(),
        "explanation": None
        if why is None
        else {k: why[k] for k in ("reason", "actor", "explained_at")},
    }


_NAMES: Final = {
    "clean": "limpio",
    "explained": "explicado",
    "different": "con diferencias",
    "incomplete": "incompleto",
}
_KINDS: Final = {
    "only_mcc": "solo publicaría mcc",
    "only_legacy": "solo publicó la rutina antigua",
    "video": "otro vídeo",
    "text": "otro texto",
    "time": "otra hora",
    "repeated": "mcc lo repetiría",
}


def _told(day: Mapping[str, Any]) -> str:
    parts = [f"{day['day']}: {_NAMES[day['status']]}"]
    parts += day["problems"]
    for d in day["differences"]:
        sides = [None if d[k] is None else d[k]["at"][11:16] for k in ("mcc", "legacy")]
        hours = " / ".join(x or "nada" for x in sides)
        said = f"{_KINDS[d['kind']]} (mcc {hours} antiguo) {d['id']}"
        parts.append(said if d["explanation"] is None else f"{said}, explicada")
    return "; ".join(parts)
