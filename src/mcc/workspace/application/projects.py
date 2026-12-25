"""Create, list, show and validate projects (E02-REQ-01, E02-REQ-09).

Every order opens the store through the guard first and uses only the paths it returns.
"""

from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    ALREADY_EXISTS,
    INVALID_IDENTIFIER,
    MANIFEST_INVALID,
    PROJECT_NOT_FOUND,
    CommandError,
    CommandResult,
    WarningInfo,
    shown,
)
from mcc.workspace.application.config import Workspace
from mcc.workspace.domain.config import CONTENT_ROOT, STATE_DIR, Setting
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    PROJECTS,
    STORE_FILE,
    NewProject,
    is_project_id,
    project_document,
)

Document = dict[str, Any]
WRITE_NOT_SYNCED = "WRITE_NOT_SYNCED"


@dataclass(frozen=True)
class Snapshot:
    """A manifest and the fingerprint of the file it was read from."""

    document: Document
    fingerprint: str


@dataclass(frozen=True)
class Written:
    """What a write did."""

    changed: bool = True
    # False if the file is in place but its folder could not be synced: a cut may lose it.
    synced: bool = True


class ManifestStore(Protocol):
    """The manifests of one folder: a project, or the root of the store (AD-7, AD-29).

    A name that leaves the folder is rejected with `PATH_OUTSIDE_PROJECT`.
    """

    def path(self, name: str) -> str: ...

    def parse(self, name: str, content: bytes) -> Document:
        """The manifest that `content` would be at `name`; raises if it is not a valid one."""
        ...

    def read(self, name: str) -> Document | None:
        """The whole document, unknown fields too; None if there is no file."""
        ...

    def load(self, name: str) -> Snapshot | None:
        """`read`, keeping what `replace` needs to tell whether the file changed."""
        ...

    def stamp(self, name: str) -> str | None:
        """What tells a changed file from the one seen before, without reading it.

        None if there is no file; empty while it is too recent to be trusted.
        """
        ...

    def present(self, name: str) -> bool:
        """Whether something has that name, even a link to nothing."""
        ...

    def replace(self, name: str, document: Mapping[str, Any], fingerprint: str) -> Written:
        """Swap in a valid manifest, only if the file is still the one read (E02-REQ-08).

        Otherwise it is left as it is and `REVISION_CONFLICT` is raised.
        """
        ...

    def check(self, name: str, document: Mapping[str, Any]) -> None:
        """Raise what `create` would raise for a document that is not valid or writable."""
        ...

    def create(self, name: str, document: Mapping[str, Any]) -> Written:
        """`replace`, only if there is no file yet.

        With the very same content already there nothing is written; with any other,
        `REVISION_CONFLICT` is raised.
        """
        ...


class Manifests(Protocol):
    def root(self) -> ManifestStore: ...

    def project(self, project_id: str) -> ManifestStore: ...

    def account(self, account_id: str) -> ManifestStore: ...

    def video(self, project_id: str, folder: str) -> ManifestStore: ...

    def project_ids(self) -> list[str]:
        """The folders that hold a project manifest, in order."""
        ...

    def video_folders(
        self, project_id: str, unreadable: list[CommandError] | None = None
    ) -> list[str]:
        """The folders of a project that hold a video manifest, in order.

        Raises when it cannot tell, unless `unreadable` is given: then a folder that cannot
        be looked into is left out and its failure is added there.
        """
        ...

    def publication_accounts(self, project_id: str, folder: str) -> list[str]:
        """The accounts that have a publication of the video, in order."""
        ...

    def publication_folders(self) -> list[tuple[str, str]]:
        """(project, video folder) of every `publications/` of the store."""
        ...

    def publication_files(self, project_id: str, folder: str) -> list[str]:
        """The names of every JSON file in `publications/`, conflict copies included."""
        ...

    def publication(self, project_id: str, folder: str, account_id: str) -> bytes | None:
        """The publication of a video for that account, as bytes; None if there is none."""
        ...

    def metric_accounts(self, project_id: str, folder: str) -> list[str]:
        """The accounts that have a `metrics/<account_id>.jsonl` in the video, in order."""
        ...

    def metrics(self, project_id: str, folder: str, account_id: str) -> bytes | None:
        """That file, or None if there is none."""
        ...

    def write_metrics(
        self,
        project_id: str,
        folder: str,
        account_id: str,
        content: bytes,
        previous: bytes | None,
    ) -> Written:
        """Put `content` there, only if the file is still `previous` (None: no file)."""
        ...

    def paused(self) -> bool:
        """Whether the whole store is paused; also when that cannot be told."""
        ...


class Locks(Protocol):
    """Makes processes of this machine take turns (E02-REQ-08.2). Never across machines."""

    def hold(self, key: str) -> AbstractContextManager[None]:
        """Waits for whoever holds `key`, up to a limit, then raises `WRITE_LOCKED`."""
        ...


@dataclass(frozen=True)
class Projects:
    workspace: Workspace
    manifests: Callable[[str], Manifests]
    new_store: Callable[[], Document]
    locks: Callable[[str], Locks]
    # The video manifests of a project of a kind: those that are valid, and the failures.
    check_videos: Callable[[Manifests, str, str], tuple[list[str], list[CommandError]]]

    def create(self, new: NewProject, dry_run: bool) -> CommandResult:
        _require_identifier(new.project_id)
        if field := new.blank_field():
            raise CommandError(
                MANIFEST_INVALID,
                f"El valor de `{field}` está vacío o no es un texto en UTF-8.",
                "Repite la orden con un texto.",
                details={"field": field},
            )
        manifests, settings = self._open_checked(writes=not dry_run)
        store = manifests.root()
        project = manifests.project(new.project_id)
        # A dry run writes nothing, so it has nothing to take turns for.
        with (
            nullcontext()
            if dry_run
            else _held(
                self.locks(_state_dir(settings)),
                store.path(STORE_FILE),
                project.path(PROJECT_FILE),
            )
        ):
            creates, document, written = self._create(manifests, new, dry_run)
        changed = any(write.changed for write in written)
        data: Document = {"changed": changed, "project": document}
        if dry_run:
            data["plan"] = {"creates": creates}
            text = f"Se crearía: {', '.join(creates)}." if creates else "No se crearía nada."
        elif changed:
            text = f"Proyecto «{new.project_id}» creado."
        else:
            text = f"El proyecto «{new.project_id}» ya existía: no cambia nada."
        return CommandResult(data=data, text=text, warnings=sync_warnings(*written))

    def _create(
        self, manifests: Manifests, new: NewProject, dry_run: bool
    ) -> tuple[list[str], Document, list[Written]]:
        """What is missing for the project and its manifest; writes it unless `dry_run`."""
        # Everything is read and checked before the first write.
        store = manifests.root()
        identified = store.read(STORE_FILE) is not None
        project = manifests.project(new.project_id)
        existing = _load(project, new.project_id)
        if existing is not None and (fields := new.differences(existing)):
            raise CommandError(
                ALREADY_EXISTS,
                f"Ya existe el proyecto «{new.project_id}» con otros datos.",
                "Usa otro identificador o consulta el proyecto con `mcc project show`.",
                details={"project_id": new.project_id, "fields": fields},
            )
        document = existing if existing is not None else project_document(new)
        creates: list[str] = []
        writes: list[tuple[ManifestStore, str, Document]] = []
        if not identified:
            creates.append(STORE_FILE)
            writes.append((store, STORE_FILE, self.new_store()))
        if existing is None:
            creates.append(f"{PROJECTS}/{new.project_id}/{PROJECT_FILE}")
            writes.append((project, PROJECT_FILE, document))
        # Every write is checked before the first one, so that a refusal leaves nothing.
        for folder, name, content in writes:
            folder.check(name, content)
        written = []
        if not dry_run:
            written = [folder.create(name, content) for folder, name, content in writes]
        return creates, document, written

    def list_all(self) -> CommandResult:
        manifests = self._open_to_read()
        items, failures = [], []
        for project_id in manifests.project_ids():
            try:
                document = _require(manifests, project_id)
            except CommandError as error:
                failures.append(error)
                continue
            keys = ("project_id", "name", "kind", "location", "status", "niche", "language")
            items.append({key: document.get(key) for key in keys})
        data = {"items": items, "next_cursor": None}
        lines = [f"{i['project_id']}: {i['name']} ({i['kind']}, {i['status']})" for i in items]
        text = "\n".join(lines) or "No hay proyectos."
        if failures:
            raise _failed(failures, data, text)
        return CommandResult(data=data, text=text)

    def show(self, project_id: str) -> CommandResult:
        _require_identifier(project_id)
        manifests = self._open_to_read()
        document = _require(manifests, project_id)
        folder = manifests.project(project_id).path("")
        lines = [f"{key}: {value}" for key, value in document.items()]
        return CommandResult(
            data={"project": document, "path": folder}, text="\n".join([*lines, f"path: {folder}"])
        )

    def validate(self, project_id: str | None) -> CommandResult:
        """One project, or every one, with its videos, and the store manifest. Writes nothing."""
        if project_id is not None:
            _require_identifier(project_id)
        manifests = self._open()
        store = manifests.root()
        items: list[str] = []
        failures: list[CommandError] = []
        try:
            if store.read(STORE_FILE) is not None:
                items.append(store.path(STORE_FILE))
        except CommandError as error:
            failures.append(error)
        for name in manifests.project_ids() if project_id is None else [project_id]:
            try:
                document = _require(manifests, name)
            except CommandError as error:
                failures.append(error)
                continue
            items.append(manifests.project(name).path(PROJECT_FILE))
            videos, broken = self.check_videos(manifests, name, document["kind"])
            items += videos
            failures += broken
        problems = [
            {"code": error.code, "message": error.message, **error.details} for error in failures
        ]
        data = {"items": items, "problems": problems, "changed": False}
        lines = [f"válido: {path}" for path in items]
        lines += [f"{error.code}: {error.message}" for error in failures]
        text = "\n".join(lines) or "No hay manifiestos."
        if failures:
            raise _failed(failures, data, text)
        return CommandResult(data=data, text=text)

    def open_project(self, project_id: str, writes: bool) -> tuple[Manifests, dict[str, Setting]]:
        """For an order about one project: its identifier and the store, both checked."""
        _require_identifier(project_id)
        return self._open_checked(writes)

    def open_store(self, writes: bool) -> tuple[Manifests, dict[str, Setting]]:
        """For an order about what the store shares, such as an account."""
        return self._open_checked(writes)

    def lock(self, settings: Mapping[str, Setting], key: str) -> AbstractContextManager[None]:
        return self.locks(_state_dir(settings)).hold(key)

    def snapshot(self, store: ManifestStore, project_id: str) -> Snapshot:
        return _snapshot(store, project_id)

    def _open_to_read(self) -> Manifests:
        """Refuses a store that `create` and `validate` would refuse."""
        manifests = self._open()
        manifests.root().read(STORE_FILE)
        return manifests

    def _open(self, writes: bool = True) -> Manifests:
        return self._open_checked(writes)[0]

    def _open_checked(self, writes: bool) -> tuple[Manifests, dict[str, Setting]]:
        """The manifests under the checked store. A dry run leaves even the host unsaved."""
        settings = self.workspace.settings({})
        if writes:
            settings, _ = self.workspace.open_store(settings)
        else:
            settings = self.workspace.check(settings)
        root = settings[CONTENT_ROOT].value
        assert root is not None  # the guard rejects a missing store
        return self.manifests(root), settings


def sync_warnings(*written: Written) -> tuple[WarningInfo, ...]:
    message = (
        "El cambio está escrito, pero no se ha podido asegurar en disco: un corte ahora "
        "podría perderlo. Compruébalo y revisa el almacén."
    )
    return tuple(WarningInfo(WRITE_NOT_SYNCED, message) for w in written if not w.synced)


def _state_dir(settings: Mapping[str, Setting]) -> str:
    state = settings[STATE_DIR].value
    assert state is not None  # it has a default
    return state


@contextmanager
def _held(locks: Locks, *keys: str) -> Iterator[None]:
    """Takes them in the order given: the store always before a project."""
    with ExitStack() as stack:
        for key in keys:
            stack.enter_context(locks.hold(key))
        yield


def _require_identifier(project_id: str) -> None:
    if not is_project_id(project_id):
        raise CommandError(
            INVALID_IDENTIFIER,
            "El identificador del proyecto no está en kebab-case.",
            "Usa minúsculas sin acentos, números y guiones sueltos, hasta 64 caracteres: "
            "por ejemplo `viajes-en-moto`.",
            details={"project_id": shown(project_id)},
        )


def _load(store: ManifestStore, project_id: str) -> Document | None:
    document = store.read(PROJECT_FILE)
    if document is not None:
        _require_own_folder(store, document, project_id)
    return document


def _require_own_folder(store: ManifestStore, document: Document, project_id: str) -> None:
    if document["project_id"] != project_id:
        path = store.path(PROJECT_FILE)
        raise CommandError(
            MANIFEST_INVALID,
            f"«{path}»: `project_id` no coincide con el nombre de su carpeta.",
            "Corrige el campo o el nombre de la carpeta.",
            details={"path": path, "field": "project_id"},
        )


def _require(manifests: Manifests, project_id: str) -> Document:
    document = _load(manifests.project(project_id), project_id)
    if document is None:
        raise _not_found(project_id)
    return document


def _snapshot(store: ManifestStore, project_id: str) -> Snapshot:
    """`_require`, for a manifest that is going to be written."""
    snapshot = store.load(PROJECT_FILE)
    if snapshot is None:
        raise _not_found(project_id)
    _require_own_folder(store, snapshot.document, project_id)
    return snapshot


def _not_found(project_id: str) -> CommandError:
    return CommandError(
        PROJECT_NOT_FOUND,
        f"No existe el proyecto «{shown(project_id)}».",
        "Consulta los que hay con `mcc project list`.",
        details={"project_id": shown(project_id)},
    )


def _failed(failures: list[CommandError], data: Document, text: str) -> CommandError:
    """The first failure, with what could be read as partial result."""
    first = failures[0]
    return CommandError(
        first.code, first.message, first.hint, details=first.details, data=data, text=text
    )
