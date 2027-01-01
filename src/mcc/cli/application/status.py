"""`mcc status`: what waits in a project and what is in red (story 5.8, INV-11.9)."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any

from mcc.shared.api import CommandError, CommandResult

LATE = "publication_late"
UNCONFIRMED = "publication_unconfirmed"
FAILED = "publication_failed"
COPY = "publication_copy"
UNMEASURABLE = "publication_unmeasurable"
STOPPED = "account_stopped"
SPEND = "spend_unreliable"
# A part that could not be looked at: never taken for good.
UNREADABLE = "unreadable"

_ELSEWHERE = "Lo impide un archivo de otro proyecto de la cuenta."

_TOLD: Mapping[str, str] = {
    LATE: "su hora ya pasó y sigue en la cola",
    UNCONFIRMED: "se envió, o pudo enviarse, y no consta el resultado",
    FAILED: "la red no la aceptó: no ha salido y no volverá a la cola sola",
    COPY: "hay dos copias del archivo de la publicación y no se sabe cuál vale",
    UNMEASURABLE: "no se puede medir",
    STOPPED: "la red rechazó su credencial",
    SPEND: "el libro de gasto tiene líneas en duda: no se puede gastar",
    "store_paused": "el almacén está en pausa",
    "project_paused": "el proyecto está en pausa",
    "project_archived": "el proyecto está archivado",
}


@dataclass(frozen=True)
class Sections:
    """What each module says. Read only, and no network."""

    # Raises if there is no such project.
    project: Callable[[str], Mapping[str, Any]]
    store_paused: Callable[[], bool]
    # `credential_status` of an account.
    credential: Callable[[str], str]
    queue: Callable[[str], Mapping[str, Any]]
    measurements: Callable[[str], Mapping[str, Any]]
    spend: Callable[[str], Mapping[str, Any]]


def report_status(sections: Sections, project_id: str) -> CommandResult:
    project = sections.project(project_id)
    alerts: list[dict[str, Any]] = []

    def told(code: str, account_id: str | None = None, **more: Any) -> None:
        alert = {"code": code, "account_id": account_id, "publication_id": None, "video_id": None}
        alerts.append(alert | {"detail": _TOLD.get(code, code)} | more)

    def asked[T](what: str, account_id: str | None, ask: Callable[[], T]) -> T | None:
        try:
            return ask()
        except CommandError as error:
            said = f"{what}: {error.code}. "
            said += _ELSEWHERE if _of_another(error, project_id) else error.message
            told(UNREADABLE, account_id, detail=said)
            return None

    # A pause stops everything, so it does not depend on what else can be read.
    if sections.store_paused():
        told("store_paused")
    if project["status"] != "active":
        told(f"project_{project['status']}")

    accounts = []
    for name in project["accounts"]:
        account_id = str(name)
        credential = asked("cuenta", account_id, partial(sections.credential, account_id))
        queue = asked("cola", account_id, partial(sections.queue, account_id))
        measured = asked("mediciones", account_id, partial(sections.measurements, account_id))
        if credential == "invalid":
            told(STOPPED, account_id)
        shown = _account(account_id, credential, project_id, queue, measured)
        for code, items in (
            (LATE, [i for i in shown["queue"] or () if i["due"]]),
            (UNCONFIRMED, shown["sending"] or ()),
            (FAILED, shown["failed"] or ()),
            (COPY, shown["copies"] or ()),
        ):
            for item in items:
                ids = {k: item[k] for k in ("publication_id", "video_id")}
                told(code, account_id, **ids)
        for failure in shown["measurements_failed"]:
            detail = f"mediciones: {failure['code']}. {failure['detail']}"
            ids = {k: failure[k] for k in ("publication_id", "video_id")}
            told(UNREADABLE, account_id, **ids, detail=detail)
        for post in shown["unmeasurable"]:
            ids = {k: post[k] for k in ("publication_id", "video_id")}
            told(UNMEASURABLE, account_id, **ids, detail=f"no se puede medir: {post['reason']}")
        accounts.append(shown)

    spend = asked("gasto", None, partial(sections.spend, project_id))
    if spend is not None and spend["problems"]:
        told(SPEND)
    data = {
        "project_id": project_id,
        "status": project["status"],
        "accounts": accounts,
        "spend": None if spend is None else spend["items"],
        "alerts": alerts,
    }
    return CommandResult(data=data, text=_text(data))


def _of_another(error: CommandError, project_id: str) -> bool:
    """INV-13: the queue is of the account, so another project may be what stops it."""
    path = str((error.details or {}).get("path", "")).replace("\\", "/")
    # The last one: the store may itself be in a folder with that name.
    named = re.findall(r"(?:^|/)projects/([^/]+)/", path)
    return bool(named) and named[-1] != project_id


def _account(
    account_id: str,
    credential: str | None,
    project_id: str,
    queue: Mapping[str, Any] | None,
    measured: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Only what is of the project: an account may be of several (INV-13)."""

    def own(items: Any) -> list[dict[str, Any]]:
        return [dict(i) for i in items if i["project_id"] == project_id]

    return {
        "account_id": account_id,
        "enabled": None if queue is None else queue["account"]["enabled"],
        "credential_status": credential,
        # None is what could not be read, which is not an empty one.
        "queue": None if queue is None else own(queue["items"]),
        "sending": None if queue is None else own(queue["sending"]),
        "failed": None if queue is None else own(queue["failed"]),
        "copies": None if queue is None else own(queue["copies"]),
        "measurements": None if measured is None else own(measured["plan"]["measures"]),
        "measurements_failed": [] if measured is None else own(measured["failed"]),
        "unmeasurable": [] if measured is None else own(measured["unmeasurable"]),
    }


def _text(data: Mapping[str, Any]) -> str:
    lines = []
    for a in data["alerts"]:
        where = " ".join(x for x in (a["account_id"], a["publication_id"]) if x)
        lines.append(f"EN ROJO  {where + ': ' if where else ''}{a['detail']}")
    if not lines:
        lines.append("Nada en rojo.")
    for account in data["accounts"]:
        state = {True: "encendida", False: "apagada", None: "sin leer"}[account["enabled"]]
        counts = [
            f"{'?' if account[key] is None else len(account[key])} {word}"
            for key, word in (
                ("queue", "en cola"),
                ("sending", "sin confirmar"),
                ("measurements", "por medir"),
            )
        ]
        lines.append(f"{account['account_id']} ({state}): {', '.join(counts)}.")
        lines += [
            f"  {i['scheduled_at_local'] or i['scheduled_at']}  {i['video_id']}"
            for i in account["queue"] or ()
        ]
    for item in data["spend"] or ():
        lines.append(
            f"{item['provider']} ({item['unit']}): quedan {item['day']['remaining']} hoy y "
            f"{item['month']['remaining']} este mes."
        )
    return "\n".join(lines)
