"""Builds the publishing adapters. Only `cli` calls this."""

import time
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import typer

from mcc.integrations.api import resolve_credential
from mcc.media.api import VideoUnreadable, video_tool
from mcc.publishing.adapters.inbound.commands import Operations, publish_app, queue_app
from mcc.publishing.adapters.outbound.documents import JsonPublications, publication_schema
from mcc.publishing.adapters.outbound.instagram import Instagram
from mcc.publishing.adapters.outbound.render_bytes import read_checked
from mcc.publishing.application.adopt import Adopting
from mcc.publishing.application.checks import Files, measured
from mcc.publishing.application.credential import Credentials, Use, stopped, target_of
from mcc.publishing.application.draft import Drafting, Order
from mcc.publishing.application.expire import Retiring
from mcc.publishing.application.preflight import Preflight
from mcc.publishing.application.queue import Queue
from mcc.publishing.application.reconcile import Reconciling
from mcc.publishing.application.reserve import Reserves
from mcc.publishing.application.schedule import Publications, Scheduling, Unscheduling
from mcc.publishing.application.send import Sending
from mcc.publishing.application.sent import SentPublication, has_legacy, scheduled_of, sent_of
from mcc.publishing.application.shadow import Shadow, ShadowDecision
from mcc.publishing.application.statistics import (
    AccountFigures,
    PublishedPost,
    PublishedPosts,
    Publishings,
)
from mcc.publishing.application.switch import Switching
from mcc.publishing.application.upload import Rehearsal, Uploading
from mcc.publishing.domain.adoption import Adopted, Legacy
from mcc.publishing.domain.publication import Draft, may_have_gone_out
from mcc.publishing.domain.rules import INSTAGRAM, media_violations, text_violations
from mcc.shared.api import (
    TOOL_MISSING,
    Actor,
    CommandError,
    CommandResult,
    SchemaDocument,
    WarningInfo,
)
from mcc.workspace.api import (
    AccountPublishing,
    RenderControl,
    SendPermission,
    TextStore,
    account_publications,
    account_publishing,
    can_send,
    declared_host_role,
    every_publication,
    new_identifier,
    note_change,
    publication_folder,
    publishing_switch,
    rehearsed_permission,
    render_file,
    require_account_identifier,
    reserve_used,
    reserve_videos,
    send_permission,
    set_credential_status,
    writing_host,
)


def check_publication(path: str, content: bytes) -> None:
    """Raises unless `content` is a valid publication document."""
    JsonPublications().parse(path, content)


def publish_commands(control: RenderControl) -> typer.Typer:
    """`control` proves that a render passed its quality control."""

    def permission(project_id: str, video_id: str, account_id: str) -> SendPermission:
        return send_permission(project_id, video_id, account_id, control)

    codec = JsonPublications()
    publications = Publications(_folder, note_change, codec)

    def draft(order: Order, new: Draft) -> CommandResult:
        drafting = Drafting(
            _folder,
            permission,
            account_publications,
            note_change,
            codec,
            lambda: new_identifier("pub"),
        )
        return drafting.draft(order, new)

    def schedule(order: Order, at: str, source: str | None) -> CommandResult:
        return _scheduling(control).schedule(order, at, source)

    def unschedule(order: Order) -> CommandResult:
        return Unscheduling(publications, require_account_identifier).unschedule(order)

    def preflight(project_id: str, video_id: str, account_id: str) -> CommandResult:
        return _preflight(control).preflight(project_id, video_id, account_id)

    def rehearse(order: Order) -> CommandResult:
        rehearsal = Rehearsal(
            _preflight(control),
            account_publishing,
            declared_host_role,
            _content,
            Uploading(_publisher(), _sleep, _clock),
            _credentials().rejected,
        )
        return rehearsal.rehearse(order)

    def reconcile(order: Order, not_published: bool, source: str | None) -> CommandResult:
        return _reconciling(control).reconcile(order, not_published, source)

    return publish_app(
        Operations(
            draft,
            schedule,
            unschedule,
            preflight,
            rehearse,
            reconcile,
            lambda order: _switching().enable(order),
            lambda account_id, actor, request_id: _switching().disable(
                account_id, actor, request_id
            ),
        )
    )


def _switching() -> Switching:
    switch = publishing_switch(_now)
    return Switching(
        account_publishing,
        switch.authorized,
        switch.standing,
        sent_publications,
        lambda account_id: has_legacy(every_publication(), JsonPublications(), account_id),
        switch.turn,
        _now,
    )


def _publisher() -> Instagram:
    """Instagram itself; tests put a fake server here."""
    return Instagram(resolve_credential)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _clock() -> float:
    return time.monotonic()


def _content(project_id: str, video_id: str, render_id: str, sha256: str) -> bytes:
    path = render_file(project_id, video_id, render_id).path
    return read_checked(path, sha256, INSTAGRAM.max_bytes)


def queue_commands(control: RenderControl) -> typer.Typer:
    """`control` proves that a render passed its quality control."""

    def queue() -> Queue:
        return _queue(control)

    def send(account_id: str, actor: Actor, request_id: str) -> CommandResult:
        sending = Sending(
            queue(),
            _preflight(control).examine,
            can_send,
            _folder,
            note_change,
            JsonPublications(),
            writing_host,
            lambda: new_identifier("att"),
            _content,
            Uploading(_publisher(), _sleep, _clock),
            _reconciling(control).close_dead,
            Retiring(queue(), _folder, note_change, JsonPublications()).retire,
            _reserves(control),
            _credentials().rejected,
            _now,
        )
        return sending.send(account_id, actor, request_id)

    return queue_app(
        lambda account_id: queue().list_queue(account_id),
        lambda account_id: queue().plan(account_id),
        send,
    )


def _queue(control: RenderControl) -> Queue:
    examine = _preflight(control).examine
    codec = JsonPublications()
    return Queue(
        account_publishing,
        every_publication,
        examine,
        declared_host_role,
        reserve_videos,
        codec,
        _now,
    )


def shadow_decision(account_id: str, at: datetime, control: RenderControl) -> ShadowDecision:
    """What the queue would do at that time with the account on. Read only, and no network."""

    def permission(
        project_id: str, video_id: str, account_id: str, attempt_id: str | None
    ) -> SendPermission:
        return rehearsed_permission(project_id, video_id, account_id, control, at)

    def account(account_id: str) -> AccountPublishing:
        return replace(account_publishing(account_id), enabled=True)

    def now() -> datetime:
        return at

    examine = replace(_preflight(control), permission=permission, now=now).examine
    queue = replace(
        _queue(control),
        account=account,
        examine=examine,
        host_role=lambda: account(account_id).runner,
        now=now,
    )
    return Shadow(queue).decide(account_id)


def queue_state(account_id: str, control: RenderControl) -> CommandResult:
    """The queue of an account as `mcc queue list` gives it. Read only."""
    return _queue(control).list_queue(account_id)


def _reconciling(control: RenderControl) -> Reconciling:
    return Reconciling(
        _queue(control),
        _folder,
        note_change,
        JsonPublications(),
        _publisher(),
        _credentials().rejected,
        _reserves(control).spend,
        _now,
    )


def _scheduling(control: RenderControl) -> Scheduling:
    def permission(project_id: str, video_id: str, account_id: str) -> SendPermission:
        return send_permission(project_id, video_id, account_id, control)

    publications = Publications(_folder, note_change, JsonPublications())
    files = Files(render_file, video_tool().probe)
    return Scheduling(publications, permission, files, every_publication, _now)


def _reserves(control: RenderControl) -> Reserves:
    def scheduled(order: Order) -> Mapping[str, Any]:
        result = _scheduling(control).schedule_for(order, _now(), None)
        found: dict[str, Any] = result.data["publication"]
        return found

    def used(project_id: str, video_id: str, actor: Actor, request_id: str) -> CommandResult:
        return reserve_used(project_id, video_id, actor=actor, request_id=request_id)

    return Reserves(_queue(control), scheduled, used)


def _credentials() -> Credentials:
    return Credentials(
        account_publishing, set_credential_status, note_change, declared_host_role, _publisher()
    )


def account_diagnosis(account_id: str, execute: bool) -> CommandResult:
    """`mcc doctor --online --account <id> [--execute]`."""
    return _credentials().diagnose(account_id, execute)


def published_posts(account_id: str) -> PublishedPosts:
    """What went out to the account and is not closed yet. Read only."""
    return _publishings().published(account_id)


def close_post(
    post: PublishedPost, *, actor: Actor, request_id: str
) -> tuple[WarningInfo, ...] | None:
    """Only for who has written down its last measurement (E05-REQ-11.5). None if it was closed."""
    return _publishings().close(post, actor, request_id)


def account_figures(
    account_id: str, project_id: str, *, actor: Actor, request_id: str
) -> AccountFigures:
    """What the network says of the account. Raises if its credential is stopped.

    `project_id` is where a rejection of the credential is noted.
    """
    account = account_publishing(account_id)
    stop = stopped(account_id, account)
    if stop is not None:
        raise stop
    use = Use(target_of(account), account_id, project_id, actor, request_id)
    return AccountFigures(_publisher(), _credentials().rejected, use)


def _publishings() -> Publishings:
    return Publishings(account_publications, _folder, note_change, JsonPublications())


def _preflight(control: RenderControl) -> Preflight:
    def permission(
        project_id: str, video_id: str, account_id: str, attempt_id: str | None
    ) -> SendPermission:
        return send_permission(project_id, video_id, account_id, control, attempt_id=attempt_id)

    files = Files(render_file, video_tool().probe)
    return Preflight(_folder, permission, files, every_publication, JsonPublications(), _now)


def _folder(project_id: str, video_id: str, writes: bool) -> TextStore:
    return publication_folder(project_id, video_id, writes=writes)


def adopt_publication(
    project_id: str,
    video_id: str,
    account_id: str,
    seed: Legacy,
    *,
    request_id: str,
    dry_run: bool,
) -> Adopted:
    """Only for the migration: it writes down what another system sent or holds."""
    adopting = Adopting(_folder, note_change, JsonPublications(), lambda: new_identifier("pub"))
    order = Order(project_id, video_id, account_id, Actor.MIGRATION, request_id, dry_run)
    return adopting.adopt(order, seed)


def recorded_files(account_id: str) -> tuple[tuple[str, str, str], ...]:
    """(project, video, sha256) of what the account sent, may have, or has scheduled."""
    codec = JsonPublications()
    found = []
    for stored in every_publication().files:
        document = codec.parse(stored.path, stored.content)
        busy = may_have_gone_out(document) or document["status"] == "scheduled"
        if document["account_id"] == account_id and busy and document["sha256"]:
            found.append((stored.project_id, document["video_id"], document["sha256"]))
    return tuple(found)


def sent_publications(account_id: str) -> tuple[SentPublication, ...]:
    """What the account sent or may have, in every project, the oldest first. Read only."""
    return sent_of(every_publication(), JsonPublications(), account_id, _now())


def scheduled_times(account_id: str) -> tuple[tuple[str, datetime], ...]:
    """(publication, when) of what the account has scheduled, in every project. Read only."""
    return scheduled_of(every_publication(), JsonPublications(), account_id)


def broken_limits(path: str, caption: str) -> tuple[tuple[str, ...] | None, float | None]:
    """The limits of Instagram that the file and text break, and the duration of the file.

    The first is None where there is no tool to measure with. The file is only read.
    """
    found = text_violations(caption, INSTAGRAM)
    try:
        media = measured(video_tool().probe(path))
    except VideoUnreadable:
        return (*(v.rule for v in found), "container"), None
    except CommandError as error:
        if error.code != TOOL_MISSING:
            raise
        return None, None
    found += media_violations(media, INSTAGRAM)
    return tuple(v.rule for v in found), media.container_duration_s or media.video_duration_s


def _now() -> datetime:
    return datetime.now(UTC)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (publication_schema(),)
