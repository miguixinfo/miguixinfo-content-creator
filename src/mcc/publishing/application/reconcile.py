"""`mcc publish reconcile`: closing what nobody knows whether it went out (story 5.4, AD-14).

It never publishes. Only the account, or a person, says how a doubtful send ended.
"""

import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from mcc.publishing.application.credential import Rejected, Use, target_of
from mcc.publishing.application.draft import Codec, Order
from mcc.publishing.application.ports import Publisher, Sent, Target, UploadFailed
from mcc.publishing.application.queue import Queue
from mcc.publishing.domain.publication import (
    ATTEMPT_LIFE,
    FAILED,
    PUBLISHED,
    UNKNOWN,
    Status,
    dead_closed,
    text_problem,
)
from mcc.publishing.domain.queue import Entry
from mcc.shared.api import (
    AUTH_REJECTED,
    INVALID_TRANSITION,
    NOT_THE_RUNNER,
    PUBLICATION_INVALID,
    PUBLICATION_NOT_FOUND,
    PUBLICATION_UNKNOWN,
    REVISION_CONFLICT,
    SEND_IN_PROGRESS,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import ProjectChange, TextStore, sync_warnings

# How many of the last ones of the account it looks at: a doubt may be some days old.
LAST: Final = 50
# How far the clocks of a machine and of the network may be.
SLACK: Final = timedelta(minutes=5)
# How soon after the order a post with another text is taken for it.
NEAR: Final = timedelta(minutes=5)
_OF_ANOTHER: Final = (
    "Está en la cuenta una publicación con ese texto, pero puede ser de otro envío en duda. "
    "Concilia antes ese."
)


@dataclass(frozen=True)
class Closed:
    """The abandoned attempts that a run closed."""

    publications: list[dict[str, Any]]
    warnings: tuple[WarningInfo, ...]


@dataclass(frozen=True)
class _Seen:
    post: Sent | None
    # Why it may be out all the same: then nobody can say that it is not.
    doubt: str | None = None


@dataclass(frozen=True)
class Reconciling:
    queue: Queue
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec
    publisher: Publisher
    # Stops the account if the network rejected its credential.
    rejected: Rejected
    # The video is no longer a reserve, if it was: (project, video, actor, request).
    spend: Callable[[str, str, Actor, str], tuple[WarningInfo, ...]]
    now: Callable[[], datetime]

    def close_dead(self, account_id: str, actor: Actor, request_id: str) -> Closed:
        """E05-REQ-07.4. It uses no network."""
        closed: list[dict[str, Any]] = []
        warnings: tuple[WarningInfo, ...] = ()
        for entry in self.queue.entries(account_id):
            publication = dict(entry.publication)
            after = dead_closed(publication, self.now())
            if not entry.own_file or after == publication:
                continue
            order = Order(
                entry.project_id, publication["video_id"], account_id, actor, request_id, False
            )
            try:
                warnings += self._save(order, publication, after)
            except CommandError as error:
                # One that cannot be written, as in an archived project, does not stop the rest.
                name = publication["publication_id"]
                said = f"No se ha podido cerrar el intento abandonado de {name}: {error.message}"
                warnings += (WarningInfo("ATTEMPT_NOT_CLOSED", said),)
                continue
            fields = ("publication_id", "video_id", "status")
            closed.append({"project_id": entry.project_id, **{n: after[n] for n in fields}})
        return Closed(closed, warnings)

    def reconcile(self, order: Order, not_published: bool, source: str | None) -> CommandResult:
        """`order.dry_run` is the lack of `--execute`: then neither network nor writing."""
        _require_source(not_published, source)
        account = self.queue.account(order.account_id)
        entries = self.queue.entries(order.account_id)
        before = _publication(entries, order)
        data: dict[str, Any] = {"changed": False, "publication": _shown(before), "plan": None}
        status = before["status"]
        if status != Status.PUBLISHING:
            return _settled(before, not_published, data)
        after = dead_closed(before, self.now())
        if any(a["outcome"] == "pending" for a in after["attempts"]):
            raise CommandError(
                SEND_IN_PROGRESS,
                "El envío todavía puede estar en curso.",
                "Espera a que pasen 60 minutos desde que empezó.",
                details={"publication_id": before["publication_id"]},
                data=data,
            )
        if order.dry_run:
            data["plan"] = {"closes_abandoned": after != before, "asks_the_account": True}
            return CommandResult(data=data, text="No se ha mirado ni escrito nada.")
        role = self.queue.host_role()
        if role != account.runner:
            raise CommandError(
                NOT_THE_RUNNER,
                f"«{order.account_id}» la concilia la máquina `{account.runner}`.",
                "Repite la orden en ella, con `MCC_HOST_ROLE` declarado.",
                details={"runner": account.runner, "host_role": role},
                data=data,
            )
        target = target_of(account)
        try:
            seen = self._look(target, entries, after)
        except UploadFailed as failure:
            use = Use(target, order.account_id, order.project_id, order.actor, order.request_id)
            error = self.rejected(failure.error, use)
            how = error.hint if error.code == AUTH_REJECTED else "Repite la orden más tarde."
            raise CommandError(
                error.code,
                f"{error.message} No se ha podido mirar en la cuenta.",
                f"La publicación sigue en duda. {how}",
                details=error.details,
                data=data,
            ) from None
        if seen.post is not None:
            final = _went_out(after, seen.post, self.now())
            text = f"Está en la cuenta: {seen.post.url or seen.post.post_id}."
            source = None
        elif seen.doubt is None and after["status"] == Status.FAILED:
            final, source = after, None
            text = "El envío se cortó antes de la orden de publicar y no está en la cuenta."
        elif seen.doubt is None and not_published:
            self._require_settled(after, data)
            final = _did_not(after)
            text = "No está en la cuenta y consta quién lo confirma: no salió."
        else:
            warnings: tuple[WarningInfo, ...] = ()
            if after != before and after["status"] == Status.PUBLISHING:
                warnings = self._save(order, before, after)
                data |= {"changed": True, "publication": _shown(after)}
            hint = "No la repitas. Mira en la cuenta qué publicación es."
            if seen.doubt is None:
                hint = (
                    "Si alguien ha comprobado que no salió, repite con `--not-published --source`."
                )
            raise CommandError(
                PUBLICATION_UNKNOWN,
                f"{seen.doubt or 'No aparece en la cuenta.'} La publicación sigue en duda.",
                hint,
                details={"looked_at": LAST, "warnings": [w.code for w in warnings]},
                data=data,
            )
        warnings = self._save(order, before, final, source)
        if final["status"] == Status.PUBLISHED:
            warnings += self.spend(order.project_id, order.video_id, order.actor, order.request_id)
        data |= {"changed": True, "publication": _shown(final)}
        return CommandResult(data=data, text=text, warnings=warnings, executed=True)

    def _require_settled(self, publication: Mapping[str, Any], data: dict[str, Any]) -> None:
        """The network may still be publishing it after somebody has looked."""
        since = _since(publication)
        if since is not None and self.now() - since <= ATTEMPT_LIFE:
            raise CommandError(
                SEND_IN_PROGRESS,
                "Todavía puede aparecer en la cuenta.",
                "Espera a que pasen 60 minutos desde la orden de publicar y vuelve a mirar.",
                details={"publication_id": publication["publication_id"]},
                data=data,
            )

    def _look(
        self,
        target: Target,
        entries: Sequence[Entry],
        publication: Mapping[str, Any],
    ) -> _Seen:
        """What the account says of this publication.

        A post of another publication is not this one, though its text is the same.
        """
        attempts = publication["attempts"]
        last = attempts[-1] if attempts else {"remote_handle": None, "commit_started_at": None}
        since = _since(publication)
        recent = self.publisher.find_recent(target, LAST)
        known = {e.publication["post_id"] for e in entries}
        unknown = [post for post in recent.posts if post.post_id not in known]
        same = [post for post in unknown if _same_text(post.caption, publication["caption"])]
        others = [
            e.publication
            for e in entries
            if e.publication["publication_id"] != publication["publication_id"]
            and e.publication["status"] == Status.PUBLISHING
        ]
        # When the others in doubt with the same text began, if they may have been ordered.
        rivals = [
            began
            for other in others
            if _same_text(publication["caption"] or "", other["caption"])
            and (began := _since(other)) is not None
        ]
        if since is None:
            if same and rivals:
                return _Seen(None, _OF_ANOTHER)
            return _Seen(same[0] if same else None)
        later = [post for post in same if post.at is not None and post.at >= since - SLACK]
        mine = [post for post in later if not _may_be_of_another(post, since, rivals)]
        if mine:
            return _Seen(min(mine, key=lambda post: post.at or since))
        if later:
            return _Seen(None, _OF_ANOTHER)
        if any(post.at is None for post in same):
            return _Seen(None, "Hay una publicación con ese texto y sin hora: puede ser esta.")
        handle = last["remote_handle"]
        if handle is not None and self.publisher.was_published(target, handle):
            # It is out with another text: only one that came just after can be it.
            near = [
                post
                for post in unknown
                if post.at is not None
                and since - SLACK <= post.at <= since + NEAR
                and not any(_same_text(post.caption, other["caption"]) for other in others)
            ]
            doubt = "La red dice que salió, pero no se sabe cuál es."
            return _Seen(near[0]) if len(near) == 1 else _Seen(None, doubt)
        if recent.more and all(post.at is None or post.at > since for post in recent.posts):
            return _Seen(None, "Las últimas de la cuenta son todas posteriores a la orden.")
        return _Seen(None)

    def _save(
        self,
        order: Order,
        before: Mapping[str, Any],
        after: dict[str, Any],
        source: str | None = None,
    ) -> tuple[WarningInfo, ...]:
        name = f"{order.account_id}.json"
        store = self.folder(order.project_id, order.video_id, True)
        content = store.read(name)
        if content is None or self.codec.parse(name, content) != before:
            raise CommandError(
                REVISION_CONFLICT,
                "La publicación ha cambiado mientras se comprobaba.",
                "Repite la orden.",
            )
        written = store.write(name, self.codec.dump(name, after), content)
        events = {Status.PUBLISHED: PUBLISHED, Status.FAILED: FAILED}
        change = ProjectChange(
            events.get(Status(after["status"]), UNKNOWN),
            after["publication_id"],
            before["status"],
            after["status"],
            order.actor,
            order.request_id,
            reason=after["attempts"][-1]["error"] if after["attempts"] else None,
            source=source,
        )
        try:
            noted = self.note(order.project_id, change)
        except CommandError as error:
            # The manifest rules (E02-REQ-06.2).
            noted = (WarningInfo("EVENT_NOT_RECORDED", error.message),)
        return (*sync_warnings(written), *noted)


def _require_source(not_published: bool, source: str | None) -> None:
    if not_published != (source is not None):
        raise CommandError(
            USAGE_ERROR,
            "`--not-published` y `--source` van juntos.",
            "Indica en `--source` el mensaje en el que alguien confirma que no salió.",
        )
    if source is not None and (not source.strip() or text_problem(source)):
        raise CommandError(
            PUBLICATION_INVALID,
            "`source` está vacío o no se puede guardar.",
            "Indica la referencia al mensaje de Miguel.",
            details={"field": "source"},
        )


def _publication(entries: Sequence[Entry], order: Order) -> dict[str, Any]:
    for entry in entries:
        publication = dict(entry.publication)
        own = (entry.project_id, publication["video_id"]) == (order.project_id, order.video_id)
        if entry.own_file and own and publication["account_id"] == order.account_id:
            return publication
    raise CommandError(
        PUBLICATION_NOT_FOUND,
        "El vídeo no tiene una publicación para esa cuenta.",
        "Revisa el vídeo, el proyecto y la cuenta.",
    )


def _settled(
    publication: Mapping[str, Any], not_published: bool, data: dict[str, Any]
) -> CommandResult:
    status = Status(publication["status"])
    ended = [Status.FAILED] if not_published else [Status.FAILED, Status.PUBLISHED, Status.MEASURED]
    if status in ended:
        return CommandResult(data=data, text=f"Ya estaba cerrada, en {status.value}.")
    raise CommandError(
        INVALID_TRANSITION,
        f"Una publicación en {status.value} no está en duda.",
        "Solo se concilia lo que está en `publishing`.",
        details={"from": status.value},
        data=data,
    )


def _since(publication: Mapping[str, Any]) -> datetime | None:
    """The first moment when that send could be in the account; None if nobody ordered it, as
    when it was already there. An attempt cut before the order may have lost its note of it."""
    if not publication["attempts"]:
        return None
    last = publication["attempts"][-1]
    if last["commit_started_at"] is None and last["outcome"] == "unknown":
        return None
    return datetime.fromisoformat(last["commit_started_at"] or last["started_at"])


def _may_be_of_another(post: Sent, since: datetime, rivals: Sequence[datetime]) -> bool:
    """A post is of the last order before it, and the clocks may be a little apart."""
    if post.at is None:
        return True
    return any(
        (began > since and post.at >= began - SLACK) or abs(post.at - began) <= SLACK
        for began in rivals
    )


def _same_text(text: str, other: str | None) -> bool:
    return other is not None and comparable(text) == comparable(other)


def _went_out(publication: Mapping[str, Any], post: Sent, now: datetime) -> dict[str, Any]:
    attempts = list(publication["attempts"])
    moment = now.isoformat()
    if attempts:
        moment = attempts[-1]["commit_started_at"] or attempts[-1]["started_at"]
        attempts[-1] = attempts[-1] | {"outcome": "published", "error": None}
    return {
        **publication,
        "status": Status.PUBLISHED.value,
        "attempts": attempts,
        "post_id": post.post_id,
        "url": post.url,
        "published_at": moment if post.at is None else post.at.isoformat(),
    }


def _did_not(publication: Mapping[str, Any]) -> dict[str, Any]:
    said = "Una persona confirmó que no salió."
    attempts = [
        a if a["outcome"] == "rejected" else a | {"outcome": "rejected", "error": said}
        for a in publication["attempts"]
    ]
    return {**publication, "status": Status.FAILED.value, "attempts": attempts}


def _shown(publication: Mapping[str, Any]) -> dict[str, Any]:
    fields = ("publication_id", "video_id", "status", "post_id", "url", "published_at")
    attempts = publication["attempts"]
    last = attempts[-1] if attempts else None
    return {**{name: publication[name] for name in fields}, "attempt": last}


def comparable(text: str) -> str:
    """The network may give the spaces and the accents of a text back in another form."""
    return " ".join(unicodedata.normalize("NFC", text).split())
