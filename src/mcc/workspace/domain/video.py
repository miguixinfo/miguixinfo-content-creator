"""Videos, their facts and the table of their states (E02-REQ-05, AD-9, INV-9)."""

import ipaddress
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final
from urllib.parse import parse_qsl, urlsplit

from mcc.shared.domain.secrets import is_credential_parameter, looks_secret
from mcc.workspace.domain.project import SCHEMA_VERSION, Kind

VIDEOS: Final = "videos"
VIDEO_FILE: Final = "video.json"
# One file per account that the video is published to.
PUBLICATIONS: Final = "publications"
# One JSONL of measurements per account, only ever appended to (AD-22).
METRICS: Final = "metrics"
VIDEO_ID_PATTERN: Final = r"^vid_[0-9A-HJKMNP-TV-Z]{26}$"
# RFC 3339 with its offset: a date without a zone is forbidden.
INSTANT_PATTERN: Final = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
# How far ahead the clock of the machine that wrote a date may be.
CLOCK_SKEW: Final = timedelta(minutes=5)


class VideoKind(StrEnum):
    GENERATED = "generated"
    FOOTAGE = "footage"


class LengthClass(StrEnum):
    SHORT = "short"
    LONG = "largo"


class Aspect(StrEnum):
    VERTICAL = "9:16"
    HORIZONTAL = "16:9"


class VideoStatus(StrEnum):
    IDEA = "idea"
    SCRIPT = "script"
    PRODUCTION = "production"
    RENDER = "render"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class Evidence(StrEnum):
    """What has to be proven before a step; the epic that owns it connects the proof."""

    HYPOTHESIS = "hypothesis"
    VALID_SCRIPT = "valid_script"
    REVIEWED_FRAMES = "reviewed_frames"
    VALID_EDL = "valid_edl"
    QUALITY_PASSED = "quality_passed"
    QUALITY_FAILED = "quality_failed"
    NEW_FINAL_RENDER = "new_final_render"


_S = VideoStatus
# The table of the PRD. A change here is a change of the specification.
TRANSITIONS: Final[Mapping[VideoStatus, tuple[VideoStatus, ...]]] = {
    _S.IDEA: (_S.SCRIPT, _S.PRODUCTION),
    _S.SCRIPT: (_S.PRODUCTION,),
    _S.PRODUCTION: (_S.RENDER,),
    _S.RENDER: (_S.REVIEW, _S.PRODUCTION),
    _S.REVIEW: (_S.APPROVED, _S.REJECTED, _S.PRODUCTION),
    _S.REJECTED: (_S.PRODUCTION, _S.ARCHIVED),
    _S.APPROVED: (_S.REVIEW, _S.ARCHIVED),
    _S.ARCHIVED: (),
}
# Reached only through the order that records who decided and what was seen (E02-REQ-05.5).
DECISIONS: Final[Mapping[VideoStatus, str]] = {
    _S.APPROVED: "mcc video approve",
    _S.REJECTED: "mcc video reject",
}
# The event that records arriving at each status; no step arrives at `idea`.
STATUS_EVENTS: Final[Mapping[VideoStatus, str]] = {
    _S.SCRIPT: "video.scripted",
    _S.PRODUCTION: "video.production_started",
    _S.RENDER: "video.render_started",
    _S.REVIEW: "video.review_requested",
    _S.APPROVED: "video.approved",
    _S.REJECTED: "video.rejected",
    _S.ARCHIVED: "video.archived",
}
FACT_ADDED: Final = "video.fact_added"
HYPOTHESIS_SET: Final = "video.hypothesis_set"
RESERVE_SET: Final = "video.reserve_set"
RENDER_REGISTERED: Final = "video.render_registered"


def allowed_targets(current: VideoStatus, kind: VideoKind) -> tuple[VideoStatus, ...]:
    targets = TRANSITIONS[current]
    # Only real footage goes to production without a script (E02-REQ-05.3).
    if current == _S.IDEA and kind != VideoKind.FOOTAGE:
        return tuple(target for target in targets if target != _S.PRODUCTION)
    return targets


def required_evidence(
    current: VideoStatus, target: VideoStatus, kind: VideoKind
) -> Evidence | None:
    """What an allowed step asks for; None if it is free."""
    sheet = Evidence.VALID_EDL if kind == VideoKind.FOOTAGE else Evidence.REVIEWED_FRAMES
    return {
        (_S.IDEA, _S.SCRIPT): Evidence.HYPOTHESIS,
        (_S.SCRIPT, _S.PRODUCTION): Evidence.VALID_SCRIPT,
        (_S.PRODUCTION, _S.RENDER): sheet,
        (_S.RENDER, _S.REVIEW): Evidence.QUALITY_PASSED,
        (_S.RENDER, _S.PRODUCTION): Evidence.QUALITY_FAILED,
        (_S.APPROVED, _S.REVIEW): Evidence.NEW_FINAL_RENDER,
    }.get((current, target))


@dataclass(frozen=True)
class VideoSheet:
    """Where a video of a project is and what its manifest asks of its composition."""

    folder: str
    project_folder: str
    aspect: str
    project_id: str
    video_id: str
    status: str
    # `defaults.output_profile` of the project; None is the profile of the video's format.
    output_profile: str | None
    # A status with no way out: nothing more is produced or bought for the video.
    closed: bool = False
    # The record of the other system it was brought from; None for one made here.
    legacy_source: str | None = None


def is_video_id(value: str) -> bool:
    return re.fullmatch(VIDEO_ID_PATTERN, value) is not None


def is_folder_date(value: str) -> bool:
    """Whether it is a day that exists, written `yyyymmdd`."""
    if re.fullmatch(r"\d{8}", value, re.ASCII) is None:
        return False
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError:
        return False
    return True


def folder_name(date: str, slug: str) -> str:
    return f"{date}-{slug}"


def is_source_url(value: str) -> bool:
    """A web address that can be followed and carries no credential."""
    if not value.isprintable() or any(char.isspace() for char in value):
        return False
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises if it is not a number
        parameters = parse_qsl(parts.query, keep_blank_values=True)
        # A fragment may be `a=1&b=2` or a route with its own query; a bare anchor is not
        # a parameter.
        for piece in parts.fragment.split("?"):
            parameters += parse_qsl(piece)
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and "@" not in parts.netloc
        and _is_host(parts.netloc, parts.hostname or "")
        and not any(is_credential_parameter(name) for name, _ in parameters)
        and not looks_secret(value)
    )


def _is_host(netloc: str, host: str) -> bool:
    """An IPv6 address between brackets, or a name made of labels that can exist."""
    if netloc.startswith("["):
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            return False
        return True
    name = host.removesuffix(".")
    return 0 < len(name) <= 253 and all(
        0 < len(label) <= 63
        and not label.startswith("-")
        and not label.endswith("-")
        # Letters, marks and digits of any script, for names that are not in ASCII.
        and all(char in "-_" or unicodedata.category(char)[0] in "LMN" for char in label)
        for label in name.split(".")
    )


def is_source_date(value: str, now: datetime) -> bool:
    """An instant with its offset that exists and has already happened."""
    if re.fullmatch(INSTANT_PATTERN, value, re.ASCII) is None:
        return False
    try:
        return datetime.fromisoformat(value) <= now + CLOCK_SKEW
    except (ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class NewVideo:
    """What a creation order says. The same date and slug are the same video."""

    project_id: str
    slug: str
    date: str | None
    title: str | None
    kind: str | None
    length_class: str
    aspect: str | None
    learning_id: str | None
    variable: str | None


def video_kind(project_kind: str, asked: str | None) -> VideoKind | None:
    """The kind of a video of a project; None if the order does not fit it."""
    if project_kind == Kind.MIXED:
        return None if asked is None else VideoKind(asked)
    if asked not in (None, project_kind):
        return None
    return VideoKind(project_kind)


def is_kind_of_project(project_kind: str, kind: str) -> bool:
    """Whether a video of this kind can be in the project; a `mixed` one takes both."""
    return project_kind in (Kind.MIXED, kind)


def video_document(new: NewVideo, video_id: str, kind: VideoKind) -> dict[str, Any]:
    """A new `video.json`: an idea, with nothing produced or approved."""
    default = Aspect.VERTICAL if new.length_class == LengthClass.SHORT else Aspect.HORIZONTAL
    experiment = None
    if new.learning_id is not None:
        experiment = {
            "learning_id": new.learning_id,
            "variable": new.variable,
            "format": None,
            "hook": None,
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "id": video_id,
        "revision": 1,
        "project_id": new.project_id,
        "slug": new.slug,
        "title": new.slug if new.title is None else new.title,
        "kind": kind.value,
        "status": VideoStatus.IDEA.value,
        "length_class": new.length_class,
        "aspect": new.aspect or default.value,
        "rationale": [],
        "experiment": experiment,
        "facts": [],
        "renders": [],
        "approval": None,
        "reserve": False,
        # INV-10: generated video is labelled.
        "ai_generated": kind == VideoKind.GENERATED,
    }


def differences(wanted: Mapping[str, Any], existing: Mapping[str, Any]) -> list[str]:
    """The fields of an existing video that the order would not have written."""
    fields = ("title", "kind", "length_class", "aspect", "experiment")
    return [name for name in fields if existing.get(name) != wanted[name]]
