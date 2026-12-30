"""`mcc publish schedule` and `unschedule` (story 5.3).

Neither contacts a network. Both move a publication only along its state machine, with a
checked write inside the project given (INV-13.4).
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.publishing.application.checks import (
    ONLY_SENDING,
    Files,
    identity_twin,
    permission_stop,
    same_file_elsewhere,
    unidentified_send,
)
from mcc.publishing.application.draft import Codec, Order, Stop, require_video_manifests
from mcc.publishing.domain.publication import (
    SCHEDULED,
    UNSCHEDULED,
    Status,
    can_move,
    may_have_gone_out,
    taken_back,
    text_problem,
    unfit_text,
)
from mcc.shared.api import (
    ALREADY_PUBLISHED,
    DUPLICATE_CONTENT,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    PUBLICATION_INVALID,
    PUBLICATION_NOT_FOUND,
    RENDER_CHANGED,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import ProjectChange, SendPermission, StoredPublications, TextStore

# The story gives no figure: a year ahead is taken for a mistyped date (see decisions).
MAX_AHEAD: Final = timedelta(days=366)
_TIME: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})")
_HINT: Final = "Corrige la causa y repite la orden."


def parse_time(value: str, now: datetime) -> datetime:
    """E05-REQ-05.3: an instant with its offset, later than now. The value is not repeated."""
    reason = None
    moment = None
    if _TIME.fullmatch(value) and value.isascii():
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            moment = None
    if moment is None:
        reason = "no es una hora con desfase, como `2027-01-31T18:30+01:00`"
    elif moment <= now:
        reason = "ya ha pasado"
    elif moment - now > MAX_AHEAD:
        reason = f"está a más de {MAX_AHEAD.days} días"
    if moment is None or reason is not None:
        raise CommandError(
            PUBLICATION_INVALID,
            f"`at` {reason}.",
            "Indica una hora futura con su desfase horario.",
            details={"field": "at"},
        )
    return moment


@dataclass(frozen=True)
class Publications:
    """What both orders need of the store."""

    # `publications/` of the video; raises for an unknown project or video.
    folder: Callable[[str, str, bool], TextStore]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    codec: Codec

    def load(self, order: Order, store: TextStore) -> tuple[bytes, dict[str, Any]]:
        name = f"{order.account_id}.json"
        content = store.read(name)
        if content is None:
            raise CommandError(
                PUBLICATION_NOT_FOUND,
                "El vídeo no tiene una publicación para esa cuenta.",
                "Redáctala antes con `mcc publish draft`.",
            )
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
                "Lo enviado no se programa ni se retira.",
                details={"publication_id": document["publication_id"]},
            )
        return content, document

    def save(
        self,
        order: Order,
        store: TextStore,
        content: bytes,
        previous: Mapping[str, Any],
        document: dict[str, Any],
        event: str,
    ) -> tuple[bool, tuple[WarningInfo, ...]]:
        """Writes only a change, only over what was read, and records it."""
        name = f"{order.account_id}.json"
        if document == previous:
            return False, ()
        if order.dry_run:
            store.check(name)
            self.codec.dump(name, document)
            return False, ()
        if not store.write(name, self.codec.dump(name, document), content).changed:
            return False, ()
        change = ProjectChange(
            event,
            document["publication_id"],
            previous["status"],
            document["status"],
            order.actor,
            order.request_id,
        )
        return True, self.note(order.project_id, change)


@dataclass(frozen=True)
class Scheduling:
    publications: Publications
    permission: Callable[[str, str, str], SendPermission]
    files: Files
    # Every publication of every project.
    others: Callable[[], StoredPublications]
    now: Callable[[], datetime]

    def schedule(self, order: Order, at: str, source: str | None) -> CommandResult:
        # Before reading anything: what is refused here is never repeated nor stored.
        return self.schedule_for(order, parse_time(at, self.now()), source)

    def schedule_for(self, order: Order, moment: datetime, source: str | None) -> CommandResult:
        """The same with a moment that is known to be right, as now for a reserve."""
        if source is not None and (not source.strip() or text_problem(source)):
            raise CommandError(
                PUBLICATION_INVALID,
                "`source` está vacío o no se puede guardar.",
                "Indica la referencia al mensaje de Miguel.",
                details={"field": "source"},
            )
        store = self.publications.folder(order.project_id, order.video_id, not order.dry_run)
        permission = self.permission(order.project_id, order.video_id, order.account_id)
        content, previous = self.publications.load(order, store)
        if field := unfit_text(previous):
            raise CommandError(
                PUBLICATION_INVALID,
                f"`{field}` de la publicación no se puede usar.",
                "Redacta la publicación de nuevo.",
                details={"field": field},
            )
        _require_no_stop(permission)
        document = self._scheduled(previous, permission, moment, source)
        _require_approved_render(permission, previous)
        if found := self.files.violations(order.project_id, previous, permission.ai_generated):
            broken = "; ".join(f"{v.rule}: {v.measured} (límite: {v.limit})" for v in found)
            raise CommandError(
                PUBLICATION_INVALID,
                f"La publicación no cumple los límites de la red: {broken}.",
                _HINT,
                details={"violations": [v.document() for v in found]},
            )
        self._require_once(order.project_id, previous, document["source"])
        # Asked again: a revocation may have arrived while the file was measured.
        permission = self.permission(order.project_id, order.video_id, order.account_id)
        _require_no_stop(permission)
        _require_approved_render(permission, previous)
        changed, warnings = self.publications.save(
            order, store, content, previous, document, SCHEDULED
        )
        data: dict[str, Any] = {
            "changed": changed,
            "publication": document,
            "scheduled_at_local": _local(document["scheduled_at"], permission.timezone),
            "blocks": sorted(permission.codes),
        }
        if order.dry_run:
            data["plan"] = {"changes": document != previous}
            text = "No se ha escrito nada."
        elif changed:
            text = f"Programada para {data['scheduled_at_local'] or document['scheduled_at']}."
        else:
            text = "Ya estaba programada así: no cambia nada."
        return CommandResult(data=data, text=text, warnings=warnings)

    def _scheduled(
        self,
        previous: dict[str, Any],
        permission: SendPermission,
        moment: datetime,
        source: str | None,
    ) -> dict[str, Any]:
        """The document after scheduling; a repeat leaves it, and its copy, as it was."""
        status = Status(previous["status"])
        if status == Status.SCHEDULED:
            same = datetime.fromisoformat(previous["scheduled_at"]) == moment
            if same and source in (None, previous["source"]):
                return previous
        if not can_move(status, Status.SCHEDULED):
            raise CommandError(
                INVALID_TRANSITION,
                "La publicación ya está programada: retírala antes de cambiarla.",
                "Usa `mcc publish unschedule` y programa de nuevo.",
                details={"from": status.value, "allowed": [Status.DRAFT.value]},
            )
        experiment = permission.experiment
        copy = None
        if experiment is not None:
            copy = {k: experiment[k] for k in ("learning_id", "variable", "format", "hook")}
        return previous | {
            "status": Status.SCHEDULED.value,
            "scheduled_at": moment.isoformat(),
            "experiment": copy,
            "source": source,
        }

    def _require_once(
        self, project_id: str, publication: Mapping[str, Any], source: str | None
    ) -> None:
        found = self.others()
        codec = self.publications.codec
        others = [(o.project_id, codec.parse(o.path, o.content)) for o in found.files]
        if identity_twin(project_id, publication, others):
            raise CommandError(
                MANIFEST_INVALID,
                "Otra publicación tiene el mismo `publication_id`.",
                "Una de las dos es una copia: retira o corrige la que sobre.",
                details={"publication_id": publication["publication_id"]},
            )
        if (unknown := unidentified_send(publication, others)) is not None:
            raise CommandError(
                DUPLICATE_CONTENT,
                "No consta qué archivo tiene un envío de esta cuenta: podría ser este.",
                "Recupera el archivo o su huella y repite la importación, o que Miguel lo "
                "confirme en `owner_confirmation` de esa publicación.",
                details={"publication_id": unknown["publication_id"]},
            )
        duplicate, unconfirmed = same_file_elsewhere(project_id, publication, others, source)
        if duplicate is not None:
            raise CommandError(
                DUPLICATE_CONTENT,
                "Ese mismo archivo ya salió, pudo salir o está programado en esta cuenta.",
                _HINT,
                details={"publication_id": duplicate["publication_id"]},
            )
        if unconfirmed is not None:
            raise CommandError(
                DUPLICATE_CONTENT,
                "Ese mismo archivo tiene una publicación en otra cuenta.",
                "Si Miguel lo quiere en las dos, repite con `--source` y la referencia.",
                details={"publication_id": unconfirmed["publication_id"]},
            )
        require_video_manifests(found)


@dataclass(frozen=True)
class Unscheduling:
    """Taking a time back only stops a send, so it asks no permission."""

    publications: Publications
    require_account_identifier: Callable[[str], None]

    def unschedule(self, order: Order) -> CommandResult:
        self.require_account_identifier(order.account_id)
        store = self.publications.folder(order.project_id, order.video_id, not order.dry_run)
        content, previous = self.publications.load(order, store)
        status = Status(previous["status"])
        document = previous
        if status != Status.DRAFT:
            if not can_move(status, Status.DRAFT):
                raise CommandError(
                    INVALID_TRANSITION,
                    f"Una publicación en {status.value} no está programada.",
                    "Solo se retira lo programado.",
                    details={"from": status.value, "allowed": []},
                )
            document = taken_back(previous)
        changed, warnings = self.publications.save(
            order, store, content, previous, document, UNSCHEDULED
        )
        data: dict[str, Any] = {
            "changed": changed,
            "publication_id": document["publication_id"],
            "status": document["status"],
        }
        if order.dry_run:
            data["plan"] = {"changes": document != previous}
            text = "No se ha escrito nada."
        elif changed:
            text = "Publicación retirada: vuelve a borrador."
        else:
            text = "No estaba programada: no cambia nada."
        return CommandResult(data=data, text=text, warnings=warnings)


def _require_approved_render(permission: SendPermission, publication: Mapping[str, Any]) -> None:
    approved = (permission.render_id, permission.sha256)
    # An imported draft of a file that is gone names none: it matches nothing.
    if publication["sha256"] is None or approved != (
        publication["render_id"],
        publication["sha256"],
    ):
        raise CommandError(
            RENDER_CHANGED,
            "La publicación es de otro render que el aprobado.",
            "Redáctala de nuevo con `mcc publish draft`.",
        )


def _require_no_stop(permission: SendPermission) -> None:
    stopping = permission.codes - ONLY_SENDING
    if not stopping:
        return
    found = [b for b in permission.impediments if b.code in stopping]
    about = "; ".join(f"{b.code} {b.detail or ''}".strip() for b in found)
    # One that no table knows yet stops too.
    stop = permission_stop(stopping) or Stop(INVALID_TRANSITION, ())
    raise CommandError(
        stop.code,
        f"No se puede programar: {about}.",
        _HINT,
        details={"impediments": sorted(permission.codes)},
    )


def _local(scheduled_at: str, zone: str | None) -> str | None:
    """The time in the zone of the account; None if the account has none that exists."""
    if zone is None:
        return None
    return datetime.fromisoformat(scheduled_at).astimezone(ZoneInfo(zone)).isoformat()
