"""`ManifestStore` on files: whole documents, written aside and then swapped in (AD-7).

A manifest is handled as the dictionary that was read, so a rewrite keeps the fields this
version does not know.
"""

import json
import os
import stat
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from mcc.shared.api import (
    CONTENT_ROOT_NOT_WRITABLE,
    MANIFEST_INVALID,
    PATH_OUTSIDE_PROJECT,
    SCHEMA_TOO_NEW,
    CommandError,
    SchemaDocument,
)
from mcc.workspace.adapters.outbound.manifest_models import ProjectModel, StoreModel
from mcc.workspace.domain.project import PROJECT_FILE, PROJECTS, SCHEMA_VERSION, STORE_FILE

MODELS: Mapping[str, type[BaseModel]] = {STORE_FILE: StoreModel, PROJECT_FILE: ProjectModel}
SCHEMA_NAMES: Mapping[str, str] = {
    STORE_FILE: "store.schema.json",
    PROJECT_FILE: "project.schema.json",
}
# What a new manifest gets; `mkstemp` alone would hide it from other users.
NEW_FILE_MODE = 0o644


class _Loader(yaml.SafeLoader):
    """`safe_load`, but a date stays the text that was written, as in JSON."""


_Loader.yaml_implicit_resolvers = {
    first: [(tag, regex) for tag, regex in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _from_yaml(text: str) -> Any:
    return yaml.load(text, Loader=_Loader)


def _to_yaml(document: Mapping[str, Any]) -> str:
    return yaml.safe_dump(dict(document), allow_unicode=True, sort_keys=False)


def _to_json(document: Mapping[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


Parser = Callable[[str], Any]
Dumper = Callable[[Mapping[str, Any]], str]
FORMATS: Mapping[str, tuple[Parser, Dumper]] = {
    ".json": (json.loads, _to_json),
    ".yaml": (_from_yaml, _to_yaml),
}


def manifest_schemas() -> tuple[SchemaDocument, ...]:
    documents = []
    for manifest, model in MODELS.items():
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema(),
        }
        text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        documents.append(SchemaDocument(SCHEMA_NAMES[manifest], text.encode("utf-8")))
    return tuple(documents)


@dataclass(frozen=True)
class FileManifests:
    """`store` is the resolved path that the guard returned."""

    store: str

    def root(self) -> "ManifestFolder":
        return ManifestFolder(Path(self.store))

    def project(self, project_id: str) -> "ManifestFolder":
        if project_id in ("", ".", "..") or PurePosixPath(project_id).name != project_id:
            raise _outside(project_id)
        return ManifestFolder(Path(self.store) / PROJECTS / project_id)

    def project_ids(self) -> list[str]:
        folder = Path(self.store) / PROJECTS
        try:
            # `lexists`: a linked manifest is listed, so that reading it reports it.
            return sorted(
                entry.name for entry in folder.iterdir() if os.path.lexists(entry / PROJECT_FILE)
            )
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as error:
            raise _unreadable(folder) from error


class ManifestFolder:
    """The manifests of one folder, which nothing here can leave (INV-13.1)."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def path(self, name: str) -> str:
        return str(self._folder / name)

    def read(self, name: str) -> dict[str, Any] | None:
        target = self._inside(name)
        try:
            content = target.read_bytes()
        except FileNotFoundError:
            return None
        except NotADirectoryError:
            # A file where a folder should be: nothing to read, and the write reports it.
            return None
        except OSError as error:
            raise _unreadable(target) from error
        return _checked(target, name, content)

    def write(self, name: str, document: Mapping[str, Any]) -> None:
        target = self._inside(name)
        _, dump = FORMATS[target.suffix]
        try:
            content = dump(document).encode("utf-8")
        except (TypeError, ValueError, yaml.YAMLError) as error:
            raise _invalid(target, None, "no se puede escribir como texto") from error
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _replace(target, name, content)
        except OSError as error:
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                f"No se puede escribir «{target}».",
                "Revisa los permisos y las carpetas del almacén.",
                details={"path": str(target)},
            ) from error

    def _inside(self, name: str) -> Path:
        """The file that `name` means, if it is in this folder once links are resolved."""
        relative = PurePosixPath(name)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise _outside(name)
        target = self._folder / relative
        try:
            # The folder itself may not be a link either: it would be another project.
            inside = self._folder.resolve() == self._folder and target.resolve().is_relative_to(
                self._folder
            )
        except (OSError, RuntimeError, ValueError):
            inside = False
        if not inside:
            raise _outside(str(target))
        return target


def _replace(target: Path, name: str, content: bytes) -> None:
    """Write aside, check what was written and swap it in (E02-REQ-07).

    A process that dies on the way leaves the previous file whole and, at most, a temporary
    one that nothing reads.
    """
    try:
        mode = stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        mode = NEW_FILE_MODE
    handle, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        Path(temporary).chmod(mode)
        _checked(target, name, Path(temporary).read_bytes())
        Path(temporary).replace(target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _checked(target: Path, name: str, content: bytes) -> dict[str, Any]:
    """The document in `content`, or which file and field are wrong (E02-REQ-09).

    Values are never repeated in the message: a field may hold a secret by mistake.
    """
    parse, _ = FORMATS[target.suffix]
    try:
        document = parse(content.decode("utf-8"))
        # What JSON cannot hold could not be answered to anyone.
        json.dumps(document, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError, yaml.YAMLError) as error:
        raise _invalid(target, None, "no se puede leer como un manifiesto") from error
    if not isinstance(document, dict):
        raise _invalid(target, None, "no contiene campos")
    version = document.get("schema_version")
    if type(version) is int and version > SCHEMA_VERSION:
        raise CommandError(
            SCHEMA_TOO_NEW,
            f"«{target}» tiene el esquema {version} y esta versión llega al {SCHEMA_VERSION}.",
            "Actualiza mcc en esta máquina.",
            details={"path": str(target), "field": "schema_version"},
        )
    if type(version) is not int:
        raise _invalid(target, "schema_version", "falta o no es un número entero")
    try:
        MODELS[PurePosixPath(name).name].model_validate(document)
    except ValidationError as error:
        first = error.errors(include_url=False, include_input=False)[0]
        field = ".".join(str(part) for part in first["loc"])
        raise _invalid(target, field, first["msg"]) from error
    return document


def _invalid(path: Path, field: str | None, reason: str) -> CommandError:
    details = {"path": str(path)} | ({} if field is None else {"field": field})
    where = "" if field is None else f", campo `{field}`"
    return CommandError(
        MANIFEST_INVALID,
        f"Manifiesto no válido «{path}»{where}: {reason}.",
        "Corrige el archivo a mano; mcc no lo ha cambiado.",
        details=details,
    )


def _unreadable(path: Path) -> CommandError:
    return _invalid(path, None, "no se puede leer")


def _outside(path: str) -> CommandError:
    return CommandError(
        PATH_OUTSIDE_PROJECT,
        f"La ruta «{path}» sale de la carpeta que le corresponde.",
        "Quita los enlaces o las rutas que salgan del proyecto.",
        details={"path": path},
    )
