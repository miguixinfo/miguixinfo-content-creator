"""Builds the metrics adapters. Only `cli` calls this."""

from datetime import UTC, datetime
from typing import Any

import typer

from mcc.metrics.adapters.inbound.commands import metrics_app
from mcc.metrics.adapters.outbound.measurement_file import JsonLines, measurement_schema
from mcc.metrics.application.collect import Collecting, Order
from mcc.metrics.application.ports import MetricsSource
from mcc.publishing.api import PublishedPost, account_figures, close_post, published_posts
from mcc.shared.api import SchemaDocument, WarningInfo
from mcc.workspace.api import (
    TextStore,
    account_publishing,
    declared_host_role,
    metrics_folder,
    render_seconds,
)


def metrics_commands() -> typer.Typer:
    return metrics_app(
        lambda account_id: _collecting().plan(account_id),
        lambda order: _collecting().collect(order),
    )


def pending_measurements(account_id: str) -> dict[str, Any]:
    """What `mcc metrics collect` would measure. Read only, and no network."""
    return _collecting().pending(account_id)


def _collecting() -> Collecting:
    return Collecting(
        account_publishing,
        declared_host_role,
        published_posts,
        _folder,
        render_seconds,
        _source,
        _close,
        JsonLines(),
        _now,
    )


def _source(order: Order, project_id: str) -> MetricsSource:
    return account_figures(
        order.account_id, project_id, actor=order.actor, request_id=order.request_id
    )


def _close(post: PublishedPost, order: Order) -> tuple[WarningInfo, ...] | None:
    return close_post(post, actor=order.actor, request_id=order.request_id)


def _folder(project_id: str, video_id: str, writes: bool) -> TextStore:
    return metrics_folder(project_id, video_id, writes=writes)


def _now() -> datetime:
    return datetime.now(UTC)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (measurement_schema(),)
