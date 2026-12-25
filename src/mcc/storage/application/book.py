"""What `push` and `pull` share: the base they write and the order in which files travel."""

from collections.abc import Collection, Mapping
from typing import Protocol

from mcc.shared.api import (
    CONTENT_ROOT_NOT_WRITABLE,
    REVISION_CONFLICT,
    SYNC_CONFLICT,
    CommandError,
    ErrorInfo,
    WarningInfo,
)
from mcc.storage.application.status import Looked, Part
from mcc.storage.domain.compare import Base
from mcc.storage.domain.exclusions import Reason, path_key

# The same code of a warning as for the manifests.
WRITE_NOT_SYNCED = "WRITE_NOT_SYNCED"
MANIFEST = "project.yaml"
_LOGS = ("events/", "spend/")
SECRETS = (Reason.SECRET_CONTENT, Reason.SECRET_NAME)
# The `video.json` of a video with a file left out: it does not hold the rest of the project.
WITHHELD = "withheld_reference"


LINE_UNFINISHED = ErrorInfo(
    REVISION_CONFLICT,
    "Hay registros que no acaban en fin de línea: la copia no está completa.",
    "Espera a que termine lo que los está escribiendo y repite la orden. Si sigue igual, una "
    "línea se quedó cortada: revisa ese archivo.",
    retryable=True,
)


# A project manifest that waits because of a video, told with its own warning.
MANIFEST_WAITS = WarningInfo(
    "SYNC_MANIFEST_HELD",
    "El manifiesto del proyecto (`project.yaml`) espera porque hay un vídeo en conflicto: "
    "lo que cambie en él, como una pausa levantada, no viaja hasta que se resuelva.",
)


_RESOLVE_HINT = "Míralos en `data.conflicts` y resuélvelos con `mcc sync resolve`."
ALL_IN_CONFLICT = ErrorInfo(
    SYNC_CONFLICT,
    "Hay un conflicto en el proyecto, su historial o su gasto, o un nombre repetido en la nube: "
    "no se ha copiado nada.",
    _RESOLVE_HINT,
)
PARTLY_IN_CONFLICT = ErrorInfo(
    SYNC_CONFLICT,
    "Hay conflictos entre el proyecto y la nube: no se tocan, ni el resto de sus vídeos. "
    "Lo demás sí se copia con `--execute`.",
    _RESOLVE_HINT,
)


class BaseFiles(Protocol):
    def base(self, unit: str) -> tuple[Base | None, bool]: ...

    def write_base(self, unit: str, base: Base) -> bool:
        """Replaces it whole; False if it could not be secured on disk."""
        ...


class Book:
    """The base of a unit while an order runs: only what was verified goes into it."""

    def __init__(self, store: BaseFiles, unit: str, remote: str) -> None:
        self._store, self._unit, self._remote = store, unit, remote
        old, _ = store.base(unit)
        # A base of another remote does not count.
        self.seen = old if old is not None and old.remote == remote else None
        self.files = dict(self.seen.files) if self.seen else {}
        self._stored = dict(self.files)
        self._revision = old.revision if old else 0
        self.synced = True

    def record_equal(self, looked: Looked) -> None:
        """What both sides have with one hash is verified, also after a run that was cut."""
        differing = {d.path for d in looked.comparison.differences}
        for path, state in looked.local.items():
            if path not in differing and looked.remote.get(path) == state:
                self.files[path] = state
        self.save()

    def save(self) -> None:
        if self.files == self._stored:
            return
        self._revision += 1
        try:
            synced = self._store.write_base(
                self._unit, Base(self._remote, self._revision, self.files)
            )
        except OSError as error:
            raise not_writable() from error
        self.synced = self.synced and synced
        self._stored = dict(self.files)

    def gone(self, parts: tuple[Part, ...], looked: Looked) -> bool:
        """Whether a folder that the cloud lacks had already been synchronized."""
        if not looked.absent:
            return False
        if looked.base_ignored:
            return True
        if self.seen is None:
            return False
        # A project is one folder; of what is common, each folder is asked about on its own.
        return len(parts) == 1 or any(
            path.startswith(part.prefix)
            for part in parts
            if part.folder in looked.absent
            for path in self.seen.files
        )


def not_writable() -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        "No se puede escribir en el almacén: la base, una copia o un archivo.",
        "Revisa el disco, su espacio libre y los permisos, y repite la orden.",
    )


def rank(path: str) -> int:
    """History and spend first, then the files, then each `video.json`, then the project."""
    if path == MANIFEST:
        return 3
    if path.startswith(_LOGS):
        return 0
    return 2 if path == f"{video_of(path)}/video.json" else 1


def video_of(path: str) -> str | None:
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 and parts[0] == "videos" else None


def is_manifest(path: str) -> bool:
    """A project, account, video or publication document."""
    parts = path.split("/")
    if path == MANIFEST:
        return True
    if len(parts) == 3:
        return (parts[0], parts[2]) in (("videos", "video.json"), ("accounts", "account.yaml"))
    return len(parts) == 4 and (parts[0], parts[2]) == ("videos", "publications")


def freezes(paths: Collection[str]) -> bool:
    """Whether a conflict in one of them stops the whole copy: without the history, the spend
    or the permissions of the project, nothing else can be trusted to travel."""
    keys = {path_key(path) for path in paths}
    return any(key == MANIFEST or f"{key}/".startswith(_LOGS) for key in keys)


def video_key(path: str) -> str | None:
    """The folder of the video that the path is in, as a Mac tells folders apart."""
    return video_of(path_key(path))


def held(path: str, pending: Mapping[str, str], withheld: Collection[str] = ()) -> bool:
    """A manifest does not travel without what it speaks of (E06-REQ-03.4, 03.5), nor while
    any log of history or spend is missing: a withdrawal arrives before (INV-6.5)."""
    if is_manifest(path) and any(
        path_key(other).startswith(_LOGS) for other in (*pending, *withheld)
    ):
        return True
    if path == MANIFEST:
        return any(reason != WITHHELD for reason in pending.values())
    video = video_of(path)
    return (
        video is not None
        and path == f"{video}/video.json"
        and any(video_of(other) == video for other in pending)
    )


def waiting_manifests(plan: Collection[str], conflicting: Collection[str]) -> dict[str, str]:
    """`project.yaml` does not travel while a video is in conflict: what withdraws the permission
    to send it may be on the side that stays where it is (INV-6)."""
    if MANIFEST in plan and any(video_key(path) is not None for path in conflicting):
        return {MANIFEST: "held"}
    return {}


def withheld_manifests(plan: Collection[str], withheld: Collection[str]) -> dict[str, str]:
    """The `video.json` of the plan whose video has a file left out for a key."""
    videos = {video_of(path) for path in withheld} - {None}
    return {
        path: WITHHELD
        for path in plan
        if video_of(path) in videos and path == f"{video_of(path)}/video.json"
    }
