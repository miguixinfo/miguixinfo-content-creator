"""Create and show accounts, which the projects of the store share (E02-REQ-02)."""

import zoneinfo
from collections.abc import Callable, Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from typing import Any, Final

from mcc.shared.api import (
    ACCOUNT_NOT_FOUND,
    ALREADY_EXISTS,
    INVALID_CREDENTIAL_REF,
    INVALID_IDENTIFIER,
    INVALID_TIMEZONE,
    MANIFEST_INVALID,
    REVISION_CONFLICT,
    USAGE_ERROR,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
    shown,
)
from mcc.workspace.application.projects import Manifests, Projects, sync_warnings
from mcc.workspace.application.status import ProjectChange
from mcc.workspace.domain.permissions import (
    ACCOUNT_FILE,
    ACCOUNTS,
    LAST_RESERVE,
    MAX_PER_DAY,
    MAX_STALE_H,
    NewAccount,
    account_document,
    is_credential_ref,
    is_text,
    local_clock,
    public_account,
)
from mcc.workspace.domain.project import PROJECT_FILE, STORE_FILE, is_project_id

# Names that mean whatever the machine that reads them is set to, or nothing.
_NOT_ZONES = frozenset({"localtime", "Factory"})
# The limits given, by their name in the manifest; None empties one.
Limits = Mapping[str, int | str | None]
LIMITS_SET: Final = "account.limits_set"


@dataclass(frozen=True)
class CredentialChange:
    changed: bool
    previous: str
    warnings: tuple[WarningInfo, ...]


@dataclass(frozen=True)
class LimitsOrder:
    account_id: str
    actor: Actor
    request_id: str
    dry_run: bool


@dataclass(frozen=True)
class Accounts:
    projects: Projects
    # Adds the event of a change to the history of a project.
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]

    def create(self, new: NewAccount, dry_run: bool) -> CommandResult:
        _check(new)
        manifests, settings = self.projects.open_store(writes=not dry_run)
        store = manifests.root()
        folder = manifests.account(new.account_id)
        with ExitStack() as locks:
            if not dry_run:
                # The store before the account, as with projects.
                for key in (store.path(STORE_FILE), folder.path(ACCOUNT_FILE)):
                    locks.enter_context(self.projects.lock(settings, key))
            identified = store.read(STORE_FILE) is not None
            existing = folder.read(ACCOUNT_FILE)
            if existing is not None:
                _require_own_folder(folder.path(ACCOUNT_FILE), existing, new.account_id)
                if fields := new.differences(existing):
                    raise CommandError(
                        ALREADY_EXISTS,
                        f"Ya existe la cuenta «{new.account_id}» con otros datos.",
                        "Usa otro identificador o consúltala con `mcc account show`.",
                        details={"account_id": new.account_id, "fields": fields},
                    )
            document = existing if existing is not None else account_document(new)
            writes = []
            if not identified:
                writes.append((store, STORE_FILE, self.projects.new_store(), STORE_FILE))
            if existing is None:
                relative = f"{ACCOUNTS}/{new.account_id}/{ACCOUNT_FILE}"
                writes.append((folder, ACCOUNT_FILE, document, relative))
            # Every write is checked before the first one, so that a refusal leaves nothing.
            for target, name, content, _ in writes:
                target.check(name, content)
            written = [] if dry_run else [t.create(n, c) for t, n, c, _ in writes]
        changed = any(write.changed for write in written)
        data: dict[str, Any] = {"changed": changed, "account": public_account(document)}
        if dry_run:
            data["plan"] = {"creates": [relative for *_, relative in writes]}
            text = f"La cuenta «{new.account_id}»: no se ha escrito nada."
        elif changed:
            text = f"Cuenta «{new.account_id}» creada, con la publicación apagada."
        else:
            text = f"La cuenta «{new.account_id}» ya existía: no cambia nada."
        return CommandResult(data=data, text=text, warnings=sync_warnings(*written))

    def show(self, account_id: str) -> CommandResult:
        require_account_identifier(account_id)
        manifests, _ = self.projects.open_store(writes=False)
        manifests.root().read(STORE_FILE)
        account = public_account(require_account(manifests, account_id))
        folder = manifests.account(account_id).path("")
        lines = [f"{key}: {value}" for key, value in account.items()]
        return CommandResult(
            data={"account": account, "path": folder}, text="\n".join([*lines, f"path: {folder}"])
        )

    def set_limits(self, order: LimitsOrder, limits: Limits) -> CommandResult:
        """E05-REQ-10.4: only what is given changes, and None empties it.

        It never touches `publishing.enabled` nor gives permission to publish.
        """
        require_account_identifier(order.account_id)
        _check_limits(limits)
        manifests, settings = self.projects.open_store(writes=not order.dry_run)
        folder = manifests.account(order.account_id)
        warnings: tuple[WarningInfo, ...] = ()
        changed = False
        key = folder.path(ACCOUNT_FILE)
        with nullcontext() if order.dry_run else self.projects.lock(settings, key):
            require_account(manifests, order.account_id)
            found = folder.load(ACCOUNT_FILE)
            assert found is not None  # it was just required, under the lock
            before = found.document["publishing"]
            document = found.document | {"publishing": before | dict(limits)}
            differs = document != found.document
            if differs and order.dry_run:
                folder.check(ACCOUNT_FILE, document)
            elif differs:
                written = folder.replace(ACCOUNT_FILE, document, found.fingerprint)
                changed, warnings = True, sync_warnings(written)
        if changed:
            # The account has no history of its own: it goes in that of each project that uses it.
            told = (_limits_text(before, limits), _limits_text(limits, limits))
            for project_id in _projects_of(manifests, order.account_id):
                warnings += self._noted(project_id, order, told)
        data: dict[str, Any] = {"changed": changed, "account": public_account(document)}
        text = f"Límites de «{order.account_id}» guardados."
        if not changed:
            text = f"«{order.account_id}»: no se ha escrito nada."
        if order.dry_run:
            data["plan"] = {"changes": differs}
        return CommandResult(data=data, text=text, warnings=warnings)

    def _noted(
        self, project_id: str, order: LimitsOrder, told: tuple[str, str]
    ) -> tuple[WarningInfo, ...]:
        change = ProjectChange(LIMITS_SET, order.account_id, *told, order.actor, order.request_id)
        try:
            return self.note(project_id, change)
        except CommandError as error:
            # The manifest rules (E02-REQ-06.2).
            return (WarningInfo("EVENT_NOT_RECORDED", error.message),)

    def set_credential_status(
        self, account_id: str, status: str, credential_ref: str
    ) -> CredentialChange:
        """E05-REQ-12.1 and 12.5, only while the account has that credential.

        It never touches `publishing.enabled`.
        """
        require_account_identifier(account_id)
        manifests, settings = self.projects.open_store(writes=True)
        folder = manifests.account(account_id)
        with self.projects.lock(settings, folder.path(ACCOUNT_FILE)):
            require_account(manifests, account_id)
            found = folder.load(ACCOUNT_FILE)
            assert found is not None  # it was just required, under the lock
            if found.document["credential_ref"] != credential_ref:
                raise CommandError(
                    REVISION_CONFLICT,
                    f"«{account_id}» ya usa otra credencial.",
                    "Repite la orden con la nueva.",
                )
            previous = found.document["credential_status"]
            if previous == status:
                return CredentialChange(False, previous, ())
            document = found.document | {"credential_status": status}
            written = folder.replace(ACCOUNT_FILE, document, found.fingerprint)
        return CredentialChange(True, previous, sync_warnings(written))


@dataclass(frozen=True)
class AccountPublishing:
    """How an account publishes, for the queue (AD-13 and AD-15)."""

    enabled: bool
    # The machine that sends: `cloud` or `local`.
    runner: str
    # None if the account does not say.
    max_per_day: int | None
    # Hours after which what is due no longer goes out; None if the account does not say.
    stale_after_h: int | None
    # When a reserve may go out if the day is empty, in the zone of the account.
    reserve_after: str | None
    # None if it does not exist.
    timezone: str | None
    platform: str
    # Its name on the network, and that of its credential.
    handle: str
    credential_ref: str
    # What the network last said of it: `valid`, `invalid` or `unknown`.
    credential_status: str


def publishing_of(account: dict[str, Any]) -> AccountPublishing:
    settings, zone = account["publishing"], account["timezone"]
    return AccountPublishing(
        settings["enabled"],
        settings["runner"],
        settings["max_per_day"],
        settings["stale_after_h"],
        settings["reserve_after"],
        zone if is_timezone(zone) else None,
        account["platform"],
        account["handle"],
        account["credential_ref"],
        account["credential_status"],
    )


def is_timezone(name: str) -> bool:
    return name not in _NOT_ZONES and name in zoneinfo.available_timezones()


def require_account(manifests: Manifests, account_id: str) -> dict[str, Any]:
    """The whole manifest of an account that exists and is valid."""
    folder = manifests.account(account_id)
    document = folder.read(ACCOUNT_FILE)
    if document is None:
        raise CommandError(
            ACCOUNT_NOT_FOUND,
            f"No existe la cuenta «{shown(account_id)}».",
            "Créala con `mcc account create`.",
            details={"account_id": shown(account_id)},
        )
    _require_own_folder(folder.path(ACCOUNT_FILE), document, account_id)
    return document


def require_account_identifier(account_id: str) -> None:
    # The value is not repeated: it could be a secret typed in the wrong place.
    if not is_project_id(account_id):
        raise CommandError(
            INVALID_IDENTIFIER,
            "El identificador de la cuenta no está en kebab-case.",
            "Usa minúsculas sin acentos, números y guiones sueltos, hasta 64 caracteres.",
        )


def _check_limits(limits: Limits) -> None:
    if not limits:
        raise CommandError(
            USAGE_ERROR, "No se ha indicado ningún límite.", "Añade al menos una opción."
        )
    # A delay of zero would take back everything as soon as it is due.
    ranges = {"max_per_day": (0, MAX_PER_DAY), "stale_after_h": (1, MAX_STALE_H)}
    for name, value in limits.items():
        if value is None:
            continue
        if isinstance(value, str):
            clock = local_clock(value)
            right = clock is not None and clock <= LAST_RESERVE
            rule = f"una hora como `20:48`, hasta las {LAST_RESERVE:%H:%M}"
        else:
            low, high = ranges[name]
            right, rule = low <= value <= high, f"un número de {low} a {high}"
        if not right:
            raise CommandError(
                MANIFEST_INVALID,
                f"El valor de `{name}` no es {rule}.",
                "Repite la orden con otro valor, o con `none` para dejarlo vacío.",
                details={"field": name},
            )


def _limits_text(values: Mapping[str, Any], names: Mapping[str, object]) -> str:
    return " ".join(
        f"{name}={'none' if values[name] is None else values[name]}" for name in sorted(names)
    )


def _projects_of(manifests: Manifests, account_id: str) -> list[str]:
    """Those that use the account. One that cannot be read has no history to write in."""
    found = []
    for project_id in manifests.project_ids():
        try:
            project = manifests.project(project_id).read(PROJECT_FILE)
        except CommandError:
            continue
        if project is not None and account_id in project["accounts"]:
            found.append(project_id)
    return found


def _check(new: NewAccount) -> None:
    """Nothing of what is refused is repeated."""
    if not is_credential_ref(new.credential_ref):
        raise CommandError(
            INVALID_CREDENTIAL_REF,
            "`--credential-ref` no tiene forma de nombre de credencial.",
            "Indica el nombre con el que está guardada, nunca su valor: por ejemplo "
            "`INSTAGRAM_PRINCIPAL`.",
        )
    require_account_identifier(new.account_id)
    if not is_timezone(new.timezone):
        raise CommandError(
            INVALID_TIMEZONE,
            "La zona horaria no existe.",
            "Usa un nombre de la base de zonas horarias, como `Europe/Madrid`.",
        )
    if not is_text(new.handle):
        raise CommandError(
            MANIFEST_INVALID,
            "El valor de `handle` está vacío o no es un texto en UTF-8.",
            "Repite la orden con un texto.",
            details={"field": "handle"},
        )


def _require_own_folder(path: str, document: dict[str, Any], account_id: str) -> None:
    if document["account_id"] != account_id:
        raise CommandError(
            MANIFEST_INVALID,
            f"«{path}»: `account_id` no coincide con el nombre de su carpeta.",
            "Corrige el campo o el nombre de la carpeta.",
            details={"path": path, "field": "account_id"},
        )
