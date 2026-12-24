"""`Index` on SQLite, in `MCC_STATE_DIR` (AD-6).

Every access takes the lock of the file, so no process meets another one half way and a
rebuilt file can be swapped in. No WAL: its side files would outlive the swap.
"""

import json
import os
import re
import sqlite3
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing, suppress
from pathlib import Path

from mcc.shared.api import WORK_DIR_NOT_USABLE, CommandError
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.domain.index import (
    INDEX_VERSION,
    Entry,
    Key,
    Query,
    is_summary,
)

# A temporary file this old belongs to a process that died, not to one still writing.
LEFTOVER_AGE_SECONDS = 3600

_TABLES = {
    "videos": (
        "CREATE TABLE videos (project_id TEXT NOT NULL, folder TEXT NOT NULL, "
        "stamp TEXT NOT NULL, status TEXT NOT NULL, item TEXT NOT NULL, "
        "PRIMARY KEY (project_id, folder))"
    ),
    "links": (
        "CREATE TABLE links (project_id TEXT NOT NULL, folder TEXT NOT NULL, "
        "account_id TEXT NOT NULL, PRIMARY KEY (project_id, folder, account_id))"
    ),
}
# Each filter is off when its parameter is NULL.
_SEARCH = """
SELECT project_id, folder FROM videos AS v
WHERE (:project IS NULL OR project_id = :project)
  AND (:status IS NULL OR status = :status)
  AND (:account IS NULL OR EXISTS (
        SELECT 1 FROM links AS l
        WHERE l.project_id = v.project_id AND l.folder = v.folder AND l.account_id = :account))
  AND (project_id, folder) > (:after_project, :after_folder)
ORDER BY project_id, folder
LIMIT :limit
"""


class SqliteIndex:
    def __init__(self, state_dir: str, store_id: str) -> None:
        self._file = Path(state_dir) / f"index-{store_id}.sqlite"
        self._locks = FileLocks(state_dir)

    @property
    def path(self) -> str:
        return str(self._file)

    def entries(self, project_id: str | None) -> Mapping[Key, Entry]:
        def read(db: sqlite3.Connection) -> Mapping[Key, Entry]:
            return _held(db, project_id)

        return self._use(read)

    def search(self, entries: Sequence[Entry], query: Query) -> list[Entry]:
        def run(db: sqlite3.Connection) -> list[Key]:
            with db:
                _sync(db, query.project_id, entries)
                after_project, after_folder = query.after or ("", "")
                rows = db.execute(
                    _SEARCH,
                    {
                        "project": query.project_id,
                        "status": query.status,
                        "account": query.account_id,
                        "after_project": after_project,
                        "after_folder": after_folder,
                        "limit": query.limit,
                    },
                ).fetchall()
            return [(project_id, folder) for project_id, folder in rows]

        keys = self._use(run)
        # Outside `_use`: a row that is not one of `entries` is a fault of this code.
        by_key = {entry.key: entry for entry in entries}
        return [by_key[key] for key in keys]

    def rebuild(self, entries: Sequence[Entry]) -> None:
        with self._locks.hold(self.path):
            try:
                self._create(entries)
            except (sqlite3.Error, OSError) as error:
                raise self._unusable() from error

    def _use[T](self, action: Callable[[sqlite3.Connection], T]) -> T:
        """Runs `action` on a good index, making a new one if this one is not."""
        with self._locks.hold(self.path):
            try:
                if not self._is_good():
                    self._create(())
                try:
                    return self._on_file(action)
                # A row that makes no sense, or damage that the check did not see.
                except (sqlite3.Error, ValueError, TypeError, KeyError):
                    self._create(())
                    return self._on_file(action)
            except (sqlite3.Error, OSError) as error:
                raise self._unusable() from error

    def _on_file[T](self, action: Callable[[sqlite3.Connection], T]) -> T:
        with closing(sqlite3.connect(self._file)) as db:
            return action(db)

    def _is_good(self) -> bool:
        # A link could point anywhere, the store included.
        if self._file.is_symlink() or not self._file.is_file():
            return False
        try:
            with closing(sqlite3.connect(self._file)) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                sound = db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                query = "SELECT name, sql FROM sqlite_master WHERE type = 'table'"
                tables = dict(db.execute(query).fetchall())
        except (sqlite3.Error, ValueError):
            return False
        return version == INDEX_VERSION and sound and tables == _TABLES

    def _create(self, entries: Sequence[Entry]) -> None:
        """Built aside and swapped in, so that the file is never half made."""
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._clear_leftovers()
        handle, name = tempfile.mkstemp(
            dir=self._file.parent, prefix=f".{self._file.name}.", suffix=".tmp"
        )
        os.close(handle)
        temporary = Path(name)
        try:
            with closing(sqlite3.connect(temporary)) as db, db:
                for table in _TABLES.values():
                    db.execute(table)
                db.execute(f"PRAGMA user_version = {INDEX_VERSION:d}")
                _sync(db, None, entries)
            # What a process that died left behind belongs to the old file, not to this one.
            for suffix in ("-journal", "-wal", "-shm"):
                Path(f"{self._file}{suffix}").unlink(missing_ok=True)
            temporary.replace(self._file)
        finally:
            temporary.unlink(missing_ok=True)
            Path(f"{temporary}-journal").unlink(missing_ok=True)

    def _clear_leftovers(self) -> None:
        """Removes what a rebuild of this index left behind when it was killed."""
        # The names that `_create` gives, and the journal that SQLite adds to them.
        own = re.compile(rf"\.{re.escape(self._file.name)}\.[a-z0-9_]{{8}}\.tmp(-journal)?")
        limit = time.time() - LEFTOVER_AGE_SECONDS
        for path in self._file.parent.iterdir():
            if own.fullmatch(path.name):
                # Tidying up is no reason to refuse the order.
                with suppress(OSError):
                    if path.lstat().st_mtime < limit:
                        path.unlink()

    def _unusable(self) -> CommandError:
        return CommandError(
            WORK_DIR_NOT_USABLE,
            f"No se puede escribir el índice «{self._file}».",
            "Revisa MCC_STATE_DIR, sus permisos y el espacio en disco.",
            details={"variable": "MCC_STATE_DIR", "path": self.path},
        )


def _held(db: sqlite3.Connection, project_id: str | None) -> dict[Key, Entry]:
    where = "WHERE (:project IS NULL OR project_id = :project)"
    parameters = {"project": project_id}
    accounts: dict[Key, list[str]] = {}
    links = f"SELECT project_id, folder, account_id FROM links {where} ORDER BY account_id"
    for project, folder, account_id in db.execute(links, parameters):
        accounts.setdefault((project, folder), []).append(account_id)
    held = {}
    rows = f"SELECT project_id, folder, stamp, status, item FROM videos {where}"
    for project, folder, stamp, status, item in db.execute(rows, parameters):
        summary = json.loads(item)
        # A row edited by hand: what the scan reads must be there, and the columns that
        # the search looks at must say the same.
        if not (
            is_summary(summary)
            and (summary["project_id"], summary["status"]) == (project, status)
            and isinstance(folder, str)
            and isinstance(stamp, str)
        ):
            raise ValueError("a row of the index makes no sense")
        linked = tuple(accounts.get((project, folder), ()))
        held[project, folder] = Entry(project, folder, stamp, summary, linked)
    return held


def _sync(db: sqlite3.Connection, project_id: str | None, entries: Sequence[Entry]) -> None:
    """Writes only what differs, inside the transaction of the caller."""
    held = _held(db, project_id)
    wanted = {entry.key: entry for entry in entries}
    for key in held.keys() | wanted.keys():
        entry = wanted.get(key)
        if entry == held.get(key):
            continue
        for table in ("videos", "links"):
            db.execute(f"DELETE FROM {table} WHERE project_id = ? AND folder = ?", key)
        if entry is None:
            continue
        status = entry.summary["status"]
        item = json.dumps(dict(entry.summary), ensure_ascii=False)
        db.execute("INSERT INTO videos VALUES (?, ?, ?, ?, ?)", (*key, entry.stamp, status, item))
        db.executemany(
            "INSERT INTO links VALUES (?, ?, ?)", [(*key, account) for account in entry.accounts]
        )
