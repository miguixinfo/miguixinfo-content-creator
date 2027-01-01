"""`mcc queue tick --execute`: one publication goes out, once (story 5.4, AD-14).

The attempt is written before anything is sent, and again just before the order to publish.
Until that order, whatever fails leaves the publication `failed`, as it is known that it did
not go out. From it on, only a clear answer of the network says what happened.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.publishing.application.credential import (
    Rejected,
    Use,
    stopped,
    target_of,
    with_warnings,
)
from mcc.publishing.application.draft import Codec
from mcc.publishing.application.expire import Retired
from mcc.publishing.application.ports import (
    CommitRejected,
    CommitUnknown,
    Target,
    UploadFailed,
    post_of,
)
from mcc.publishing.application.preflight import EXPIRED, Examination, refusal
from mcc.publishing.application.queue import DAILY_LIMIT, Queue, Turn
from mcc.publishing.application.reconcile import Closed, comparable
from mcc.publishing.application.reserve import Reserves, was_draft
from mcc.publishing.application.upload import Uploading
from mcc.publishing.domain.publication import FAILED, PUBLISHED, SCHEDULED, SENDING, UNKNOWN, Status
from mcc.publishing.domain.queue import day_of
from mcc.shared.api import (
    AUTH_REJECTED,
    AUTHORIZATION_REQUIRED,
    CONTENT_ROOT_NOT_WRITABLE,
    INVALID_TRANSITION,
    NOT_THE_RUNNER,
    PUBLICATION_UNKNOWN,
    REVISION_CONFLICT,
    SEND_IN_PROGRESS,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import (
    Impediment,
    ProjectChange,
    SendStatus,
    TextStore,
    Written,
    sync_warnings,
)

# What another machine may take to see an attempt (AD-14), and two minutes more for a post to
# appear on the account. The 360 s of INV-7.3 are provisional: SP-13 could not measure two
# machines. The upload counts in it.
SETTLE_S: Final = 480.0
# An attempt counts as dead after 60 minutes (E05-REQ-07.4): none gives the order so late that
# it could still be waiting for the answer by then, nor another machine not see it in time.
LAST_ORDER: Final = timedelta(minutes=50)
RECENT: Final = 10
# How many times it looks when something changes under its eyes, and tries to write an ending.
LOOKS: Final = 3
# So that a store with a delay takes away the note of the order before it is given.
NOTED_S: Final = 15.0
_ERROR_LENGTH: Final = 500


class _Abandoned(Exception):
    """The attempt is no longer the one of this process: nothing of it is touched."""


class _Seen(Exception):
    """The account may already have it. Its text is for whoever reads the attempt."""


@dataclass
class _Attempt:
    """The publication as this process left it."""

    project_id: str
    video_id: str
    account_id: str
    actor: Actor
    request_id: str
    store: TextStore
    content: bytes
    document: dict[str, Any]
    # What a write that failed was putting there: it may be there or not.
    doubtful: bytes | None = None
    changed: bool = False
    # For a reserve, the end of the empty day that it is for.
    until: datetime | None = None
    warnings: list[WarningInfo] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.account_id}.json"

    @property
    def last(self) -> dict[str, Any]:
        found: dict[str, Any] = self.document["attempts"][-1]
        return found


@dataclass(frozen=True)
class Sending:
    queue: Queue
    # The publication as it was before the attempt given: (project, video, account, attempt).
    examine: Callable[[str, str, str, str | None], Examination]
    # Whether the project and the store are paused, and nothing else.
    can_send: Callable[[str], SendStatus]
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec
    host: Callable[[str], str]
    new_attempt_id: Callable[[], str]
    # The bytes of a render, only if they are those of the hash: (project, video, render, sha256).
    content: Callable[[str, str, str, str], bytes]
    uploading: Uploading
    # Closes what a process that died left open in the account.
    close: Callable[[str, Actor, str], Closed]
    # Takes back what is too late to go out.
    retire: Callable[[str, Actor, str], Retired]
    reserves: Reserves
    # Stops the account if the network rejected its credential.
    rejected: Rejected
    now: Callable[[], datetime]

    def send(self, account_id: str, actor: Actor, request_id: str) -> CommandResult:
        self._require_this_machine(account_id)
        closed = self.close(account_id, actor, request_id)
        if (stop := stopped(account_id, self.queue.account(account_id))) is not None:
            closing = {"changed": bool(closed.publications), "closed": closed.publications}
            raise with_warnings(
                CommandError(
                    stop.code, stop.message, stop.hint, details=stop.details, data=closing
                ),
                closed.warnings,
            )
        retired = self.retire(account_id, actor, request_id)
        done: dict[str, Any] = {
            "changed": bool(closed.publications or retired.publications),
            "closed": closed.publications,
            "retired": retired.publications,
        }
        warnings = (*closed.warnings, *retired.warnings)
        try:
            result = self._run(account_id, actor, request_id, done)
        except CommandError as error:
            # What was done before it failed is told all the same.
            told = CommandError(
                error.code,
                error.message,
                error.hint,
                details=error.details,
                data={**done, **(error.data or {})},
                text=error.text,
                retryable=error.retryable,
            )
            raise with_warnings(told, warnings) from None
        return replace(
            result,
            text=(result.text or "") + _told(closed, retired),
            warnings=(*warnings, *result.warnings),
            executed=result.executed or done["changed"],
        )

    def _run(
        self, account_id: str, actor: Actor, request_id: str, done: dict[str, Any]
    ) -> CommandResult:
        turn = self.queue.turn(account_id)
        if not turn.gap:
            return self._due(turn, account_id, actor, request_id, done)
        # They are told whatever happens next.
        warnings: tuple[WarningInfo, ...] = ()
        try:
            turn, warnings = self.reserves.fill(turn, account_id, actor, request_id)
            result = self._due(turn, account_id, actor, request_id, done)
        except CommandError as error:
            raise with_warnings(error, warnings) from None
        return replace(result, warnings=(*warnings, *result.warnings))

    def _due(
        self, turn: Turn, account_id: str, actor: Actor, request_id: str, done: dict[str, Any]
    ) -> CommandResult:
        data = done | {"account": turn.facts, "plan": turn.plan()}
        if turn.open:
            open_one = turn.open[0].publication["publication_id"]
            raise CommandError(
                SEND_IN_PROGRESS,
                f"El envío de {open_one} no ha terminado.",
                "Espera a que termine; no lo repitas.",
                details={"publication_id": open_one},
                data=data,
            )
        if turn.chosen is None or turn.found is None:
            return CommandResult(data=data, text="No hay ninguna publicación vencida.")
        # Not a failure: another day it will go out.
        if any(i["code"] == DAILY_LIMIT for i in turn.own):
            text = "La cuenta ya ha llegado a su límite de hoy. No se ha enviado nada."
            return CommandResult(data=data, text=text)
        if not turn.found.ready:
            raise refusal(turn.found, [code for code, _ in turn.found.impediments], data)
        attempt, content = self._begin(turn, account_id, actor, request_id, data)
        try:
            return self._sent(attempt, turn, content, data)
        except CommandError as error:
            use = self._use(attempt, turn)
            raise self._told(self.rejected(error, use), attempt, data) from None

    def _require_this_machine(self, account_id: str) -> None:
        """Before reading anything else of the store (E05-REQ-04.5 and 04.6)."""
        account, role = self.queue.account(account_id), self.queue.host_role()
        if role != account.runner:
            raise CommandError(
                NOT_THE_RUNNER,
                f"En «{account_id}» solo publica la máquina `{account.runner}`.",
                "Repite la orden en ella, con `MCC_HOST_ROLE` declarado.",
                details={"runner": account.runner, "host_role": role},
            )
        if not account.enabled:
            raise CommandError(
                AUTHORIZATION_REQUIRED,
                f"«{account_id}» tiene la publicación apagada.",
                "Solo la enciende una decisión de Miguel.",
                details={"impediments": [Impediment.ACCOUNT_DISABLED.value]},
            )

    def _begin(
        self,
        turn: Turn,
        account_id: str,
        actor: Actor,
        request_id: str,
        data: dict[str, Any],
    ) -> tuple[_Attempt, bytes]:
        assert turn.chosen is not None
        project_id, chosen = turn.chosen.project_id, dict(turn.chosen.publication)
        video_id = chosen["video_id"]
        # INV-7.2: from here on these bytes are the video, whatever happens to the file.
        content = self.content(project_id, video_id, chosen["render_id"], chosen["sha256"])
        store = self.folder(project_id, video_id, True)
        name = f"{account_id}.json"
        stored = store.read(name)
        before = None if stored is None else self.codec.parse(name, stored)
        # A gap has no due publication of its own: what was chosen is a reserve, still a draft.
        if (
            stored is None
            or before is None
            or not (was_draft(before, chosen) if turn.gap else before == chosen)
        ):
            raise CommandError(
                REVISION_CONFLICT,
                "La publicación ha cambiado mientras se comprobaba.",
                "Repite la orden.",
            )
        attempt = _Attempt(
            project_id, video_id, account_id, actor, request_id, store, stored, chosen
        )
        attempt.until = self._end_of_day(turn) if turn.gap else None
        opened = {
            "attempt_id": self.new_attempt_id(),
            "host_id": self.host(project_id),
            "started_at": self.now().isoformat(),
            "remote_handle": None,
            "commit_started_at": None,
            "outcome": "pending",
            "error": None,
        }
        document = chosen | {
            "status": Status.PUBLISHING.value,
            "attempts": [*chosen["attempts"], opened],
        }
        try:
            self._write(attempt, document)
        except CommandError as error:
            # It may be there all the same, and nobody would close it.
            if _content_of(store, name) != attempt.doubtful:
                raise
            self._fail(attempt, error)
            raise self._told(error, attempt, data) from None
        if turn.gap:
            self._note(attempt, SCHEDULED, Status.DRAFT, Status.SCHEDULED)
        self._note(attempt, SENDING, Status.SCHEDULED)
        return attempt, content

    def _sent(
        self, attempt: _Attempt, turn: Turn, content: bytes, data: dict[str, Any]
    ) -> CommandResult:
        target = target_of(turn.account)
        try:
            handle = self._prepared(attempt, target, content)
        except _Abandoned:
            raise _abandoned() from None
        except _Seen as seen:
            self._doubt(attempt, str(seen))
            raise _unknown(str(seen)) from None
        except UploadFailed as failure:
            self._fail(attempt, failure.error)
            raise failure.error from None
        except CommandError as error:
            self._fail(attempt, error)
            raise
        try:
            post_id = self.uploading.publisher.commit(target, handle)
        except CommitRejected as rejection:
            self._fail(attempt, rejection.error)
            raise rejection.error from None
        except CommitUnknown as doubt:
            self._doubt(attempt, str(doubt))
            unknown = _unknown(str(doubt))
            if doubt.error is None or doubt.error.code != AUTH_REJECTED:
                raise unknown from None
            # Whether it went out is one thing, and that the credential no longer works another.
            stop = self.rejected(doubt.error, self._use(attempt, turn))
            raise CommandError(
                unknown.code,
                f"{unknown.message} {stop.message}",
                f"{unknown.hint} {stop.hint}",
                details=stop.details,
            ) from None
        self._published(attempt, post_id)
        self._link(attempt, self.uploading.publisher.link(target, post_id))
        ids = (attempt.project_id, attempt.video_id, attempt.actor, attempt.request_id)
        attempt.warnings += self.reserves.spend(*ids)
        return CommandResult(
            data=data | self._result(attempt) | {"changed": True},
            text=f"Publicada: {attempt.document['url'] or post_id}.",
            warnings=tuple(attempt.warnings),
            executed=True,
        )

    def _use(self, attempt: _Attempt, turn: Turn) -> Use:
        ids = (attempt.account_id, attempt.project_id, attempt.actor, attempt.request_id)
        return Use(target_of(turn.account), *ids)

    def _prepared(self, attempt: _Attempt, target: Target, content: bytes) -> str:
        """Everything until the order to publish, which only follows if this returns."""
        begun = self.uploading.clock()

        def still_allowed() -> None:
            self._require_own(attempt)
            self._require_allowed(attempt, target)

        handle, _ = self.uploading.upload(target, post_of(attempt.document), content, still_allowed)
        # INV-7.3. It counts from the last write: nothing is written in between, as that could
        # cover the attempt of another machine that this one does not see yet.
        while (left := SETTLE_S - (self.uploading.clock() - begun)) > 0:
            self.uploading.sleep(left)
        self._require_own(attempt)
        self._require_new(attempt, target)
        self._require_allowed(attempt, target)
        self._require_turn(attempt)
        self._require_time(attempt)
        self._order_noted(attempt, handle)
        self.uploading.sleep(NOTED_S)
        # The machine may have been asleep: the attempt may be closed, or the time gone.
        self._require_own(attempt)
        self._require_time(attempt)
        # INV-8.4: it may have been switched off meanwhile.
        self._require_this_machine(attempt.account_id)
        # INV-8.2: the last thing before the order.
        if (block := self.can_send(attempt.project_id).block) is not None:
            raise CommandError(
                INVALID_TRANSITION,
                f"Los envíos están en pausa: {block.value}.",
                "No se ha publicado nada. Programa la publicación cuando se reanuden.",
                details={"impediments": [block.value]},
            )
        return handle

    def _require_time(self, attempt: _Attempt) -> None:
        started = datetime.fromisoformat(attempt.last["started_at"])
        if self.now() - started > LAST_ORDER:
            raise CommandError(
                INVALID_TRANSITION,
                "El envío ha tardado demasiado y se ha dejado antes de publicar.",
                "No se ha publicado nada. Programa la publicación de nuevo.",
            )
        if attempt.until is not None and self.now() >= attempt.until:
            raise CommandError(
                INVALID_TRANSITION,
                "Ha terminado el día que iba a cubrir la reserva.",
                "No se ha publicado nada. Programa la publicación de nuevo.",
            )

    def _end_of_day(self, turn: Turn) -> datetime:
        assert turn.account.timezone is not None  # without one there is no gap
        zone = ZoneInfo(turn.account.timezone)
        tomorrow = day_of(self.now(), zone) + timedelta(days=1)
        return datetime.combine(tomorrow, time(), zone).astimezone(UTC)

    def _require_own(self, attempt: _Attempt) -> None:
        if attempt.store.read(attempt.name) != attempt.content:
            raise _Abandoned

    def _require_allowed(self, attempt: _Attempt, target: Target) -> None:
        """INV-6.7. Its time was right when it began: that it expires meanwhile stops nothing."""
        self._require_this_machine(attempt.account_id)
        account = self.queue.account(attempt.account_id)
        if Target(account.handle, account.credential_ref) != target:
            raise CommandError(
                REVISION_CONFLICT,
                "La cuenta de destino ha cambiado durante el envío.",
                "No se ha publicado nada. Programa la publicación de nuevo.",
            )
        ids = (attempt.project_id, attempt.video_id, attempt.account_id)
        for _ in range(LOOKS):
            found = self.examine(*ids, attempt.last["attempt_id"])
            stopping = [code for code, _ in found.impediments if code != EXPIRED]
            # Something else of the project changed while it was looking.
            if stopping != [Impediment.STATE_CHANGED]:
                break
        if stopping or found.violations:
            raise refusal(found, stopping, {})
        if found.publication != attempt.document:
            raise _Abandoned

    def _require_turn(self, attempt: _Attempt) -> None:
        """E05-REQ-04.4 again: another send of the account may have begun, or gone out."""
        taken = self.queue.taken_from(
            attempt.account_id,
            attempt.project_id,
            attempt.document,
            attempt.last,
            alone=attempt.until is not None,
        )
        if taken is not None:
            raise CommandError(
                SEND_IN_PROGRESS,
                f"Otro envío de la cuenta se ha adelantado: {taken}.",
                "No se ha publicado nada. Programa la publicación de nuevo.",
                details={"impediments": [taken]},
            )

    def _require_new(self, attempt: _Attempt, target: Target) -> None:
        """INV-7.4: it may have been published by hand, or by an attempt that nobody knows of."""
        recent = self.uploading.publisher.find_recent(target, RECENT).posts
        wanted = comparable(attempt.document["caption"])
        for post in recent:
            if comparable(post.caption) == wanted:
                said = f"La cuenta ya tiene una publicación con ese texto: {post.post_id}."
                raise _Seen(said)

    def _order_noted(self, attempt: _Attempt, handle: str) -> None:
        """INV-7.5, and only over what this process wrote: a different file is another's."""
        last = attempt.last | {
            "remote_handle": handle,
            "commit_started_at": self.now().isoformat(),
        }
        attempts = [*attempt.document["attempts"][:-1], last]
        try:
            synced = self._write(attempt, attempt.document | {"attempts": attempts})
        except CommandError as error:
            if error.code == REVISION_CONFLICT:
                raise _Abandoned from None
            raise
        if not synced:
            # A cut could lose it, and the video would look as if it had never been ordered.
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                "No se ha podido asegurar en disco que se iba a publicar.",
                "No se ha publicado nada. Revisa el almacén y programa la publicación de nuevo.",
            )

    def _write(self, attempt: _Attempt, document: dict[str, Any]) -> bool:
        """Whether it is safe on the disk."""
        content = self.codec.dump(attempt.name, document)
        attempt.doubtful = content
        written: Written = attempt.store.write(attempt.name, content, attempt.content)
        attempt.doubtful = None
        attempt.content, attempt.document, attempt.changed = content, document, True
        attempt.warnings += sync_warnings(written)
        return written.synced

    def _end(self, attempt: _Attempt, event: str, last: dict[str, Any], **fields: Any) -> None:
        """Writes how it ended, only over what this process wrote. Raises if it cannot."""
        for look in range(1, LOOKS + 1):
            try:
                return self._ended(attempt, event, last, fields)
            except CommandError as error:
                # Somebody else's file will not become ours again.
                if look == LOOKS or error.code == REVISION_CONFLICT:
                    raise
            self.uploading.sleep(1)

    def _ended(
        self, attempt: _Attempt, event: str, last: dict[str, Any], fields: dict[str, Any]
    ) -> None:
        current = attempt.store.read(attempt.name)
        if attempt.doubtful is not None and current == attempt.doubtful:
            attempt.content, attempt.changed = attempt.doubtful, True
            attempt.document = self.codec.parse(attempt.name, attempt.doubtful)
        attempts = [*attempt.document["attempts"][:-1], attempt.last | last]
        self._write(attempt, attempt.document | fields | {"attempts": attempts})
        self._note(attempt, event, Status.PUBLISHING)

    def _fail(self, attempt: _Attempt, error: CommandError) -> None:
        """It did not go out. If this cannot be written, the attempt is left open and counts as
        one of a dead process: what matters is told by `error`."""
        last = {"outcome": "rejected", "error": f"{error.code}: {error.message}"[:_ERROR_LENGTH]}
        try:
            self._end(attempt, FAILED, last, status=Status.FAILED.value)
        except CommandError:
            return

    def _doubt(self, attempt: _Attempt, said: str) -> None:
        """If it cannot be written the attempt stays open, and nobody sends it either."""
        last = {"outcome": "unknown", "error": f"{PUBLICATION_UNKNOWN}: {said}"[:_ERROR_LENGTH]}
        try:
            self._end(attempt, UNKNOWN, last)
        except CommandError:
            return

    def _published(self, attempt: _Attempt, post_id: str) -> None:
        try:
            self._end(
                attempt,
                PUBLISHED,
                {"outcome": "published"},
                status=Status.PUBLISHED.value,
                post_id=post_id,
                published_at=self.now().isoformat(),
            )
        except CommandError as error:
            said = f"Se ha publicado como {post_id}, pero no se ha podido anotar"
            raise CommandError(
                PUBLICATION_UNKNOWN,
                f"{said}: {error.message}",
                "No la repitas: ya está en la cuenta.",
                details={"post_id": post_id},
            ) from None

    def _link(self, attempt: _Attempt, url: str | None) -> None:
        """Apart, once it is written that it went out: it is only a convenience."""
        if url is None:
            return
        try:
            self._write(attempt, attempt.document | {"url": url})
        except CommandError:
            return

    def _note(
        self, attempt: _Attempt, event: str, before: Status, after: Status | None = None
    ) -> None:
        """`after` is for a step that was never written on its own."""
        document = attempt.document
        change = ProjectChange(
            event,
            document["publication_id"],
            before.value,
            document["status"] if after is None else after.value,
            attempt.actor,
            attempt.request_id,
            reason=attempt.last["error"],
        )
        try:
            attempt.warnings += self.note(attempt.project_id, change)
        except CommandError as error:
            # The manifest rules (E02-REQ-06.2).
            attempt.warnings.append(WarningInfo("EVENT_NOT_RECORDED", error.message))

    def _told(self, error: CommandError, attempt: _Attempt, data: dict[str, Any]) -> CommandError:
        """The same error, with how it left the publication."""
        told = CommandError(
            error.code,
            error.message,
            error.hint,
            details=error.details,
            data=data | self._result(attempt) | {"changed": attempt.changed or data["changed"]},
        )
        return with_warnings(told, tuple(attempt.warnings))

    def _result(self, attempt: _Attempt) -> dict[str, Any]:
        document = attempt.document
        fields = ("publication_id", "video_id", "status", "post_id", "url", "published_at")
        return {
            "publication": {
                "project_id": attempt.project_id,
                **{name: document[name] for name in fields},
                "attempt": attempt.last,
            },
        }


def _content_of(store: TextStore, name: str) -> bytes | None:
    try:
        return store.read(name)
    except CommandError:
        return None


def _told(closed: Closed, retired: Retired) -> str:
    text = ""
    if number := len(closed.publications):
        text += f" Envíos abandonados que se han cerrado: {number}."
    if number := len(retired.publications):
        text += f" Publicaciones caducadas que vuelven a borrador: {number}."
    return text


def _abandoned() -> CommandError:
    return CommandError(
        REVISION_CONFLICT,
        "La publicación ha cambiado durante el envío: se ha dejado sin publicar.",
        "Mira con `mcc queue list` cómo está; esta orden no ha tocado lo que hay.",
    )


def _unknown(said: str) -> CommandError:
    return CommandError(
        PUBLICATION_UNKNOWN,
        f"{said} No se sabe si ha salido.",
        "No la repitas. Ciérrala con `mcc publish reconcile`, que mira si está en la cuenta.",
    )
