"""What `schedule` and `preflight` both ask of a publication and its file (story 5.3)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.media.api import Probe, VideoUnreadable
from mcc.publishing.application.draft import STOPS, Stop
from mcc.publishing.domain.publication import Status, may_have_gone_out
from mcc.publishing.domain.rules import (
    AI_LABEL,
    INSTAGRAM,
    UNREADABLE_MEDIA,
    MediaFacts,
    Violation,
    media_violations,
    text_violations,
)
from mcc.shared.api import (
    AUTHORIZATION_REQUIRED,
    INVALID_TRANSITION,
    RENDER_CHANGED,
    CommandError,
)
from mcc.workspace.api import HashedRender, Impediment

# What only stops sending: the queue enforces it, and scheduling answers it in `data.blocks`.
# Anything else, also an impediment added later, stops scheduling.
ONLY_SENDING: Final = frozenset(
    {
        Impediment.STORE_PAUSED,
        Impediment.PROJECT_PAUSED,
        Impediment.ACCOUNT_DISABLED,
        Impediment.CREDENTIAL_INVALID,
        Impediment.TIMEZONE_INVALID,
        Impediment.QUALITY_NOT_PASSED,
    }
)
# INV-6: what Miguel has to give again.
UNAUTHORIZED: Final = (
    Impediment.APPROVAL_REVOKED,
    Impediment.NO_STANDING_AUTHORIZATION,
    Impediment.AUTHORIZATION_REVOKED,
    Impediment.AUTHORIZATION_SUPERSEDED,
)


def permission_stop(codes: frozenset[str]) -> Stop | None:
    """The error that those impediments give, the most serious first; None if none of them
    is one that stops. What is not approved because it was revoked asks for authorization."""
    authorization = codes & set(UNAUTHORIZED)
    for stop in STOPS:
        if codes & (set(stop.impediments) - set(UNAUTHORIZED)):
            if stop.code == INVALID_TRANSITION and authorization:
                break
            return stop
    return Stop(AUTHORIZATION_REQUIRED, UNAUTHORIZED) if authorization else None


@dataclass(frozen=True)
class Files:
    # A registered render of a video, hashed now: (project, video, render).
    render: Callable[[str, str, str], HashedRender]
    probe: Callable[[str], Probe]

    def violations(
        self, project_id: str, publication: Mapping[str, Any], ai_generated: bool | None
    ) -> list[Violation]:
        """Every limit broken by the publication and by the very bytes it is bound to.

        The file is hashed before and after measuring it, so that what was measured is
        what was approved. Raises `RENDER_CHANGED` or what says why it cannot be read.
        """
        ids = (project_id, publication["video_id"], publication["render_id"])
        before = self.render(*ids)
        self._require(before, publication)
        try:
            media: MediaFacts | None = measured(self.probe(before.path))
        except VideoUnreadable:
            media = None
        self._require(self.render(*ids), publication)
        found = text_violations(publication["caption"], INSTAGRAM)
        found += [UNREADABLE_MEDIA] if media is None else media_violations(media, INSTAGRAM)
        if ai_generated and not publication["ai_label"]:
            found.append(AI_LABEL)
        return found

    def _require(self, file: HashedRender, publication: Mapping[str, Any]) -> None:
        if file.sha256 != publication["sha256"]:
            raise CommandError(
                RENDER_CHANGED,
                "El archivo del render no es el de la publicación.",
                "Aprueba la versión que haya y redacta de nuevo.",
            )


def measured(probe: Probe) -> MediaFacts:
    video = probe.video
    return MediaFacts(
        probe.size_bytes,
        None if video is None else video.codec,
        None if video is None else video.width,
        None if video is None else video.height,
        None if video is None else video.shown_aspect,
        probe.audio_streams,
        probe.container_duration_s,
        probe.video_duration_s,
    )


# A publication of the store, with the project whose folder holds it.
Stored = tuple[str, Mapping[str, Any]]


def _is_itself(
    project_id: str, publication: Mapping[str, Any], other_project: str, other: Mapping[str, Any]
) -> bool:
    """The publication, or a copy of it that a sync may leave."""
    fields = ("publication_id", "video_id", "account_id")
    return other_project == project_id and all(other[f] == publication[f] for f in fields)


def identity_twin(
    project_id: str, publication: Mapping[str, Any], others: Sequence[Stored]
) -> bool:
    """Whether another publication carries the same `publication_id`."""
    return any(
        other["publication_id"] == publication["publication_id"]
        and not _is_itself(project_id, publication, where, other)
        for where, other in others
    )


def unidentified_send(
    publication: Mapping[str, Any], others: Sequence[Stored]
) -> Mapping[str, Any] | None:
    """A send of the account whose file is unknown: any file could be that one (INV-7).

    Only Miguel clears it, with `owner_confirmation` on that publication.
    """
    return next(
        (
            other
            for _, other in others
            if other["account_id"] == publication["account_id"]
            and may_have_gone_out(other)
            and other["sha256"] is None
            and not other.get("owner_confirmation")
        ),
        None,
    )


def same_file_elsewhere(
    project_id: str,
    publication: Mapping[str, Any],
    others: Sequence[Stored],
    source: str | None,
) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]:
    """The publication that makes this one a duplicate, and the one on another account that
    asks for a confirmation.

    INV-7.1 and AD-14: never twice through one account, so neither what went out, or may
    have, nor what is already scheduled. E05-REQ-05.7: another account needs `source`; for
    what is already scheduled, only another one that was also scheduled without it counts.
    """
    scheduled = publication["status"] == Status.SCHEDULED
    duplicate = unconfirmed = None
    for where, other in others:
        # Two that name no file are not of the same one.
        if other["sha256"] is None or other["sha256"] != publication["sha256"]:
            continue
        gone = may_have_gone_out(other)
        if not gone and _is_itself(project_id, publication, where, other):
            continue
        if other["account_id"] == publication["account_id"]:
            if gone or other["status"] == Status.SCHEDULED:
                duplicate = other
        elif source is None and (
            not scheduled or (other["status"] != Status.DRAFT and other["source"] is None)
        ):
            unconfirmed = other
    return duplicate, unconfirmed
