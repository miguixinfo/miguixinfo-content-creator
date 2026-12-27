"""The accounts of a project, its authorizations and its budgets (E02-REQ-02, E02-REQ-03).

Every change follows the same path: read the manifest, decide, replace it only if it is still
the one read, and record it. The queries raise rather than permit when anything is unclear.
"""

from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from math import isfinite
from typing import Any

from mcc.shared.api import (
    ACCOUNT_NOT_LINKED,
    CONTENT_ROOT_NOT_WRITABLE,
    INVALID_TRANSITION,
    MANIFEST_INVALID,
    SYNC_REMOTE_INVALID,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    Event,
    WarningInfo,
    shown,
)
from mcc.workspace.application.accounts import (
    is_timezone,
    require_account,
    require_account_identifier,
)
from mcc.workspace.application.history import EventLog, record
from mcc.workspace.application.projects import Manifests, Projects, sync_warnings
from mcc.workspace.domain import permissions as rules
from mcc.workspace.domain import sync
from mcc.workspace.domain.config import HOST_ID
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    STORE_FILE,
    SendBlock,
    Status,
    send_block,
)

Document = dict[str, Any]
# The source of the revocations that linking an account makes.
RELINK = "relink"
# What to write, decided from the manifest just read; None when nothing would change.
Decision = Callable[[Manifests, Document], Document | rules.PermissionChange | None]


@dataclass(frozen=True)
class Order:
    """What every order that changes a project says."""

    project_id: str
    actor: Actor
    request_id: str
    dry_run: bool


@dataclass(frozen=True)
class Permissions:
    projects: Projects
    # The history of one project, given its folder.
    events: Callable[[str], EventLog]
    new_event_id: Callable[[], str]
    now: Callable[[], str]

    def add_account(self, order: Order, account_id: str) -> CommandResult:
        require_account_identifier(account_id)

        def decide(
            manifests: Manifests, project: Document
        ) -> Document | rules.PermissionChange | None:
            require_account(manifests, account_id)
            if account_id in project["accounts"]:
                return None
            document = project | {"accounts": [*project["accounts"], account_id]}
            # A permission from before this link, such as one left by unlinking by hand,
            # does not come back with it.
            return rules.revoke(document, account_id, self.now()) or document

        text = f"La cuenta «{account_id}» queda asociada a «{order.project_id}»."
        return self._change(order, decide, RELINK, text)

    def authorize(
        self,
        order: Order,
        account_id: str,
        mode: rules.Mode | None,
        formats: Sequence[str],
        revoking: bool,
        source: str,
    ) -> CommandResult:
        require_account_identifier(account_id)
        _require_source(source)
        if revoking and (mode is not None or formats):
            raise _usage("`--revoke` no admite `--mode` ni `--format`.")
        if not revoking and mode is None:
            raise _usage("Falta `--mode` (o `--revoke`).")
        if not all(rules.is_text(name) for name in formats):
            raise _usage("`--format` está vacío.")

        def decide(manifests: Manifests, project: Document) -> rules.PermissionChange | None:
            linked = account_id in project["accounts"]
            if mode is None:
                # Revoking needs no account file, but a mistyped name must not look done.
                if not linked and all(
                    e["account_id"] != account_id for e in project["authorizations"]
                ):
                    raise _not_linked(order.project_id, account_id)
                return rules.withdrawal(project, account_id, self.now())
            _require_not_archived(order.project_id, project)
            if not linked:
                raise _not_linked(order.project_id, account_id)
            require_account(manifests, account_id)
            return rules.grant(project, account_id, mode, formats, source, self.now())

        done = "retirada" if revoking else "registrada"
        text = f"Autorización de «{account_id}» {done} en «{order.project_id}»."
        return self._change(order, decide, source, text)

    def set_budget(
        self,
        order: Order,
        provider: str,
        unit: str,
        daily: float,
        monthly: float,
        source: str,
    ) -> CommandResult:
        _require_source(source)
        for field, name in (("provider", provider), ("unit", unit)):
            if not rules.is_service_name(name):
                raise _invalid_value(field)
        for field, amount in (("daily", daily), ("monthly", monthly)):
            if not isfinite(amount) or amount < 0:
                raise _invalid_value(field)

        def decide(manifests: Manifests, project: Document) -> rules.PermissionChange | None:
            _require_not_archived(order.project_id, project)
            return rules.set_budget(project, provider, unit, daily, monthly, source, self.now())

        text = f"Tope de {provider} ({unit}) registrado en «{order.project_id}»."
        return self._change(order, decide, source, text)

    def set_sync(
        self,
        order: Order,
        remote: str | None,
        include_raw: bool,
        off: bool,
        source: str | None,
    ) -> CommandResult:
        """E06-REQ-01.2. Uploading the originals is something Miguel decides (AD-20)."""
        if off and (remote is not None or include_raw or source is not None):
            raise _usage("`--off` no admite `--remote`, `--include-raw` ni `--source`.")
        if not off and remote is None:
            raise _usage("Falta `--remote` (o `--off`).")
        if include_raw and source is None:
            raise _usage("`--include-raw` pide `--source`.")
        if not include_raw and source is not None:
            raise _usage("`--source` solo acompaña a `--include-raw`.")
        if source is not None:
            _require_source(source)
        if remote is not None and not sync.is_sync_remote(remote):
            hint = (
                "Usa el nombre de un remoto de rclone y una carpeta, como `mccdrive:contenido`, "
                "sin claves ni opciones. La carpeta no puede llamarse `projects`, `accounts`, "
                "`shared` ni `_versions`."
            )
            if sync.is_decomposed_remote(remote):
                hint = (
                    "La carpeta lleva los acentos descompuestos (NFD), como a veces al copiar un "
                    "nombre desde el Mac. Vuelve a escribir a mano las letras acentuadas."
                )
            raise CommandError(
                SYNC_REMOTE_INVALID,
                "El remoto no sirve: debe ser `<nombre>:<carpeta>`.",
                hint,
                details={"field": "remote"},
            )

        def decide(manifests: Manifests, project: Document) -> rules.PermissionChange | None:
            if not off:
                _require_not_archived(order.project_id, project)
            return sync.set_sync(project, remote, include_raw, self.now())

        done = "desconectado de la nube" if off else "conectado a la nube"
        return self._change(order, decide, source, f"«{order.project_id}» queda {done}.")

    def set_cleanup(self, order: Order, after_days: str) -> CommandResult:
        """E06-REQ-10.3. Given as text, so that what is not a number is refused like 0."""
        if not (after_days.isascii() and after_days.isdigit() and len(after_days) <= 6) or not (
            days := int(after_days)
        ):
            raise CommandError(
                MANIFEST_INVALID,
                "El valor de `sync.cleanup_after_days` no sirve: son los días, 1 o más.",
                "Repite la orden con `--after-days` y un número entero, como 30.",
                details={"field": "sync.cleanup_after_days"},
            )

        def decide(manifests: Manifests, project: Document) -> rules.PermissionChange | None:
            _require_not_archived(order.project_id, project)
            return sync.set_cleanup(project, days, self.now())

        text = f"«{order.project_id}» recomienda limpiar a los {days} días de publicar."
        return self._change(order, decide, None, text)

    def publishing_approval(
        self, project_id: str, account_id: str, video_format: str | None = None
    ) -> rules.PublishingApproval:
        """INV-6.1."""
        require_account_identifier(account_id)
        manifests, project = self._read(project_id)
        if account_id not in project["accounts"]:
            raise _not_linked(project_id, account_id)
        account = require_account(manifests, account_id)
        return rules.publishing_approval(
            project,
            account,
            video_format,
            _block(manifests, project),
            is_timezone(account["timezone"]),
        )

    def spending_limit(self, project_id: str, provider: str, unit: str) -> rules.SpendingLimit:
        """INV-5.1."""
        manifests, project = self._read(project_id)
        return rules.spending_limit(project, provider, unit, _block(manifests, project))

    def _read(self, project_id: str) -> tuple[Manifests, Document]:
        manifests, _ = self.projects.open_project(project_id, writes=False)
        manifests.root().read(STORE_FILE)
        snapshot = self.projects.snapshot(manifests.project(project_id), project_id)
        return manifests, snapshot.document

    def _change(
        self, order: Order, decide: Decision, source: str | None, done: str
    ) -> CommandResult:
        project_id, dry_run = order.project_id, order.dry_run
        manifests, settings = self.projects.open_project(project_id, writes=not dry_run)
        store = manifests.project(project_id)
        warnings: tuple[WarningInfo, ...] = ()
        lock = nullcontext() if dry_run else self.projects.lock(settings, store.path(PROJECT_FILE))
        with lock:
            snapshot = self.projects.snapshot(store, project_id)
            decided = decide(manifests, snapshot.document)
            change = decided if isinstance(decided, rules.PermissionChange) else None
            document = decided.document if isinstance(decided, rules.PermissionChange) else decided
            if document is not None and dry_run:
                store.check(PROJECT_FILE, document)
            elif document is not None:
                # A revocation of nothing in force only has its line of history.
                only_recorded = document == snapshot.document
                if not only_recorded:
                    written = store.replace(PROJECT_FILE, document, snapshot.fingerprint)
                    warnings = sync_warnings(written)
                if change is not None:
                    host_id = settings[HOST_ID].value
                    assert host_id is not None  # the store was opened to write
                    event = Event(
                        event_id=self.new_event_id(),
                        at=change.at,
                        host_id=host_id,
                        actor=order.actor,
                        type=change.event_type,
                        subject_id=change.subject_id,
                        from_state=change.before,
                        to_state=change.after,
                        request_id=order.request_id,
                        source=source,
                    )
                    log = self.events(store.path(""))
                    if only_recorded:
                        _require_recorded(log, event)
                    else:
                        warnings += record(log, event)
        changed = document is not None and not dry_run
        data: Document = {
            "changed": changed,
            "project": snapshot.document if document is None else document,
        }
        if dry_run:
            data["plan"] = {"changes": document is not None}
            if change is not None:
                data["plan"] |= {"from": change.before, "to": change.after}
        if document is None:
            text = f"«{project_id}» ya lo tenía así: no cambia nada."
        elif dry_run:
            text = f"«{project_id}» cambiaría; no se ha escrito nada."
        else:
            text = done
        return CommandResult(data=data, text=text, warnings=warnings)


def _require_recorded(log: EventLog, event: Event) -> None:
    """For a change that is nothing but its event: losing it is a failure, not a warning."""
    if record(log, event):
        raise CommandError(
            CONTENT_ROOT_NOT_WRITABLE,
            "La retirada no se ha podido anotar en el historial: no consta.",
            "Revisa la carpeta `events` del proyecto y repite la orden.",
        )


def _block(manifests: Manifests, project: Document) -> SendBlock | None:
    return send_block(project["status"], manifests.paused())


def _require_not_archived(project_id: str, project: Document) -> None:
    """An archived project takes no new permission; revoking one is still possible."""
    if project["status"] == Status.ARCHIVED:
        raise CommandError(
            INVALID_TRANSITION,
            f"El proyecto «{project_id}» está archivado y no admite permisos nuevos.",
            "Un proyecto archivado ya no cambia; solo se pueden retirar autorizaciones.",
            details={"project_id": project_id, "status": Status.ARCHIVED.value},
        )


def _require_source(source: str) -> None:
    """E02-REQ-03.1: no permission without saying where it comes from."""
    if not rules.is_text(source):
        raise _usage("`--source` está vacío.")


def _usage(reason: str) -> CommandError:
    return CommandError(
        USAGE_ERROR,
        "Uso incorrecto de la orden.",
        "Consulta las órdenes y opciones con `mcc --help`.",
        details={"reason": reason},
    )


def _invalid_value(field: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"El valor de `{field}` no sirve para un tope.",
        "Usa nombres en minúsculas, como `elevenlabs` y `credits`, y cantidades de cero o más.",
        details={"field": field},
    )


def _not_linked(project_id: str, account_id: str) -> CommandError:
    return CommandError(
        ACCOUNT_NOT_LINKED,
        f"La cuenta «{shown(account_id)}» no está asociada al proyecto «{shown(project_id)}».",
        "Asóciala con `mcc project add-account`.",
        details={"project_id": shown(project_id), "account_id": shown(account_id)},
    )
