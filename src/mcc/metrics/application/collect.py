"""`mcc metrics collect`: what each video got 2, 7 and 28 days after going out (E05-REQ-11)."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.metrics.application.ports import MeasurementCodec, MetricsSource
from mcc.metrics.domain.measurement import (
    LAST,
    age_days,
    due_window,
    measured_windows,
    measurement,
    past_windows,
)
from mcc.publishing.api import PublishedPost, PublishedPosts, ReadRefused, with_warnings
from mcc.shared.api import (
    MANIFEST_INVALID,
    NOT_THE_RUNNER,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import AccountPublishing, TextStore, sync_warnings

NO_POST: Final = "post_id_missing"
NO_DATE: Final = "published_at_missing"
NOT_ASKED: Final = "not_attempted"


@dataclass(frozen=True)
class Order:
    account_id: str
    actor: Actor
    request_id: str


@dataclass(frozen=True)
class _Item:
    post: PublishedPost
    age: int | None = None
    window: int | None = None
    # With its last measurement written, but not closed.
    finished: bool = False
    # Why it cannot be measured, if so.
    reason: str | None = None
    lost: tuple[int, ...] = ()

    def named(self) -> dict[str, Any]:
        post = self.post
        return {
            "project_id": post.project_id,
            "publication_id": post.publication_id,
            "video_id": post.video_id,
        }

    def due(self) -> dict[str, Any]:
        return self.named() | {"window_day": self.window, "age_days": self.age}


@dataclass
class _Run:
    """What happened; also what an error carries."""

    account: dict[str, Any]
    items: list[_Item] = field(default_factory=list)
    measured: list[dict[str, Any]] = field(default_factory=list)
    closed: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    errors: list[CommandError] = field(default_factory=list)
    warnings: list[WarningInfo] = field(default_factory=list)
    lacks: str | None = None

    def fail(self, named: dict[str, Any], error: CommandError) -> None:
        self.failed.append(named | {"code": error.code, "detail": error.message})
        self.errors.append(error)

    def data(self, plan: bool) -> dict[str, Any]:
        lost = [
            item.named() | {"window_day": window, "age_days": item.age}
            for item in self.items
            for window in item.lost
        ]
        pending = {
            "measures": [i.due() for i in self.items if i.window is not None],
            "closes": [i.named() for i in self.items if i.finished],
        }
        return {
            "changed": bool(self.measured or self.closed),
            "account": self.account,
            "plan": pending if plan else None,
            "measured": self.measured,
            "closed": self.closed,
            "lost": lost,
            "unmeasurable": [i.named() | {"reason": i.reason} for i in self.items if i.reason],
            "failed": self.failed,
            "missing_permission": self.lacks,
        }


@dataclass(frozen=True)
class Collecting:
    account: Callable[[str], AccountPublishing]
    host_role: Callable[[], str | None]
    published: Callable[[str], PublishedPosts]
    # `metrics/` of a video: (project, video, writes).
    folder: Callable[[str, str, bool], TextStore]
    # (project, video, render).
    duration: Callable[[str, str, str], float | None]
    # For the project where a rejection of the credential is noted.
    source: Callable[[Order, str], MetricsSource]
    # None if it was closed already.
    close: Callable[[PublishedPost, Order], tuple[WarningInfo, ...] | None]
    codec: MeasurementCodec
    now: Callable[[], datetime]

    def plan(self, account_id: str) -> CommandResult:
        """E05-REQ-11.6: it neither uses the network nor writes."""
        _, run = self._survey(account_id)
        return _result(run, plan=True)

    def pending(self, account_id: str) -> dict[str, Any]:
        """The data of `plan`, with what cannot be read among it instead of an error."""
        _, run = self._survey(account_id)
        return run.data(plan=True)

    def collect(self, order: Order) -> CommandResult:
        """It measures also with the account switched off: measuring does not publish (AD-13)."""
        account = self.account(order.account_id)
        role = self.host_role()
        if role != account.runner:
            raise CommandError(
                NOT_THE_RUNNER,
                f"Las mediciones de «{order.account_id}» las toma la máquina `{account.runner}`.",
                "Repite la orden en ella, con `MCC_HOST_ROLE` declarado.",
                details={"runner": account.runner, "host_role": role},
            )
        platform, run = self._survey(order.account_id)
        # What a run that was cut left halfway, before anything that may fail.
        for item in run.items:
            if item.finished:
                self._close(run, item, order)
        ready = self._writable(run)
        if ready:
            self._measure(run, ready, platform, order)
        return _result(run, plan=False)

    def _survey(self, account_id: str) -> tuple[str, _Run]:
        account = self.account(account_id)
        if account.timezone is None:
            raise CommandError(
                MANIFEST_INVALID,
                f"La zona horaria de «{account_id}» no existe: no se sabe la edad de sus vídeos.",
                "Corrige `timezone` en `account.yaml`.",
                details={"field": "timezone"},
            )
        zone, now = ZoneInfo(account.timezone), self.now()
        run = _Run(
            {
                "account_id": account_id,
                "enabled": account.enabled,
                "runner": account.runner,
                "host_role": self.host_role(),
                "timezone": account.timezone,
            }
        )
        found = self.published(account_id)
        for project_id, error in found.failures:
            unknown = {"project_id": project_id, "publication_id": None, "video_id": None}
            run.fail(unknown, error)
        for post in found.posts:
            try:
                done = self._done(post, self.folder(post.project_id, post.video_id, False))
            except CommandError as error:
                run.fail(_Item(post).named(), error)
                continue
            if post.published_at is None:
                finished = LAST in done
                run.items.append(
                    _Item(post, finished=finished, reason=None if finished else NO_DATE)
                )
                continue
            age = age_days(post.published_at, now, zone, day_only=post.time_unknown)
            window = due_window(age)
            if window in done:
                window = None
            lost = tuple(w for w in past_windows(age) if w not in done)
            item = _Item(post, age, window, LAST in done, lost=lost)
            if window is not None and post.post_id is None:
                item = replace(item, window=None, reason=NO_POST)
            run.items.append(item)
        return account.platform, run

    def _done(self, post: PublishedPost, store: TextStore) -> frozenset[int]:
        name = f"{post.account_id}.jsonl"
        lines = self.codec.lines(f"{post.video_id}/{name}", store.read(name))
        return measured_windows(lines, post.publication_id)

    def _writable(self, run: _Run) -> list[tuple[_Item, TextStore]]:
        """Nothing is asked for what could not be written down."""
        ready = []
        for item in run.items:
            if item.window is None:
                continue
            post = item.post
            try:
                store = self.folder(post.project_id, post.video_id, True)
                store.check(f"{post.account_id}.jsonl")
            except CommandError as error:
                run.fail(item.due(), error)
                continue
            ready.append((item, store))
        return ready

    def _measure(
        self, run: _Run, ready: list[tuple[_Item, TextStore]], platform: str, order: Order
    ) -> None:
        refused: CommandError | None = None
        followers = None
        try:
            source = self.source(order, ready[0][0].post.project_id)
            followers = source.followers()
        except ReadRefused as failure:
            refused = failure.error
        except CommandError as error:
            refused = error
        for item, store in ready:
            if refused is not None:
                # It would be refused too: Meta blocks who insists.
                run.failed.append(
                    item.due() | {"code": NOT_ASKED, "detail": "No se ha llegado a consultar."}
                )
                continue
            try:
                self._one(run, item, store, source, followers, platform)
            except ReadRefused as failure:
                run.lacks = run.lacks or failure.lacks
                run.fail(item.due(), failure.error)
                if failure.halt:
                    refused = failure.error
                continue
            except CommandError as error:
                run.fail(item.due(), error)
                continue
            if item.window == LAST:
                self._close(run, item, order)
        if refused is not None:
            # What stops the account is what is told, whatever failed before (E05-REQ-12.1).
            run.errors = [refused, *(e for e in run.errors if e is not refused)]

    def _one(
        self,
        run: _Run,
        item: _Item,
        store: TextStore,
        source: MetricsSource,
        followers: int | None,
        platform: str,
    ) -> None:
        post, name = item.post, f"{item.post.account_id}.jsonl"
        assert post.post_id is not None and item.window is not None and item.age is not None
        duration = None
        if post.render_id is not None:
            duration = self.duration(post.project_id, post.video_id, post.render_id)
        found = source.fetch(post.post_id, private=run.lacks is None)
        run.lacks = run.lacks or found.lacks
        line = measurement(
            publication_id=post.publication_id,
            window=item.window,
            age=item.age,
            fetched_at=self.now(),
            figures=found.values,
            lacks_permission=found.lacks is not None,
            duration_s=duration,
            followers=followers,
            source=platform,
        )
        content = store.read(name)
        # Another run may have measured it while this one asked.
        if item.window in self._done(post, store):
            return
        written = store.write(name, self.codec.appended(content, line), content)
        run.warnings += sync_warnings(written)
        run.measured.append(item.named() | line)

    def _close(self, run: _Run, item: _Item, order: Order) -> None:
        try:
            noted = self.close(item.post, order)
        except CommandError as error:
            run.fail(item.named(), error)
            return
        if noted is not None:
            run.warnings += noted
            run.closed.append(item.named())


def _result(run: _Run, *, plan: bool) -> CommandResult:
    data = run.data(plan)
    if run.lacks is not None:
        said = (
            f"A la credencial le falta el permiso `{run.lacks}`: las visitas y lo demás que solo "
            "ve el dueño quedan vacías. Miguel tiene que añadirlo en el panel de Meta."
        )
        run.warnings.append(WarningInfo("STATISTICS_PERMISSION_MISSING", said))
    text = _text(data, plan)
    if run.errors:
        first = run.errors[0]
        names = [f["publication_id"] or f"una de {f['project_id']}" for f in run.failed]
        error = CommandError(
            first.code,
            f"Sin medir o sin cerrar: {', '.join(names)}. {first.message}",
            first.hint,
            details=first.details,
            data=data,
            text=text,
            retryable=first.retryable,
        )
        raise with_warnings(error, tuple(run.warnings))
    return CommandResult(data=data, text=text, warnings=tuple(run.warnings), executed=not plan)


def _text(data: dict[str, Any], plan: bool) -> str:
    lines = []
    if plan:
        lines += [
            f"Se mediría {i['publication_id']}, día {i['window_day']}."
            for i in data["plan"]["measures"]
        ]
        lines += [f"Se cerraría {i['publication_id']}." for i in data["plan"]["closes"]]
    lines += [f"Medida {i['publication_id']}, día {i['window_day']}." for i in data["measured"]]
    lines = lines or ["No hay nada que medir hoy."]
    lines += [
        f"Ventana perdida: {i['publication_id']}, día {i['window_day']}." for i in data["lost"]
    ]
    lines += [
        f"No se puede medir {i['publication_id']}: {i['reason']}." for i in data["unmeasurable"]
    ]
    lines += [f"Ha fallado {i['publication_id']}: {i['detail']}" for i in data["failed"]]
    return "\n".join(lines)
