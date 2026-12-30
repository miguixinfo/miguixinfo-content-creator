"""`mcc publish preflight`: everything that would stop a publication from being sent.

It reads and never writes, and contacts no network (story 5.3, E05-REQ-06.2 and INV-6).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from mcc.publishing.application.checks import (
    Files,
    identity_twin,
    permission_stop,
    same_file_elsewhere,
    unidentified_send,
)
from mcc.publishing.application.draft import Codec, Stop
from mcc.publishing.domain.publication import Status, may_have_gone_out, unfit_text
from mcc.publishing.domain.rules import Violation
from mcc.shared.api import (
    ALREADY_PUBLISHED,
    DUPLICATE_CONTENT,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    PROJECT_NOT_FOUND,
    PUBLICATION_INVALID,
    PUBLICATION_NOT_FOUND,
    RENDER_CHANGED,
    TOOL_MISSING,
    VIDEO_NOT_FOUND,
    CommandError,
    CommandResult,
)
from mcc.workspace.api import (
    Impediment,
    SendPermission,
    StoredPublications,
    TextStore,
    before_attempt,
)

_UNREADABLE = "publication_unreadable"
_MISSING = "publication_not_found"
MISMATCH: Final = "publication_mismatch"
_SENT = "publication_sent"
_TEXT = "publication_text"
_RENDER = "publication_render_not_approved"
_FILE = "publication_file"
_DUPLICATE = "duplicate_content"
_UNCONFIRMED = "source_required"
_UNIDENTIFIED = "unidentified_publication"
_IDENTITY = "duplicate_identity"
_ORPHAN = "video_manifest_missing"
NOT_SCHEDULED: Final = "not_scheduled"
EXPIRED: Final = "schedule_expired"
# `publishing.stale_after_h` of the account, or this (AD-15, E05-REQ-09).
STALE_AFTER_H: Final = 20


@dataclass(frozen=True)
class Examination:
    """Everything that would stop a send, and the publication as it was read."""

    # Code and detail of each one.
    impediments: tuple[tuple[str, str], ...]
    violations: tuple[Violation, ...]
    publication: dict[str, Any] | None

    @property
    def ready(self) -> bool:
        return not self.impediments and not self.violations

    def document(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "impediments": [{"code": code, "detail": detail} for code, detail in self.impediments],
            "violations": [v.document() for v in self.violations],
        }


@dataclass(frozen=True)
class Preflight:
    folder: Callable[[str, str, bool], TextStore]
    # The last one is the attempt of whoever is sending.
    permission: Callable[[str, str, str, str | None], SendPermission]
    files: Files
    others: Callable[[], StoredPublications]
    codec: Codec
    now: Callable[[], datetime]

    def preflight(self, project_id: str, video_id: str, account_id: str) -> CommandResult:
        found = self.examine(project_id, video_id, account_id)
        publication = found.publication
        data: dict[str, Any] = found.document() | {
            "publication": None
            if publication is None
            else {
                k: publication[k]
                for k in ("publication_id", "status", "scheduled_at", "render_id", "sha256")
            },
        }
        if found.ready:
            return CommandResult(data=data, text="Nada impide enviarla.")
        raise refusal(found, [code for code, _ in found.impediments], data)

    def examine(
        self, project_id: str, video_id: str, account_id: str, attempt_id: str | None = None
    ) -> Examination:
        """Raises only for an unknown project or video, an unusable store or a missing tool.

        With `attempt_id`, the publication is judged as it was before that attempt."""
        permission = self.permission(project_id, video_id, account_id, attempt_id)
        found: list[tuple[str, str]] = [
            (b.code.value, b.detail or "") for b in permission.impediments
        ]
        violations: list[Violation] = []
        publication: dict[str, Any] | None = None
        try:
            name = f"{account_id}.json"
            content = self.folder(project_id, video_id, False).read(name)
            if content is None:
                found.append((_MISSING, "no hay publicación para esa cuenta"))
            else:
                publication = self.codec.parse(name, content)
        except CommandError as error:
            if error.code in (PROJECT_NOT_FOUND, VIDEO_NOT_FOUND):
                raise
            found.append((_UNREADABLE, error.message))
        if publication is not None:
            violations = self._judge(
                found, permission, project_id, video_id, account_id, publication, attempt_id
            )
        return Examination(tuple(dict.fromkeys(found)), tuple(violations), publication)

    def _judge(
        self,
        found: list[tuple[str, str]],
        permission: SendPermission,
        project_id: str,
        video_id: str,
        account_id: str,
        stored_as: dict[str, Any],
        attempt_id: str | None,
    ) -> list[Violation]:
        publication = before_attempt(stored_as, attempt_id)
        if (publication["video_id"], publication["account_id"]) != (video_id, account_id):
            found.append((MISMATCH, "el archivo es de otro vídeo o de otra cuenta"))
            return []
        if may_have_gone_out(publication):
            found.append((_SENT, "ya se envió, o pudo enviarse"))
        if publication["status"] != Status.SCHEDULED:
            found.append((NOT_SCHEDULED, f"está en {publication['status']}"))
        else:
            hours = permission.stale_after_h
            limit = timedelta(hours=STALE_AFTER_H if hours is None else hours)
            if self.now() - datetime.fromisoformat(publication["scheduled_at"]) > limit:
                detail = f"su hora pasó hace más de {limit // timedelta(hours=1)} h"
                found.append((EXPIRED, detail))
        if field := unfit_text(publication):
            found.append((_TEXT, f"`{field}` no se puede usar"))
        approved = (permission.render_id, permission.sha256)
        if (publication["render_id"], publication["sha256"]) != approved:
            found.append((_RENDER, "no está ligada al render aprobado y comprobado"))
        violations: list[Violation] = []
        try:
            if publication["render_id"] is None:
                raise CommandError(
                    PUBLICATION_INVALID, "no dice qué archivo se envió", "Nada que enviar."
                )
            violations = self.files.violations(project_id, publication, permission.ai_generated)
        except CommandError as error:
            # A missing tool says nothing of the publication.
            if error.code == TOOL_MISSING:
                raise
            found.append((_FILE, error.message))
        try:
            stored = self.others()
            others = [
                (o.project_id, before_attempt(self.codec.parse(o.path, o.content), attempt_id))
                for o in stored.files
            ]
        except CommandError as error:
            found.append((_UNREADABLE, error.message))
            return violations
        found += [(_ORPHAN, path) for path in stored.orphans]
        if identity_twin(project_id, publication, others):
            found.append((_IDENTITY, f"otra publicación es {publication['publication_id']}"))
        if (unknown := unidentified_send(publication, others)) is not None:
            detail = f"no consta qué archivo envió {unknown['publication_id']}"
            found.append((_UNIDENTIFIED, detail))
        duplicate, unconfirmed = same_file_elsewhere(
            project_id, publication, others, publication["source"]
        )
        if duplicate is not None:
            found.append((_DUPLICATE, f"mismo archivo en {duplicate['publication_id']}"))
        if unconfirmed is not None:
            found.append((_UNCONFIRMED, f"otra cuenta: {unconfirmed['publication_id']}"))
        return violations


def refusal(found: Examination, stopping: Sequence[str], data: dict[str, Any]) -> CommandError:
    """The error of the impediments that stop this order; `data` still lists every one."""
    codes = [*stopping, *(v.rule for v in found.violations)]
    listed = found.document()
    return CommandError(
        _stop(frozenset(stopping)).code,
        f"No se puede enviar: {', '.join(codes)}.",
        "Mira `data.impediments` y `data.violations`.",
        details={"impediments": listed["impediments"], "violations": listed["violations"]},
        data=data,
    )


def _stop(codes: frozenset[str]) -> Stop:
    """One code for the exit status; every impediment is listed apart. The most serious first."""
    if codes & {_UNREADABLE, MISMATCH, _IDENTITY, _ORPHAN}:
        return Stop(MANIFEST_INVALID, ())
    if stop := permission_stop(codes):
        return stop
    others = (
        Stop(ALREADY_PUBLISHED, (_SENT,)),
        Stop(PUBLICATION_NOT_FOUND, (_MISSING,)),
        Stop(DUPLICATE_CONTENT, (_DUPLICATE, _UNCONFIRMED, _UNIDENTIFIED)),
        Stop(RENDER_CHANGED, (_RENDER, _FILE)),
        Stop(PUBLICATION_INVALID, (_TEXT,)),
        # What only stops sending.
        Stop(INVALID_TRANSITION, (*Impediment, NOT_SCHEDULED, EXPIRED)),
    )
    for stop in others:
        if codes & set(stop.impediments):
            return stop
    # Only broken limits.
    return Stop(PUBLICATION_INVALID, ())
