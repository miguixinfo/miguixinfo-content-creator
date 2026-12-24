"""Create, list, show and validate projects (E02-REQ-01, E02-REQ-09).

Every order opens the store through the guard first and uses only the paths it returns.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    ALREADY_EXISTS,
    INVALID_IDENTIFIER,
    MANIFEST_INVALID,
    PROJECT_NOT_FOUND,
    CommandError,
    CommandResult,
)
from mcc.workspace.application.config import Workspace
from mcc.workspace.domain.config import CONTENT_ROOT
from mcc.workspace.domain.project import (
    PROJECT_FILE,
    PROJECTS,
    STORE_FILE,
    NewProject,
    is_project_id,
    project_document,
)

Document = dict[str, Any]


class ManifestStore(Protocol):
    """The manifests of one folder: a project, or the root of the store (AD-7, AD-29).

    A name that leaves the folder is rejected with `PATH_OUTSIDE_PROJECT`.
    """

    def path(self, name: str) -> str: ...

    def read(self, name: str) -> Document | None:
        """The whole document, unknown fields too; None if there is no file."""
        ...

    def check(self, name: str, document: Mapping[str, Any]) -> None:
        """Raise what `write` would raise, without writing."""
        ...

    def write(self, name: str, document: Mapping[str, Any]) -> None:
        """Replace the manifest in one step, only if the document is valid."""
        ...


class Manifests(Protocol):
    def root(self) -> ManifestStore: ...

    def project(self, project_id: str) -> ManifestStore: ...

    def project_ids(self) -> list[str]:
        """The folders that hold a project manifest, in order."""
        ...


@dataclass(frozen=True)
class Projects:
    workspace: Workspace
    manifests: Callable[[str], Manifests]
    new_store: Callable[[], Document]

    def create(self, new: NewProject, dry_run: bool) -> CommandResult:
        _require_identifier(new.project_id)
        if field := new.blank_field():
            raise CommandError(
                MANIFEST_INVALID,
                f"El valor de `{field}` está vacío o no es un texto en UTF-8.",
                "Repite la orden con un texto.",
                details={"field": field},
            )
        manifests = self._open(writes=not dry_run)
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
        if not dry_run:
            for folder, name, content in writes:
                folder.write(name, content)
        data: Document = {"changed": bool(creates) and not dry_run, "project": document}
        if dry_run:
            data["plan"] = {"creates": creates}
            text = f"Se crearía: {', '.join(creates)}." if creates else "No se crearía nada."
        elif creates:
            text = f"Proyecto «{new.project_id}» creado."
        else:
            text = f"El proyecto «{new.project_id}» ya existía: no cambia nada."
        return CommandResult(data=data, text=text)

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
        """One project, or every one of them, and the manifest of the store. Writes nothing."""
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
                _require(manifests, name)
                items.append(manifests.project(name).path(PROJECT_FILE))
            except CommandError as error:
                failures.append(error)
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

    def _open_to_read(self) -> Manifests:
        """Refuses a store that `create` and `validate` would refuse."""
        manifests = self._open()
        manifests.root().read(STORE_FILE)
        return manifests

    def _open(self, writes: bool = True) -> Manifests:
        """The manifests under the checked store. A dry run leaves even the host unsaved."""
        settings = self.workspace.settings({})
        if writes:
            settings, _ = self.workspace.open_store(settings)
        else:
            settings = self.workspace.check(settings)
        root = settings[CONTENT_ROOT].value
        assert root is not None  # the guard rejects a missing store
        return self.manifests(root)


def _require_identifier(project_id: str) -> None:
    if not is_project_id(project_id):
        raise CommandError(
            INVALID_IDENTIFIER,
            "El identificador del proyecto no está en kebab-case.",
            "Usa minúsculas sin acentos, números y guiones sueltos, hasta 64 caracteres: "
            "por ejemplo `viajes-en-moto`.",
            details={"project_id": project_id},
        )


def _load(store: ManifestStore, project_id: str) -> Document | None:
    document = store.read(PROJECT_FILE)
    if document is not None and document["project_id"] != project_id:
        path = store.path(PROJECT_FILE)
        raise CommandError(
            MANIFEST_INVALID,
            f"«{path}»: `project_id` no coincide con el nombre de su carpeta.",
            "Corrige el campo o el nombre de la carpeta.",
            details={"path": path, "field": "project_id"},
        )
    return document


def _require(manifests: Manifests, project_id: str) -> Document:
    document = _load(manifests.project(project_id), project_id)
    if document is None:
        raise CommandError(
            PROJECT_NOT_FOUND,
            f"No existe el proyecto «{project_id}».",
            "Consulta los que hay con `mcc project list`.",
            details={"project_id": project_id},
        )
    return document


def _failed(failures: list[CommandError], data: Document, text: str) -> CommandError:
    """The first failure, with what could be read as partial result."""
    first = failures[0]
    return CommandError(
        first.code, first.message, first.hint, details=first.details, data=data, text=text
    )
