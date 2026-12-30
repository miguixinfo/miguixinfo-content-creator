"""`mcc queue list` and the plan of `mcc queue tick` (story 5.4).

Neither contacts a network nor writes.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.publishing.application.draft import Codec
from mcc.publishing.application.preflight import MISMATCH, Examination
from mcc.publishing.domain.publication import VIDEO_ID_PATTERN, dead_closed, taken_back, too_late
from mcc.publishing.domain.queue import (
    DEFAULT_PER_DAY,
    Entry,
    began_after,
    day_of,
    in_progress,
    is_due,
    local_time,
    queued,
    sending,
    sent_on,
    undated,
)
from mcc.shared.api import (
    MANIFEST_INVALID,
    PROJECT_NOT_FOUND,
    VIDEO_NOT_FOUND,
    CommandError,
    CommandResult,
)
from mcc.workspace.api import AccountPublishing, Impediment, StoredPublications

NOT_THE_RUNNER: Final = "not_the_runner"
DAILY_LIMIT: Final = "daily_limit_reached"
IN_PROGRESS: Final = "send_in_progress"


def _stopping(account: AccountPublishing) -> list[dict[str, str]]:
    found = []
    if not account.enabled:
        code = Impediment.ACCOUNT_DISABLED.value
        found.append({"code": code, "detail": "la publicación está apagada"})
    if account.credential_status == "invalid":
        code = Impediment.CREDENTIAL_INVALID.value
        found.append({"code": code, "detail": "la red rechazó su credencial"})
    return found


@dataclass(frozen=True)
class Turn:
    """What a run would do now."""

    account: AccountPublishing
    facts: dict[str, Any]
    # The ones with an attempt that has not ended.
    open: list[Entry]
    # The ones left halfway by a process that died.
    abandoned: list[Entry]
    # The ones too late to go out, as they are stored.
    expired: list[Entry]
    # The due one, or None, and what was found in it.
    chosen: Entry | None
    found: Examination | None
    # The impediments of the account, apart from those of the publication.
    own: list[dict[str, str]]

    def plan(self) -> dict[str, Any]:
        if self.chosen is None or self.found is None:
            own: list[dict[str, str]] = []
            if self.expired:
                # What would keep a run from taking them back.
                own = [i for i in self.own if i["code"] == NOT_THE_RUNNER]
                own += _stopping(self.account)
            return {"ready": False, "publication": None, "impediments": own, "violations": []}
        plan = self.found.document()
        plan["impediments"] = [*self.own, *plan["impediments"]]
        plan["ready"] = self.found.ready and not self.own
        plan["publication"] = _shown(self.chosen, self.account)
        return plan


@dataclass(frozen=True)
class Queue:
    # Raises for an account that does not exist or cannot be read.
    account: Callable[[str], AccountPublishing]
    # Every publication of every project.
    publications: Callable[[], StoredPublications]
    examine: Callable[[str, str, str], Examination]
    # None if this machine does not declare one: a default does not make it the one that sends.
    host_role: Callable[[], str | None]
    codec: Codec
    now: Callable[[], datetime]

    def list_queue(self, account_id: str) -> CommandResult:
        account, now = self.account(account_id), self.now()
        entries = self.entries(account_id)
        waiting = [_shown(e, account) | {"due": is_due(e, now)} for e in queued(entries)]
        unconfirmed = [_shown(e, account) for e in sending(entries)]
        data: dict[str, Any] = {
            "account": self._facts(account_id, account, entries, now),
            "items": waiting,
            "sending": unconfirmed,
        }
        lines = [
            f"{item['scheduled_at_local'] or item['scheduled_at']}  {item['project_id']}  "
            f"{item['video_id']}{'  (vencida)' if item['due'] else ''}"
            for item in waiting
        ]
        if unconfirmed:
            lines.append(f"Enviándose o sin confirmar: {len(unconfirmed)}.")
        return CommandResult(data=data, text="\n".join(lines) or "La cola está vacía.")

    def plan(self, account_id: str) -> CommandResult:
        """E05-REQ-04.1: what a run would send now, and everything that would stop it."""
        turn = self.turn(account_id)
        plan = turn.plan() | {
            "abandoned": [_shown(e, turn.account) for e in turn.abandoned],
            "expired": [_shown(e, turn.account) for e in turn.expired],
        }
        data: dict[str, Any] = {"changed": False, "account": turn.facts, "plan": plan}
        if turn.chosen is None:
            text = "No hay ninguna publicación vencida."
            if turn.expired:
                names = ", ".join(e.publication["publication_id"] for e in turn.expired)
                text += f" Han caducado y volverían a borrador: {names}."
            return CommandResult(data=data, text=text)
        name = turn.chosen.publication["publication_id"]
        if plan["ready"]:
            text = f"Saldría {name}. No se ha enviado nada."
        else:
            codes = [i["code"] for i in plan["impediments"]]
            codes += [v["rule"] for v in plan["violations"]]
            text = f"No saldría {name}: {', '.join(codes)}."
        return CommandResult(data=data, text=text)

    def turn(self, account_id: str) -> Turn:
        account, now = self.account(account_id), self.now()
        stored = self.entries(account_id)
        # As they will be once the abandoned attempts are closed, which a run does first.
        entries = [replace(e, publication=dead_closed(e.publication, now)) for e in stored]
        abandoned = [e for e, closed in zip(stored, entries, strict=True) if e != closed]
        # And once the expired ones are drafts again (E05-REQ-09.2).
        expired = _expired(entries, account, now)
        entries = [
            replace(e, publication=taken_back(e.publication)) if e in expired else e
            for e in entries
        ]
        facts = self._facts(account_id, account, entries, now)
        due = [e for e in queued(entries) if is_due(e, now)]
        chosen = due[0] if due else None
        unfinished = in_progress(entries)
        own = []
        if facts["host_role"] != account.runner:
            this = facts["host_role"]
            here = f"es `{this}`" if this else "no declara `MCC_HOST_ROLE`"
            detail = f"publica la máquina `{account.runner}` y esta {here}"
            own.append({"code": NOT_THE_RUNNER, "detail": detail})
        if unfinished:
            detail = f"no ha terminado {unfinished[0].publication['publication_id']}"
            own.append({"code": IN_PROGRESS, "detail": detail})
        if facts["sent_today"] is not None and facts["sent_today"] >= facts["max_per_day"]:
            detail = (
                f"hoy salieron o pudieron salir {facts['sent_today']} de {facts['max_per_day']}"
            )
            own.append({"code": DAILY_LIMIT, "detail": detail})
        found = None if chosen is None else self._examined(chosen, account_id)
        return Turn(account, facts, unfinished, abandoned, expired, chosen, found, own)

    def expired(self, account_id: str) -> list[Entry]:
        """What is too late to go out on its own. Nothing else is looked into."""
        return _expired(self.entries(account_id), self.account(account_id), self.now())

    def taken_from(
        self,
        account_id: str,
        project_id: str,
        publication: Mapping[str, Any],
        attempt: Mapping[str, Any],
    ) -> str | None:
        """What stops that open attempt because of the other sends of the account, if anything.

        Of two attempts at once the first one goes on, so that they do not stop each other.
        """
        account, now = self.account(account_id), self.now()
        others = [
            replace(e, publication=dead_closed(e.publication, now))
            for e in self.entries(account_id)
            if (e.project_id, e.publication["publication_id"], e.publication["video_id"])
            != (project_id, publication["publication_id"], publication["video_id"])
        ]
        open_ones = in_progress(others)
        if any(not began_after(e, attempt) for e in open_ones):
            return IN_PROGRESS
        if account.timezone is None:
            return DAILY_LIMIT
        zone = ZoneInfo(account.timezone)
        limit = DEFAULT_PER_DAY if account.max_per_day is None else account.max_per_day
        settled = [e for e in others if e not in open_ones]
        return DAILY_LIMIT if sent_on(settled, day_of(now, zone), zone) >= limit else None

    def entries(self, account_id: str) -> list[Entry]:
        """One that cannot be read stops the queue: it could be of this account (INV-7)."""
        found = []
        for stored in self.publications().files:
            document = self.codec.parse(stored.path, stored.content)
            own_file = stored.path.replace("\\", "/").rsplit("/", 1)[-1] == f"{account_id}.json"
            if own_file or document["account_id"] == account_id:
                if not re.fullmatch(VIDEO_ID_PATTERN, document["video_id"]):
                    # The value is not repeated: it is free text.
                    raise CommandError(
                        MANIFEST_INVALID,
                        f"`video_id` de «{stored.path}» no es el de un vídeo.",
                        "Corrige el archivo a mano; mcc no lo ha cambiado.",
                        details={"path": stored.path},
                    )
                found.append(Entry(stored.project_id, own_file, document))
        return found

    def _examined(self, chosen: Entry, account_id: str) -> Examination:
        publication = chosen.publication
        wrong = (MISMATCH, "el archivo de la cola no es el de ese vídeo y esa cuenta")
        try:
            found = self.examine(chosen.project_id, publication["video_id"], account_id)
        except CommandError as error:
            if error.code not in (PROJECT_NOT_FOUND, VIDEO_NOT_FOUND):
                raise
            return Examination((wrong,), (), None)
        # Without one, what it found already says why.
        if found.publication is None or found.publication == publication:
            return found
        # Another file answered for that video, or this one changed meanwhile.
        return Examination((wrong, *found.impediments), found.violations, found.publication)

    def _facts(
        self, account_id: str, account: AccountPublishing, entries: list[Entry], now: datetime
    ) -> dict[str, Any]:
        sent = None
        if account.timezone is not None:
            zone = ZoneInfo(account.timezone)
            sent = sent_on(entries, day_of(now, zone), zone)
        limit = account.max_per_day
        return {
            "account_id": account_id,
            "enabled": account.enabled,
            "runner": account.runner,
            "host_role": self.host_role(),
            "max_per_day": DEFAULT_PER_DAY if limit is None else limit,
            # Null while the time zone of the account does not exist.
            "sent_today": sent,
            # Sent on a day that nobody knows: they are not in `sent_today`.
            "sent_undated": undated(entries),
        }


def _expired(entries: list[Entry], account: AccountPublishing, now: datetime) -> list[Entry]:
    limit = account.stale_after_h
    return [
        e
        for e in queued(entries)
        if too_late(e.publication["scheduled_at"], limit, now) is not None
    ]


def _shown(entry: Entry, account: AccountPublishing) -> dict[str, Any]:
    publication = entry.publication
    local = None
    if account.timezone is not None and publication["scheduled_at"] is not None:
        moment = local_time(publication["scheduled_at"], ZoneInfo(account.timezone))
        local = None if moment is None else moment.isoformat()
    fields = ("publication_id", "video_id", "status", "scheduled_at")
    return {
        "project_id": entry.project_id,
        **{name: publication[name] for name in fields},
        "scheduled_at_local": local,
    }
