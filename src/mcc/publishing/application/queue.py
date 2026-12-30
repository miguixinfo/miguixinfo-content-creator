"""`mcc queue list` and the plan of `mcc queue tick` (story 5.4, part a).

Neither contacts a network nor writes. Sending arrives with the next parts of the story.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.publishing.application.draft import Codec
from mcc.publishing.application.preflight import MISMATCH, Examination
from mcc.publishing.domain.publication import VIDEO_ID_PATTERN
from mcc.publishing.domain.queue import (
    DEFAULT_PER_DAY,
    Entry,
    day_of,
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
from mcc.workspace.api import AccountPublishing, StoredPublications

NOT_THE_RUNNER: Final = "not_the_runner"
DAILY_LIMIT: Final = "daily_limit_reached"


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
        entries = self._entries(account_id)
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
        account, now = self.account(account_id), self.now()
        entries = self._entries(account_id)
        facts = self._facts(account_id, account, entries, now)
        due = [e for e in queued(entries) if is_due(e, now)]
        data: dict[str, Any] = {"changed": False, "account": facts}
        if not due:
            nothing: dict[str, Any] = {
                "ready": False,
                "publication": None,
                "impediments": [],
                "violations": [],
            }
            return CommandResult(
                data=data | {"plan": nothing}, text="No hay ninguna publicación vencida."
            )
        chosen = due[0]
        found = self._examined(chosen, account_id)
        plan = found.document()
        own = []
        if facts["host_role"] != account.runner:
            this = facts["host_role"]
            here = f"es `{this}`" if this else "no declara `MCC_HOST_ROLE`"
            detail = f"publica la máquina `{account.runner}` y esta {here}"
            own.append({"code": NOT_THE_RUNNER, "detail": detail})
        if facts["sent_today"] is not None and facts["sent_today"] >= facts["max_per_day"]:
            detail = (
                f"hoy salieron o pudieron salir {facts['sent_today']} de {facts['max_per_day']}"
            )
            own.append({"code": DAILY_LIMIT, "detail": detail})
        plan["impediments"] = [*own, *plan["impediments"]]
        plan["ready"] = found.ready and not own
        plan["publication"] = _shown(chosen, account)
        if plan["ready"]:
            text = f"Saldría {chosen.publication['publication_id']}. No se ha enviado nada."
        else:
            codes = [i["code"] for i in plan["impediments"]]
            codes += [v["rule"] for v in plan["violations"]]
            text = f"No saldría {chosen.publication['publication_id']}: {', '.join(codes)}."
        return CommandResult(data=data | {"plan": plan}, text=text)

    def _entries(self, account_id: str) -> list[Entry]:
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
