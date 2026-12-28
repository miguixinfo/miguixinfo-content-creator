"""`mcc sync status` (E06-REQ-02): look at both sides and say what differs.

Nothing here copies, deletes or writes, on either side (E06-REQ-02.4). A failure to look at
any part of a side is a failure of the order, never a side with less in it.
"""

import hashlib
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from mcc.shared.api import (
    PROVIDER_UNAVAILABLE,
    REVISION_CONFLICT,
    SYNC_FILE_UNREADABLE,
    CommandError,
)
from mcc.storage.domain.compare import (
    Base,
    Change,
    Comparison,
    FileState,
    Side,
    compare,
    starts_with,
)
from mcc.storage.domain.exclusions import (
    VOICE_CACHE,
    Reason,
    SecretScan,
    path_exclusion,
    path_key,
    scans_content,
    shown_path,
)
from mcc.storage.domain.marks import Mark, apply_marks, history_of, standing

# Far more than what one machine writes in a day. A larger log is a failure, never cut.
_LOG_BYTES = 64 * 1024 * 1024
# The unit of `accounts/` and `shared/`, which no project can be called.
COMMON = "_common"
_SHOWN_FAILURES = 20


@dataclass(frozen=True)
class RemoteFile:
    path: str
    size_bytes: int
    # None if the cloud gives no SHA-256 for it.
    sha256: str | None


class CloudBackend(Protocol):
    """The cloud copy behind one remote. Folders are relative to that of the remote."""

    def check_type(self) -> None:
        """Raise `SYNC_REMOTE_INVALID` unless the remote is one that is accepted."""
        ...

    def list_files(self, folder: str) -> tuple[RemoteFile, ...] | None:
        """Every file under the folder, or a failure; None only if it surely is not there."""
        ...

    def read(self, folder: str, path: str, count: int | None = None) -> Iterator[bytes]:
        """The content of a file, or its first `count` bytes."""
        ...

    def download(self, folder: str, path: str) -> Iterator[bytes]:
        """The whole content of a file that is going to be kept: it may take as long as an
        upload."""
        ...

    def list_folder(self, folder: str) -> tuple[RemoteFile, ...] | None:
        """The files of that folder, none below it; None only if it surely is not there."""
        ...

    def upload(self, source: str, folder: str, path: str, versions: str, *, replace: bool) -> None:
        """Copy the local file `source` to `path`. What is there is kept in `versions` before
        it is replaced; without `replace`, it is also asked not to replace anything."""
        ...


@dataclass
class LocalScan:
    files: dict[str, FileState] = field(default_factory=dict)
    excluded: dict[str, Reason] = field(default_factory=dict)
    unreadable: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)


class LocalFiles(Protocol):
    def scan(self, folder: tuple[str, ...], prefix: str, *, include_raw: bool) -> LocalScan:
        """The files under a folder of the store, following no link; paths begin `prefix`."""
        ...

    def read(self, parts: tuple[str, ...]) -> Iterator[bytes]: ...

    def base(self, unit: str) -> tuple[Base | None, bool]:
        """The base of that unit, and whether there is one that cannot be read."""
        ...

    def replacing(self, unit: str) -> Mapping[str, str]:
        """The files that an upload was replacing, with the hash of what they had."""
        ...


@dataclass(frozen=True)
class Part:
    """A folder that is synchronized: where it is here and there, and how its paths begin."""

    local: tuple[str, ...]
    prefix: str

    @property
    def folder(self) -> str:
        return "/".join(self.local)


def locate(parts: tuple[Part, ...], path: str) -> tuple[Part, str]:
    """The part that a path belongs to, and its name inside its folder."""
    part = next(part for part in parts if path.startswith(part.prefix))
    return part, path.removeprefix(part.prefix)


def project_parts(project_id: str) -> tuple[Part, ...]:
    return (Part(("projects", project_id), ""),)


COMMON_PARTS = (Part(("accounts",), "accounts/"), Part(("shared",), "shared/"))
VOICE_PARTS = (Part(("shared", "voice-cache"), VOICE_CACHE),)


@dataclass(frozen=True)
class Looked:
    comparison: Comparison
    # The folders that the cloud does not have yet.
    absent: tuple[str, ...]
    base_ignored: bool
    # Both sides as compared, by path.
    local: Mapping[str, FileState]
    remote: Mapping[str, FileState]
    # Files of the cloud left out because reading them found a key.
    remote_secrets: tuple[str, ...] = ()
    # What a cleanup took out of the cloud, by path, with the hash that its mark says.
    cleaned: Mapping[str, str] = field(default_factory=dict)
    # Every mark that stands, by the key of its path, also of a file that the cloud has.
    marks: Mapping[str, Mark] = field(default_factory=dict)
    # The moment of the last event of a mark of each path, by its key, standing or not.
    moments: Mapping[str, datetime] = field(default_factory=dict)


def look(
    parts: tuple[Part, ...],
    unit: str,
    *,
    cloud: CloudBackend,
    local: LocalFiles,
    remote: str,
    include_raw: bool,
) -> Looked:
    here = LocalScan()
    for part in parts:
        found = local.scan(part.local, part.prefix, include_raw=include_raw)
        here.files |= found.files
        here.excluded |= found.excluded
        here.unreadable += found.unreadable
        here.changed += found.changed
    _require_read(here)
    excluded = dict(here.excluded)
    marked = {path_key(path) for path in excluded}
    listed: list[tuple[str, FileState]] = []
    absent: list[str] = []
    secrets: list[str] = []
    for part in parts:
        files = cloud.list_files(part.folder)
        if files is None:
            absent.append(part.folder)
            continue
        _add_remote(cloud, part, files, include_raw, marked, listed, excluded, secrets)
    base, ignored = local.base(unit)
    if base is not None:
        # The base of what is common may know more than what is being looked at.
        prefixes = tuple(part.prefix for part in parts)
        seen = {p: s for p, s in base.files.items() if p.startswith(prefixes)}
        # An upload that was cut may have moved the old one away: that is not a deletion.
        there = {path for path, _ in listed}
        for path, sha256 in local.replacing(unit).items():
            if path not in there and path in seen and seen[path].sha256 == sha256:
                del seen[path]
        base = Base(base.remote, base.revision, seen)

    def extends(path: str, side: Side, shorter: FileState) -> bool:
        part, name = locate(parts, path)
        if side is Side.LOCAL:
            try:
                return starts_with(local.read((*part.local, *name.split("/"))), shorter)
            except OSError as error:
                raise _changed([path]) from error
        return starts_with(cloud.read(part.folder, name, shorter.size_bytes), shorter)

    compared = compare(
        here.files,
        listed,
        base=base,
        remote_name=remote,
        include_raw=include_raw,
        excluded=excluded,
        extends=extends,
    )
    # A log that only grew here holds all that the cloud has: that one is not read.
    ahead = {d.path for d in compared.differences if d.change is Change.PUSH}
    history = history_of(_history(parts, here.files, dict(listed), ahead, cloud, local), remote)
    marks = standing(history)
    differences = apply_marks(compared.differences, marks, here.files, dict(listed), excluded)
    comparison = Comparison(differences, compared.excluded)
    cleaned = {
        d.path: marks[path_key(d.path)].sha256
        for d in differences
        if d.change is Change.CLOUD_CLEANED
    }
    return Looked(
        comparison,
        tuple(absent),
        ignored,
        here.files,
        dict(listed),
        tuple(secrets),
        cleaned,
        marks,
        {key: at for key, (at, _) in history.items()},
    )


def _history(
    parts: tuple[Part, ...],
    here: Mapping[str, FileState],
    there: Mapping[str, FileState],
    ahead: set[str],
    cloud: CloudBackend,
    local: LocalFiles,
) -> Iterator[bytes]:
    """The logs of `events/` of both sides of a project, for its marks. A machine whose history
    is not up to date learns them from the cloud; what is already here is not read again."""
    project = next((part for part in parts if not part.prefix), None)
    if project is None:
        return
    for path in here:
        if _is_log(path):
            try:
                yield _whole(path, local.read((*project.local, *path.split("/"))))
            except OSError as error:
                raise _changed([path]) from error
    for path, state in there.items():
        if _is_log(path) and here.get(path) != state and path not in ahead:
            yield _whole(path, cloud.read(project.folder, path))


def _is_log(path: str) -> bool:
    return path.startswith("events/") and path.endswith(".jsonl")


def _whole(path: str, chunks: Iterable[bytes]) -> bytes:
    content = bytearray()
    for chunk in chunks:
        content += chunk
        if len(content) > _LOG_BYTES:
            raise CommandError(
                SYNC_FILE_UNREADABLE,
                f"Un registro de `events/` pasa de {_LOG_BYTES} bytes y no se puede leer entero; "
                "no se compara nada.",
                "Míralo a mano: es mucho más de lo que `mcc` escribe.",
                details=_paths([path]),
            )
    return bytes(content)


def missing_voices(looked: Looked) -> bool:
    """Whether a paid voice is on one side only (E06-REQ-02.12)."""
    one_side = (Change.PUSH, Change.PULL, Change.DELETED_LOCAL, Change.DELETED_REMOTE)
    return any(d.change in one_side for d in looked.comparison.differences)


def _add_remote(
    cloud: CloudBackend,
    part: Part,
    files: tuple[RemoteFile, ...],
    include_raw: bool,
    marked: set[str],
    listed: list[tuple[str, FileState]],
    excluded: dict[str, Reason],
    secrets: list[str],
) -> None:
    """The listing of one folder, with what is left out apart and never read."""
    repeated = {name for name, count in Counter(f.path for f in files).items() if count > 1}
    for file in files:
        path = part.prefix + file.path
        if reason := path_exclusion(path, include_raw=include_raw):
            excluded[path] = reason
            continue
        key = path_key(path).split("/")
        if any("/".join(key[:end]) in marked for end in range(1, len(key) + 1)):
            continue
        digest = file.sha256
        if digest is None and file.path in repeated:
            # A repeated path is a conflict whatever it holds.
            digest = "0" * 64
        if digest is None:
            digest, secret = _hash_remote(cloud, part, file, path)
            if secret:
                excluded[path] = Reason.SECRET_CONTENT
                secrets.append(path)
                continue
        listed.append((path, FileState(digest, file.size_bytes)))


def _hash_remote(cloud: CloudBackend, part: Part, file: RemoteFile, path: str) -> tuple[str, bool]:
    """E06-REQ-02.10: read it, without keeping a copy. Also whether it holds a key."""
    digest, size = hashlib.sha256(), 0
    scan = SecretScan(path) if scans_content(path) else None
    for chunk in cloud.read(part.folder, file.path):
        digest.update(chunk)
        size += len(chunk)
        if size > file.size_bytes:
            break
        if scan is not None:
            scan.feed(chunk)
    if size != file.size_bytes:
        raise CommandError(
            PROVIDER_UNAVAILABLE,
            "La nube no ha entregado entero un archivo, o ha cambiado mientras se leía.",
            "Repite la orden.",
            retryable=True,
        )
    return digest.hexdigest(), scan is not None and scan.found()


def remote_state(cloud: CloudBackend, folder: str, path: str) -> FileState | None:
    """What the cloud has at that path right now; None if nothing.

    More than one file that a Mac would take for it is told as a state that equals none.
    """
    above, _, name = path.rpartition("/")
    listed = cloud.list_folder(f"{folder}/{above}" if above else folder) or ()
    found = [file for file in listed if path_key(file.path) == path_key(name)]
    if not found:
        return None
    file = found[0]
    if len(found) > 1 or file.path != name:
        return FileState("0" * 64, 0)
    part = Part(tuple(folder.split("/")), "")
    digest = (
        file.sha256 or _hash_remote(cloud, part, RemoteFile(path, file.size_bytes, None), "")[0]
    )
    return FileState(digest, file.size_bytes)


def _require_read(scan: LocalScan) -> None:
    """What could not be read is never taken for equal, nor for absent."""
    if scan.unreadable:
        raise CommandError(
            SYNC_FILE_UNREADABLE,
            f"No se pueden leer {len(scan.unreadable)} rutas del almacén; no se compara nada.",
            "Revisa sus permisos, el disco y que no haya más de 100 carpetas anidadas, y repite.",
            details=_paths(scan.unreadable),
        )
    if scan.changed:
        raise _changed(scan.changed)


def _changed(paths: list[str]) -> CommandError:
    return CommandError(
        REVISION_CONFLICT,
        f"{len(paths)} archivos han cambiado mientras se leían; no se compara nada.",
        "Espera a que termine lo que los está escribiendo y repite la orden.",
        retryable=True,
        details=_paths(paths),
    )


def _paths(paths: list[str]) -> Mapping[str, object]:
    return {"paths": [shown_path(path) for path in sorted(paths)[:_SHOWN_FAILURES]]}
