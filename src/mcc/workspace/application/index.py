"""List videos through the local index and rebuild it (E02-REQ-10 and 11).

Every answer starts from the files: each order looks at what is in the store, reads what
differs from what the index holds and leaves the index equal to it before asking it.
Nothing that decides whether something may be done reads the index.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Protocol

from mcc.shared.api import (
    INVALID_IDENTIFIER,
    MANIFEST_INVALID,
    WORK_DIR_NOT_USABLE,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.application.projects import Manifests, Projects
from mcc.workspace.application.videos import duplicate, load_video
from mcc.workspace.domain.config import CONTENT_ROOT, STATE_DIR, Setting
from mcc.workspace.domain.index import (
    Entry,
    Key,
    Query,
    decode_cursor,
    encode_cursor,
    is_store_id,
    video_summary,
)
from mcc.workspace.domain.project import STORE_FILE, is_project_id
from mcc.workspace.domain.video import VIDEO_FILE, VIDEOS, is_kind_of_project


class Index(Protocol):
    """The index of one store on this machine (AD-6). It can always be thrown away.

    One that is missing, damaged or of another version is made again before it is used.
    """

    @property
    def path(self) -> str: ...

    def entries(self, project_id: str | None) -> Mapping[Key, Entry]:
        """What is held about one project, or about all of them."""
        ...

    def search(self, entries: Sequence[Entry], query: Query) -> list[Entry]:
        """Makes what is held for the project of the query equal to `entries`, and asks.

        At most `query.limit` of them, in the order of their keys.
        """
        ...

    def rebuild(self, entries: Sequence[Entry]) -> None:
        """A new index with these and nothing else, swapped in whole."""
        ...


@dataclass(frozen=True)
class _Store:
    manifests: Manifests
    settings: Mapping[str, Setting]
    # None if nothing has identified the store yet, so it holds nothing to index.
    index: Index | None


@dataclass(frozen=True)
class VideoIndex:
    projects: Projects
    # Given the state folder of this machine and the identifier of the store.
    index: Callable[[str, str], Index]

    def list_videos(self, query: Query, cursor: str | None) -> CommandResult:
        for name, value in (("--project", query.project_id), ("--account", query.account_id)):
            if value is not None and not is_project_id(value):
                raise _invalid_identifier(f"El valor de `{name}` no está en kebab-case.")
        if cursor is not None:
            after = decode_cursor(cursor, query)
            if after is None:
                raise _invalid_identifier("El valor de `--cursor` no es un cursor de esta lista.")
            query = replace(query, after=after)
        store = self._open(query.project_id)
        entries: list[Entry] = []
        warnings: tuple[WarningInfo, ...] = ()
        page: list[Entry] = []
        if store.index is not None:
            held = store.index.entries(query.project_id)
            entries, warnings = _scan(self.projects, store.manifests, query.project_id, held)
            # One more than asked tells whether there is a next page.
            page = store.index.search(entries, replace(query, limit=query.limit + 1))
        next_cursor = None
        if len(page) > query.limit:
            next_cursor = encode_cursor(page[query.limit - 1].key, query)
        items = [
            {
                **entry.summary,
                "accounts": list(entry.accounts),
                "path": str(
                    PurePosixPath(store.manifests.project(entry.project_id).path(VIDEOS))
                    / entry.folder
                ),
            }
            for entry in page[: query.limit]
        ]
        lines = [f"{i['video_id']} {i['project_id']}/{i['slug']} ({i['status']})" for i in items]
        if next_cursor is not None:
            lines.append(f"Hay más: repite la orden con `--cursor {next_cursor}`.")
        return CommandResult(
            data={"items": items, "next_cursor": next_cursor},
            text="\n".join(lines) or "No hay vídeos.",
            warnings=warnings,
        )

    def rebuild(self, dry_run: bool) -> CommandResult:
        store = self._open(None)
        entries, warnings = _scan(self.projects, store.manifests, None, {})
        path = None if store.index is None else store.index.path
        changed = store.index is not None and not dry_run
        if store.index is not None and not dry_run:
            store.index.rebuild(entries)
        data: dict[str, object] = {"changed": changed, "videos": len(entries), "path": path}
        if dry_run:
            data["plan"] = {"rebuilds": path}
            text = f"Se indexarían {len(entries)} vídeos: no se ha escrito nada."
        elif changed:
            text = f"Índice rehecho con {len(entries)} vídeos: {path}."
        else:
            text = "El almacén está vacío: no hay nada que indexar."
        return CommandResult(data=data, text=text, warnings=warnings)

    def _open(self, project_id: str | None) -> _Store:
        """The checked store and its index. Everything that refuses an order is here."""
        # Reading needs no identifier for this machine.
        manifests, settings = (
            self.projects.open_store(writes=False)
            if project_id is None
            else self.projects.open_project(project_id, writes=False)
        )
        _require_state_outside_store(settings)
        root = manifests.root()
        identified = root.read(STORE_FILE)
        if project_id is not None:
            # It must exist and be readable to be asked about.
            self.projects.snapshot(manifests.project(project_id), project_id)
        if identified is None:
            if manifests.project_ids():
                raise _store_problem(root.path(STORE_FILE), "falta el manifiesto del almacén")
            return _Store(manifests, settings, None)
        store_id: str = identified["store_id"]
        if not is_store_id(store_id):
            raise _store_problem(root.path(STORE_FILE), "`store_id` no vale como identificador")
        state = settings[STATE_DIR].value
        assert state is not None  # it has a default
        return _Store(manifests, settings, self.index(state, store_id))


def _scan(
    projects: Projects, manifests: Manifests, project_id: str | None, held: Mapping[Key, Entry]
) -> tuple[list[Entry], tuple[WarningInfo, ...]]:
    """What the store holds now, and what of it could not be read.

    A manifest is read again unless it looks the same as when the index got it. What cannot
    be read is never held, so it is tried and reported on every order.
    """
    entries: list[Entry] = []
    failures: list[CommandError] = []
    for name in manifests.project_ids() if project_id is None else [project_id]:
        try:
            project = projects.snapshot(manifests.project(name), name).document
            folders = manifests.video_folders(name, failures)
        except CommandError as error:
            failures.append(error)
            continue
        seen: set[str] = set()
        for folder in folders:
            try:
                held_entry = held.get((name, folder))
                entry = _entry(manifests, name, folder, project["kind"], held_entry)
                if entry is None:
                    continue
                if entry.summary["video_id"] in seen:
                    raise duplicate(manifests.video(name, folder))
            except CommandError as error:
                failures.append(error)
                continue
            seen.add(entry.summary["video_id"])
            try:
                accounts = tuple(manifests.publication_accounts(name, folder))
            except CommandError as error:
                # The video is listed all the same, without any account.
                failures.append(error)
                accounts = ()
            entries.append(replace(entry, accounts=accounts))
    return entries, tuple(WarningInfo(error.code, error.message) for error in failures)


def _entry(
    manifests: Manifests, project_id: str, folder: str, project_kind: str, held: Entry | None
) -> Entry | None:
    store = manifests.video(project_id, folder)
    # Taken before reading: a change in between is seen next time.
    stamp = store.stamp(VIDEO_FILE)
    if stamp is None:
        if not store.present(VIDEO_FILE):
            return None
        # A link to nothing: reading it reports it, as `project validate` does.
        stamp = ""
    if (
        held is not None
        and stamp
        and held.stamp == stamp
        and is_kind_of_project(project_kind, held.summary["kind"])
    ):
        return held
    _, snapshot = load_video(manifests, project_id, folder, project_kind)
    return Entry(project_id, folder, stamp, video_summary(snapshot.document))


def _require_state_outside_store(settings: Mapping[str, Setting]) -> None:
    """E02-REQ-10.1: the index is never in the store."""
    root, state = settings[CONTENT_ROOT].value, settings[STATE_DIR].value
    assert root is not None and state is not None  # both checked, as resolved paths
    if PurePosixPath(state).is_relative_to(root):
        variable = settings[STATE_DIR].variable
        raise CommandError(
            WORK_DIR_NOT_USABLE,
            f"{variable} está dentro del almacén: «{state}».",
            f"Pon {variable} en una carpeta local fuera del almacén.",
            details={"variable": variable, "path": state},
        )


def _store_problem(path: str, reason: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"Manifiesto no válido «{path}»: {reason}.",
        "Corrige el archivo; mcc no lo ha cambiado.",
        details={"path": path},
    )


def _invalid_identifier(message: str) -> CommandError:
    return CommandError(INVALID_IDENTIFIER, message, "Consulta `mcc video list --help`.")
