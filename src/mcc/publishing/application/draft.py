"""`mcc publish draft`: the text and options of one video for one account (story 5.3).

It only writes inside the project given (INV-13.4), and it binds the publication to the
approved render and its hash, so that later steps upload the verified bytes.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

from mcc.publishing.domain.publication import (
    DRAFTED,
    Draft,
    Status,
    drafted,
    may_have_gone_out,
)
from mcc.shared.api import (
    ACCOUNT_NOT_FOUND,
    ACCOUNT_NOT_LINKED,
    ALREADY_PUBLISHED,
    DUPLICATE_CONTENT,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    PUBLICATION_INVALID,
    RENDER_CHANGED,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import (
    Impediment,
    ProjectChange,
    SendPermission,
    StoredPublications,
    TextStore,
)


# What stops a draft, by the error it gives, in this order. The rest only stops sending and is
# answered in `data.blocks`: a paused project or a disabled account may still be drafted.
class Stop(NamedTuple):
    code: str
    # Impediments, or other names of what stands in the way.
    impediments: tuple[str, ...]


STOPS: tuple[Stop, ...] = (
    Stop(
        MANIFEST_INVALID,
        (
            Impediment.PROJECT_UNREADABLE,
            Impediment.STORE_UNIDENTIFIED,
            Impediment.HISTORY_UNREADABLE,
            Impediment.HISTORY_FROM_THE_FUTURE,
            Impediment.ACCOUNT_UNREADABLE,
            Impediment.VIDEO_UNREADABLE,
            Impediment.PUBLICATION_UNREADABLE,
        ),
    ),
    Stop(ACCOUNT_NOT_FOUND, (Impediment.ACCOUNT_NOT_FOUND,)),
    Stop(ACCOUNT_NOT_LINKED, (Impediment.ACCOUNT_NOT_LINKED,)),
    Stop(PUBLICATION_INVALID, (Impediment.PLATFORM_UNSUPPORTED,)),
    Stop(ALREADY_PUBLISHED, (Impediment.ALREADY_PUBLISHED,)),
    Stop(RENDER_CHANGED, (Impediment.RENDER_CHANGED,)),
    Stop(
        INVALID_TRANSITION,
        (
            Impediment.PROJECT_ARCHIVED,
            Impediment.NOT_APPROVED,
            Impediment.APPROVAL_MISSING,
            Impediment.APPROVAL_MISMATCH,
            Impediment.APPROVAL_REVOKED,
            Impediment.RENDER_MISSING,
            Impediment.RENDER_OUTSIDE,
            Impediment.RENDER_UNREADABLE,
            Impediment.STATE_CHANGED,
        ),
    ),
)
_HINT = "Corrige la causa y repite la orden."
_HINTS = {
    INVALID_TRANSITION: "Solo se redacta un vídeo aprobado cuyo render sigue siendo el aprobado.",
    PUBLICATION_INVALID: "Hoy solo se publica en Instagram.",
    ALREADY_PUBLISHED: "Lo enviado no se redacta ni se envía de nuevo.",
}


def require_video_manifests(found: StoredPublications) -> None:
    """A folder of publications whose video cannot be read may hide what went out."""
    if found.orphans:
        raise CommandError(
            MANIFEST_INVALID,
            f"Hay publicaciones sin un `video.json` que se pueda leer: «{found.orphans[0]}».",
            "Espera a que termine de sincronizar o repara el vídeo.",
            details={"path": found.orphans[0]},
        )


class Codec(Protocol):
    def parse(self, path: str, content: bytes) -> dict[str, Any]: ...

    def dump(self, path: str, document: dict[str, Any]) -> bytes: ...


@dataclass(frozen=True)
class Order:
    project_id: str
    video_id: str
    account_id: str
    actor: Actor
    request_id: str
    dry_run: bool


@dataclass(frozen=True)
class Drafting:
    # `publications/` of the video; raises for an unknown project or video.
    folder: Callable[[str, str, bool], TextStore]
    permission: Callable[[str, str, str], SendPermission]
    # Every publication of the account in every project.
    others: Callable[[str], StoredPublications]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec
    new_publication_id: Callable[[], str]

    def draft(self, order: Order, draft: Draft) -> CommandResult:
        # Before reading anything: a refused text is never repeated nor stored.
        if problem := draft.problem():
            field, reason = problem
            raise CommandError(
                PUBLICATION_INVALID,
                f"`{field}` {reason}.",
                _HINTS[PUBLICATION_INVALID],
                details={"field": field},
            )
        store = self.folder(order.project_id, order.video_id, not order.dry_run)
        permission = self.permission(order.project_id, order.video_id, order.account_id)
        name = f"{order.account_id}.json"
        # The identifiers were checked by `permission` before the name is used.
        content = store.read(name)
        previous = None if content is None else self._existing(name, content, order)
        self._require_draftable(order, permission)
        assert permission.render_id is not None and permission.sha256 is not None
        if draft.ai_label is False and permission.ai_generated:
            raise CommandError(
                PUBLICATION_INVALID,
                "Un vídeo generado lleva la etiqueta de contenido de IA.",
                _HINTS[PUBLICATION_INVALID],
                details={"field": "ai_label"},
            )
        document = drafted(
            draft,
            publication_id=self.new_publication_id(),
            video_id=order.video_id,
            account_id=order.account_id,
            render_id=permission.render_id,
            sha256=permission.sha256,
            ai_generated=bool(permission.ai_generated),
            previous=previous,
        )
        self._require_unique(order, document)
        changed = False
        warnings: tuple[WarningInfo, ...] = ()
        if document != previous:
            if order.dry_run:
                store.check(name)
                self.codec.dump(name, document)
            else:
                changed = store.write(name, self.codec.dump(name, document), content).changed
            if changed:
                status = "none" if previous is None else previous["status"]
                change = ProjectChange(
                    DRAFTED,
                    document["publication_id"],
                    status,
                    document["status"],
                    order.actor,
                    order.request_id,
                )
                warnings = self.note(order.project_id, change)
        data: dict[str, Any] = {
            "changed": changed,
            "publication": document,
            "blocks": sorted(permission.codes),
        }
        if order.dry_run:
            data["plan"] = {"changes": document != previous}
            text = "No se ha escrito nada."
        elif changed:
            text = f"Publicación redactada: {document['publication_id']}."
        else:
            text = "La publicación ya decía eso: no cambia nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def _existing(self, name: str, content: bytes, order: Order) -> dict[str, Any]:
        document = self.codec.parse(name, content)
        if (document["video_id"], document["account_id"]) != (order.video_id, order.account_id):
            raise CommandError(
                MANIFEST_INVALID,
                f"«{name}» es de otro vídeo o de otra cuenta.",
                _HINT,
                details={"path": name},
            )
        if may_have_gone_out(document):
            raise CommandError(
                ALREADY_PUBLISHED,
                "La publicación ya se envió, o pudo enviarse.",
                _HINTS[ALREADY_PUBLISHED],
                details={"publication_id": document["publication_id"]},
            )
        if document["status"] == Status.SCHEDULED:
            raise CommandError(
                INVALID_TRANSITION,
                "La publicación está programada: retírala antes de redactarla de nuevo.",
                _HINTS[INVALID_TRANSITION],
                details={"from": Status.SCHEDULED.value, "allowed": [Status.DRAFT.value]},
            )
        return document

    def _require_draftable(self, order: Order, permission: SendPermission) -> None:
        for stop in STOPS:
            found = [b for b in permission.impediments if b.code in stop.impediments]
            if found:
                about = "; ".join(f"{b.code} {b.detail or ''}".strip() for b in found)
                raise CommandError(
                    stop.code,
                    f"No se puede redactar: {about}.",
                    _HINTS.get(stop.code, _HINT),
                    details={"impediments": sorted(permission.codes)},
                )
        if permission.render_id is None:
            raise CommandError(
                INVALID_TRANSITION,
                "No se puede redactar: no hay un render aprobado y comprobado.",
                _HINTS[INVALID_TRANSITION],
                details={"impediments": sorted(permission.codes)},
            )

    def _require_unique(self, order: Order, document: dict[str, Any]) -> None:
        """INV-7.1: the same file is not sent twice through one account, in any project."""
        found = self.others(order.account_id)
        for stored in found.files:
            other = self.codec.parse(stored.path, stored.content)
            # This video's own file was refused before if it went out.
            if other["sha256"] == document["sha256"] and may_have_gone_out(other):
                raise CommandError(
                    DUPLICATE_CONTENT,
                    "Ese mismo archivo ya salió, o pudo salir, por esta cuenta.",
                    _HINT,
                    details={"publication_id": other["publication_id"]},
                )
        require_video_manifests(found)
