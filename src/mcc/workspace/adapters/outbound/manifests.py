"""`ManifestStore` on files: whole documents, written aside and then swapped in (AD-7).

A manifest is handled as the dictionary that was read, so a rewrite keeps the fields this
version does not know.
"""

import errno
import hashlib
import json
import os
import stat
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Final

import yaml
from pydantic import BaseModel, ValidationError

from mcc.shared.api import (
    BRAIN_NOT_FOUND,
    CARD_INVALID,
    CONTENT_ROOT_NOT_WRITABLE,
    MANIFEST_INVALID,
    PATH_OUTSIDE_PROJECT,
    REVISION_CONFLICT,
    SCHEMA_TOO_NEW,
    CommandError,
    SchemaDocument,
)
from mcc.workspace.adapters.outbound.manifest_models import (
    AccountModel,
    EventModel,
    ProjectModel,
    StoreModel,
    VideoModel,
)
from mcc.workspace.application.projects import Locks, Snapshot, Written
from mcc.workspace.domain.permissions import ACCOUNT_FILE, ACCOUNTS
from mcc.workspace.domain.project import (
    PAUSE_FILE,
    PROJECT_FILE,
    PROJECTS,
    SCHEMA_VERSION,
    STORE_FILE,
    is_project_id,
)
from mcc.workspace.domain.video import METRICS, PUBLICATIONS, VIDEO_FILE, VIDEOS

MODELS: Mapping[str, type[BaseModel]] = {
    STORE_FILE: StoreModel,
    PROJECT_FILE: ProjectModel,
    ACCOUNT_FILE: AccountModel,
    VIDEO_FILE: VideoModel,
}
SCHEMA_NAMES: Mapping[str, str] = {
    STORE_FILE: "store.schema.json",
    PROJECT_FILE: "project.schema.json",
    ACCOUNT_FILE: "account.schema.json",
    VIDEO_FILE: "video.schema.json",
}
# What a new manifest gets; `mkstemp` alone would hide it from other users.
NEW_FILE_MODE = 0o644
# A manifest is a page or two. These bound what a hostile one can cost.
MAX_BYTES = 1024 * 1024
MAX_ALIASES = 10
# A file written less than this ago may change again without its date showing it.
SETTLE_NS = 2_000_000_000


class DuplicateKey(ValueError):
    """A mapping that says a field twice."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        # It goes into an answer in UTF-8, whatever the file holds.
        self.key = key.encode("utf-8", "backslashreplace").decode("utf-8")


def _unique(keys: list[tuple[str, str]]) -> None:
    seen: set[tuple[str, str]] = set()
    for key in keys:
        if key in seen:
            raise DuplicateKey(key[1])
        seen.add(key)


class _Loader(yaml.SafeLoader):
    """`safe_load` with few aliases, where a date stays the text that was written."""

    aliases = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            self.aliases += 1
            if self.aliases > MAX_ALIASES:
                raise yaml.YAMLError("too many aliases")
        return super().compose_node(parent, index)

    def compose_mapping_node(self, anchor: Any) -> yaml.MappingNode:
        # Checked as written, before merge keys bring in others: the last one would win.
        node = super().compose_mapping_node(anchor)
        _unique([(k.tag, k.value) for k, _ in node.value if isinstance(k, yaml.ScalarNode)])
        return node


_Loader.yaml_implicit_resolvers = {
    first: [(tag, regex) for tag, regex in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def from_yaml(text: str) -> Any:
    return yaml.load(text, Loader=_Loader)


class _Dumper(yaml.SafeDumper):
    """`safe_dump` that reads back exactly: no aliases, and awkward text is escaped."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    # Other styles write U+0085, U+2028 or U+2029 as line breaks, which are read back as
    # spaces or newlines. Double quotes escape every one of them.
    style = None if value.isprintable() else '"'
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _text)


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    _unique([("str", key) for key, _ in pairs])
    return dict(pairs)


def from_json(text: str) -> Any:
    return json.loads(text, object_pairs_hook=_object)


def to_yaml(document: Mapping[str, Any]) -> str:
    return yaml.dump(dict(document), Dumper=_Dumper, allow_unicode=True, sort_keys=False)


def _to_json(document: Mapping[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


Parser = Callable[[str], Any]
Dumper = Callable[[Mapping[str, Any]], str]
FORMATS: Mapping[str, tuple[Parser, Dumper]] = {
    ".json": (from_json, _to_json),
    ".yaml": (from_yaml, to_yaml),
}


def manifest_schemas() -> tuple[SchemaDocument, ...]:
    documents = []
    contracts: list[tuple[str, type[BaseModel]]] = [
        (SCHEMA_NAMES[manifest], model) for manifest, model in MODELS.items()
    ]
    contracts.append(("event.schema.json", EventModel))
    for name, model in contracts:
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema(),
        }
        text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        documents.append(SchemaDocument(name, text.encode("utf-8")))
    return tuple(documents)


class Disk:
    """The two calls that make a write survive a cut."""

    def sync(self, handle: int) -> None:
        os.fsync(handle)

    def replace(self, source: Path, target: Path) -> None:
        source.replace(target)


@dataclass(frozen=True)
class FileManifests:
    """`store` is the resolved path that the guard returned."""

    store: str
    disk: Disk = field(default_factory=Disk)

    def root(self) -> "ManifestFolder":
        return ManifestFolder(Path(self.store), self.disk)

    def project(self, project_id: str) -> "ManifestFolder":
        return self._named(PROJECTS, project_id)

    def account(self, account_id: str) -> "ManifestFolder":
        return self._named(ACCOUNTS, account_id)

    def video(self, project_id: str, folder: str) -> "ManifestFolder":
        parent = self._named(PROJECTS, project_id).path(VIDEOS)
        return self._named(parent, folder)

    def _named(self, group: str, name: str) -> "ManifestFolder":
        if name in ("", ".", "..") or PurePosixPath(name).name != name:
            raise outside(name)
        return ManifestFolder(Path(self.store) / group / name, self.disk)

    def publication_folders(self) -> list[tuple[str, str]]:
        """(project, video folder) of everything that holds a `publications/`, whether or not
        the manifests of the project or the video are there: a sync may leave them behind."""
        projects = Path(self.store) / PROJECTS
        if projects.resolve() != projects:
            raise outside(str(projects))
        return [
            (project.name, video.name)
            for project in _entries(projects)
            for video in _entries(project / VIDEOS)
            if _is_there(video / PUBLICATIONS)
        ]

    def publication_files(self, project_id: str, folder: str) -> list[str]:
        """The name, without `.json`, of everything in `publications/`: also the copies that
        a sync left, which `publication_accounts` does not see."""
        publications = Path(self.video(project_id, folder).path("")) / PUBLICATIONS
        if publications.resolve() != publications:
            raise outside(str(publications))
        try:
            return sorted(e.stem for e in publications.iterdir() if e.suffix == ".json")
        except FileNotFoundError:
            return []
        except OSError as error:
            raise unreadable_file(publications) from error

    def video_folders(
        self, project_id: str, unreadable: list[CommandError] | None = None
    ) -> list[str]:
        """The folders of a project that hold a video manifest, in order.

        Unlike `lexists`, it raises when it cannot tell: a video must not look missing. With
        `unreadable`, the failure of one folder goes there and the others are still found.
        """
        folder = Path(self._named(PROJECTS, project_id).path(VIDEOS))
        if folder.resolve() != folder:
            raise outside(str(folder))
        found = []
        try:
            entries = sorted(folder.iterdir())
        except FileNotFoundError:
            return []
        except OSError as error:
            raise unreadable_file(folder) from error
        for entry in entries:
            try:
                (entry / VIDEO_FILE).lstat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as error:
                if unreadable is None:
                    raise unreadable_file(entry) from error
                unreadable.append(unreadable_file(entry))
                continue
            found.append(entry.name)
        return found

    def publication_accounts(self, project_id: str, folder: str) -> list[str]:
        video = Path(self.video(project_id, folder).path(""))
        publications = video / PUBLICATIONS
        # A linked folder would answer with the publications of another video.
        if publications.resolve() != publications:
            raise outside(str(publications))
        try:
            return sorted(
                entry.stem
                for entry in publications.iterdir()
                if entry.suffix == ".json" and is_project_id(entry.stem) and entry.is_file()
            )
        except FileNotFoundError:
            return []
        except OSError as error:
            # A file where the folder goes too: its publications must not look like none.
            raise unreadable_file(publications) from error

    def publication(self, project_id: str, folder: str, account_id: str) -> bytes | None:
        """`publications/<account_id>.json` of a video, or None if there is none."""
        video = Path(self.video(project_id, folder).path(""))
        target = video / PUBLICATIONS / f"{account_id}.json"
        if PurePosixPath(account_id).name != account_id or target.resolve() != target:
            raise outside(str(target))
        content = _current(target)
        if content is not None and len(content) > MAX_BYTES:
            raise unreadable_file(target)
        return content

    def metric_accounts(self, project_id: str, folder: str) -> list[str]:
        metrics = self._metrics_folder(project_id, folder)
        try:
            return sorted(e.stem for e in metrics.iterdir() if e.suffix == ".jsonl")
        except FileNotFoundError:
            return []
        except OSError as error:
            raise unreadable_file(metrics) from error

    def metrics(self, project_id: str, folder: str, account_id: str) -> bytes | None:
        target = self._metrics_file(project_id, folder, account_id)
        content = _current(target)
        if content is not None and len(content) > MAX_BYTES:
            raise unreadable_file(target)
        return content

    def write_metrics(
        self,
        project_id: str,
        folder: str,
        account_id: str,
        content: bytes,
        previous: bytes | None,
    ) -> Written:
        target = self._metrics_file(project_id, folder, account_id)
        if len(content) > MAX_BYTES or not _is_writable(target):
            raise _not_writable(target)

        def expected() -> bool:
            current = _current(target)
            if current == content:
                return False
            if current != previous:
                raise _conflict(target)
            return True

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            return _replace(self.disk, target, content, expected)
        except OSError as error:
            raise _not_writable(target) from error

    def _metrics_folder(self, project_id: str, folder: str) -> Path:
        metrics = Path(self.video(project_id, folder).path(METRICS))
        # A linked folder would answer with the measurements of another video.
        if metrics.resolve() != metrics:
            raise outside(str(metrics))
        return metrics

    def _metrics_file(self, project_id: str, folder: str, account_id: str) -> Path:
        target = self._metrics_folder(project_id, folder) / f"{account_id}.jsonl"
        if PurePosixPath(account_id).name != account_id or target.resolve() != target:
            raise outside(str(target))
        return target

    def paused(self) -> bool:
        try:
            # `lstat`: a broken link called PAUSE pauses too.
            (Path(self.store) / PAUSE_FILE).lstat()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True

    def project_ids(self) -> list[str]:
        folder = Path(self.store) / PROJECTS
        # A linked folder would list the projects of somewhere else.
        if folder.resolve() != folder:
            raise outside(str(folder))
        try:
            # `lexists`: a linked manifest is listed, so that reading it reports it.
            return sorted(
                entry.name for entry in folder.iterdir() if os.path.lexists(entry / PROJECT_FILE)
            )
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as error:
            raise unreadable_file(folder) from error


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as error:
        raise unreadable_file(folder) from error


def _is_there(path: Path) -> bool:
    """Like `lexists`, but it raises when it cannot tell."""
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        raise unreadable_file(path) from error
    return True


class ManifestFolder:
    """The manifests of one folder, which nothing here can leave (INV-13.1)."""

    def __init__(self, folder: Path, disk: Disk) -> None:
        self._folder = folder
        self._disk = disk

    def path(self, name: str) -> str:
        return str(self._folder / name)

    def parse(self, name: str, content: bytes) -> dict[str, Any]:
        """The manifest that `content` would be at `name`; raises if it is not a valid one."""
        return _checked(self._inside(name), name, content)

    def read(self, name: str) -> dict[str, Any] | None:
        snapshot = self.load(name)
        return None if snapshot is None else snapshot.document

    def stamp(self, name: str) -> str | None:
        target = self._inside(name)
        try:
            status = target.stat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as error:
            raise unreadable_file(target) from error
        if time.time_ns() - status.st_mtime_ns < SETTLE_NS:
            return ""
        # The change time and the file number catch a rewrite that keeps date and size.
        parts = (status.st_mtime_ns, status.st_size, status.st_ctime_ns, status.st_ino)
        return ":".join(str(part) for part in parts)

    def present(self, name: str) -> bool:
        return os.path.lexists(self._inside(name))

    def load(self, name: str) -> Snapshot | None:
        target = self._inside(name)
        content = _current(target)
        if content is None:
            return None
        return Snapshot(_checked(target, name, content), _fingerprint(content))

    def replace(self, name: str, document: Mapping[str, Any], fingerprint: str) -> Written:
        target, content = self._prepare(name, document)

        def unchanged() -> bool:
            current = _current(target)
            if current is None or _fingerprint(current) != fingerprint:
                raise _conflict(target)
            return True

        try:
            return _replace(self._disk, target, content, unchanged)
        except OSError as error:
            raise _not_writable(target) from error

    def check(self, name: str, document: Mapping[str, Any]) -> None:
        self._prepare(name, document)

    def create(self, name: str, document: Mapping[str, Any]) -> Written:
        target, content = self._prepare(name, document)

        def absent() -> bool:
            # Another machine, which no lock of this one holds back, may have written it.
            current = _current(target)
            if current is not None and current != content:
                raise _conflict(target)
            return current is None

        return self._write(target, content, absent)

    def write(self, name: str, document: Mapping[str, Any]) -> Written:
        """Puts the manifest there whatever it holds; an order uses `create` or `replace`."""
        target, content = self._prepare(name, document)
        return self._write(target, content, lambda: True)

    def _write(self, target: Path, content: bytes, before: Callable[[], bool]) -> Written:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            return _replace(self._disk, target, content, before)
        except OSError as error:
            raise _not_writable(target) from error

    def _prepare(self, name: str, document: Mapping[str, Any]) -> tuple[Path, bytes]:
        """Where and what to write, once nothing is known to stand in the way."""
        target = self._inside(name)
        _, dump = FORMATS[target.suffix]
        try:
            content = dump(document).encode("utf-8")
        except (TypeError, ValueError, RecursionError, yaml.YAMLError) as error:
            raise _invalid(target, None, "no se puede escribir como texto") from error
        # `repr` tells apart what `==` would not, such as `1`, `1.0` and `True`.
        if repr(_checked(target, name, content)) != repr(dict(document)):
            raise _invalid(target, None, "no se leería igual que se escribe")
        try:
            writable = _is_writable(target)
        except OSError as error:
            raise _not_writable(target) from error
        if not writable:
            raise _not_writable(target)
        return target, content

    def _inside(self, name: str) -> Path:
        """The file that `name` means, if it is in this folder once links are resolved."""
        relative = PurePosixPath(name)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise outside(name)
        target = self._folder / relative
        try:
            # The folder itself may not be a link either: it would be another project.
            inside = self._folder.resolve() == self._folder and target.resolve().is_relative_to(
                self._folder
            )
        except (OSError, RuntimeError, ValueError):
            inside = False
        if not inside:
            raise outside(str(target))
        return target


def _current(target: Path) -> bytes | None:
    """The bytes of a manifest, or None if there is no file."""
    try:
        return _content(target)
    except FileNotFoundError:
        return None
    except NotADirectoryError:
        # A file where a folder should be: nothing to read, and the write reports it.
        return None
    except OSError as error:
        raise unreadable_file(target) from error


def _fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def is_writable_inside(folder: Path, target: Path) -> bool:
    """Whether `target` stays in `folder` once links are resolved and may be written."""
    return target.resolve() == target and target.is_relative_to(folder) and _is_writable(target)


def _is_writable(target: Path) -> bool:
    """Whether the folders of `target` are, or can be made, and admit a new file."""
    if target.exists() and not target.is_file():
        return False
    folder = target.parent
    while not os.path.lexists(folder):
        folder = folder.parent
    # The mode counts on its own because root may write anyway.
    marked = folder.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    return folder.is_dir() and bool(marked) and os.access(folder, os.W_OK | os.X_OK)


def _content(path: Path) -> bytes:
    """The bytes of a regular file of a sensible size; a pipe or a device never blocks."""
    handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise _invalid(path, None, "no es un archivo corriente")
        with os.fdopen(handle, "rb", closefd=False) as file:
            # One byte over the limit is enough for `_checked` to refuse it.
            return file.read(MAX_BYTES + 1)
    finally:
        os.close(handle)


def _replace(disk: Disk, target: Path, content: bytes, before: Callable[[], bool]) -> Written:
    """Write aside, check what was written and swap it in (E02-REQ-07).

    `before` is asked as late as possible, right before the swap: it raises if the file is
    not what the caller expects, and answers False if there is nothing left to write.

    A process that dies on the way leaves the previous file whole and, at most, a temporary
    one that nothing reads.
    """
    try:
        mode = stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        mode = NEW_FILE_MODE
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            disk.sync(file.fileno())
        temporary.chmod(mode)
        if temporary.read_bytes() != content:
            raise OSError(errno.EIO, "what was read back is not what was written")
        if not before():
            return Written(changed=False)
        disk.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    try:
        sync_folder(disk, target.parent)
    except OSError:
        # The new file is already in place: saying that it was not written would be false.
        return Written(synced=False)
    return Written()


def sync_folder(disk: Disk, folder: Path) -> None:
    """Make the new name itself survive a cut."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        disk.sync(handle)
    except OSError as error:
        # Some mounts cannot sync a folder; the file is already in place.
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(handle)


def _checked(target: Path, name: str, content: bytes) -> dict[str, Any]:
    """The document in `content`, or which file and field are wrong (E02-REQ-09).

    Values are never repeated in the message: a field may hold a secret by mistake.
    """
    parse, _ = FORMATS[target.suffix]
    if len(content) > MAX_BYTES:
        raise _invalid(target, None, f"ocupa más de {MAX_BYTES} bytes")
    try:
        document = parse(content.decode("utf-8"))
        # What JSON cannot hold could not be answered to anyone.
        json.dumps(document, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except DuplicateKey as error:
        raise _invalid(target, error.key, "la clave está repetida") from error
    # PyYAML lets `KeyError` and `AttributeError` out for a value that belies its tag.
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
        yaml.YAMLError,
    ) as error:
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


def _not_writable(path: Path) -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        f"No se puede escribir «{path}».",
        "Revisa los permisos y las carpetas del almacén.",
        details={"path": str(path)},
    )


def unreadable_file(path: Path) -> CommandError:
    return _invalid(path, None, "no se puede leer")


def _conflict(path: Path) -> CommandError:
    return CommandError(
        REVISION_CONFLICT,
        f"«{path}» ha cambiado desde que se leyó; no se ha escrito nada.",
        "Vuelve a consultar el proyecto y decide si repites la orden.",
        details={"path": str(path)},
    )


def outside(path: str) -> CommandError:
    return CommandError(
        PATH_OUTSIDE_PROJECT,
        f"La ruta «{path}» sale de la carpeta que le corresponde.",
        "Quita los enlaces o las rutas que salgan del proyecto.",
        details={"path": path},
    )


# What explains or lists a folder of knowledge is not one of its cards.
_NOTES: Final = ("AGENTS.md", "INDEX.md")


def _document(target: Path) -> bytes | None:
    """`_current` for a card: what is not a file is not a card either."""
    try:
        return _current(target)
    except CommandError as error:
        if error.code != MANIFEST_INVALID:
            raise
        if isinstance(error.__cause__, OSError):
            raise _denied(target) from error
        raise CommandError(
            CARD_INVALID,
            f"Ficha no válida «{target}»: no es un archivo que se pueda leer.",
            "Quita lo que ocupa ese nombre; mcc no lo ha cambiado.",
            details={"path": str(target)},
        ) from error


def _denied(path: Path) -> CommandError:
    """A card or a folder of cards that the system does not let read."""
    return CommandError(
        CARD_INVALID,
        f"No se puede leer «{path}».",
        "Revisa los permisos de ese archivo o carpeta; mcc no lo ha cambiado.",
        details={"path": str(path)},
    )


def _is_markdown(name: str) -> bool:
    return name.lower().endswith(".md")


@dataclass(frozen=True)
class TextFolder:
    """`TextStore` on files, written as the manifests are.

    `folder` is absolute and built on a resolved path, so that a link anywhere in it, or in a
    document, makes it resolve to something else.
    """

    folder: Path
    locks: Locks
    archived: bool = False
    disk: Disk = field(default_factory=Disk)

    def names(self, group: str) -> list[str]:
        found = [entry.name for entry in self._entries(group) if _is_markdown(entry.name)]
        if not group:
            found = [name for name in found if name not in _NOTES]
        return [f"{group}/{name}" if group else name for name in found]

    def others(self, group: str) -> list[str]:
        try:
            found = [
                entry.name
                for entry in self._entries(group)
                if not _is_markdown(entry.name) and (entry.is_symlink() or entry.is_dir())
            ]
        except OSError as error:
            raise _denied(self._inside(group)) from error
        return [f"{group}/{name}" if group else name for name in found]

    def _entries(self, group: str) -> list[Path]:
        """What a folder holds, by name; nothing if there is no such folder."""
        folder = self._inside(group)
        try:
            return sorted(folder.iterdir(), key=lambda entry: entry.name)
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as error:
            raise _denied(folder) from error

    def read(self, name: str) -> bytes | None:
        return _document(self._inside(name))

    def check(self, name: str) -> None:
        target = self._inside(name)
        try:
            writable = _is_writable(target)
        except OSError as error:
            raise _not_writable(target) from error
        if not writable:
            raise _not_writable(target)

    def write(self, name: str, content: bytes, previous: bytes | None) -> Written:
        with self.locks.hold(str(self._inside(name))):
            self.check(name)
            target = self._inside(name)

            def expected() -> bool:
                current = _document(target)
                if current == content:
                    return False
                if current != previous:
                    raise _conflict(target)
                return True

            # Also before anything is made: a refused write leaves no folder behind.
            if not expected():
                return Written(changed=False)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                return _replace(self.disk, target, content, expected)
            except OSError as error:
                raise _not_writable(target) from error

    def _inside(self, name: str) -> Path:
        relative = PurePosixPath(name)
        target = self.folder / relative
        try:
            inside = (
                not relative.is_absolute()
                and ".." not in relative.parts
                and target.resolve() == target
            )
        except (OSError, RuntimeError, ValueError):
            inside = False
        if not inside:
            raise outside(str(target))
        return target


def repository_brain_folder(repository: Path) -> Path:
    """`brain/` of a git repository: without `.git`, any folder could pass for one."""
    folder = repository.resolve() / "brain"
    if folder.resolve() != folder:
        raise outside(str(folder))
    if not (os.path.lexists(folder.parent / ".git") and folder.is_dir()):
        raise CommandError(
            BRAIN_NOT_FOUND,
            f"«{repository}» no es un repositorio git con carpeta `brain/`.",
            "Ejecuta la orden dentro del repositorio de mcc.",
            details={"path": str(folder)},
        )
    return folder


@dataclass(frozen=True)
class RehearsedManifests(FileManifests):
    """The store as it is, except that one account is on: only for a rehearsal (E05-REQ-02)."""

    rehearsed: str = ""

    def account(self, account_id: str) -> "ManifestFolder":
        if account_id != self.rehearsed:
            return super().account(account_id)
        return _AccountOn(Path(super().account(account_id).path("")), self.disk)


class _AccountOn(ManifestFolder):
    def load(self, name: str) -> Snapshot | None:
        snapshot = super().load(name)
        if snapshot is None or "publishing" not in snapshot.document:
            return snapshot
        seen = snapshot.document
        seen = seen | {"publishing": seen["publishing"] | {"enabled": True}}
        return replace(snapshot, document=seen)

    def replace(self, name: str, document: Mapping[str, Any], fingerprint: str) -> Written:
        raise RuntimeError("a rehearsal writes no account")

    def create(self, name: str, document: Mapping[str, Any]) -> Written:
        raise RuntimeError("a rehearsal writes no account")
