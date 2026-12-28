"""E02-REQ-10 and 11: `video list` over a local index that can be thrown away."""

import base64
import json
import os
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from mcc.workspace.adapters.outbound.index import SqliteIndex
from mcc.workspace.adapters.outbound.locks import FileLocks
from mcc.workspace.adapters.outbound.manifests import ManifestFolder
from mcc.workspace.domain.index import INDEX_VERSION
from tests.integration import test_video as videos

Machine = videos.Machine
machine = videos.machine
tree = videos.tree
project, new_video, manifest = videos.project, videos.new_video, videos.manifest
edit, put, read = videos.edit, videos.put, videos.read


def age(store: Path, seconds: int = 3600) -> None:
    """Old files, whose date and size the index may trust."""
    past = time.time() - seconds
    for path in store.rglob("*"):
        os.utime(path, (past, past))


def listed(m: Machine, *args: str) -> dict[str, Any]:
    return m.ok("video", "list", *args)


def slugs(document: dict[str, Any]) -> list[str]:
    return [item["slug"] for item in document["data"]["items"]]


def statuses(m: Machine, *args: str) -> dict[str, str]:
    return {item["slug"]: item["status"] for item in listed(m, *args)["data"]["items"]}


def index_file(m: Machine) -> Path:
    (found,) = m.state.glob("index-*.sqlite")
    return found


def publish(m: Machine, slug: str, account_id: str, project_id: str = "uno") -> None:
    """Stands in for E05: the video belongs to the account."""
    folder = manifest(m, slug, project_id).parent / "publications"
    folder.mkdir(exist_ok=True)
    (folder / f"{account_id}.json").write_text("{}", encoding="utf-8")


@pytest.fixture
def two(machine: Machine) -> Machine:
    """`uno` with videos `a`, `b` and `c`; `dos` with `d`."""
    project(machine)
    project(machine, "dos")
    for slug, project_id in (("a", "uno"), ("b", "uno"), ("c", "uno"), ("d", "dos")):
        new_video(machine, slug, project_id)
    put(machine, "review", "b")
    put(machine, "review", "d", "dos")
    publish(machine, "a", "cuenta-uno")
    publish(machine, "b", "cuenta-uno")
    publish(machine, "c", "cuenta-dos")
    publish(machine, "d", "cuenta-uno", "dos")
    age(machine.store)
    return machine


def render(version: int, kind: str = "final", duration_s: float = 12.5) -> dict[str, Any]:
    return {
        "render_id": f"rnd_{version:026d}",
        "kind": kind,
        "version": version,
        "path": f"renders/v{version:03d}.mp4",
        "sha256": str(version) * 64,
        "duration_s": duration_s,
    }


def summary_of(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: entry[key] for key in ("render_id", "kind", "version", "duration_s")}


# E10-REQ-01.4: the last version of each video.


@pytest.mark.parametrize(
    ("renders", "latest"),
    [
        ([], None),
        ([render(1)], 0),
        ([render(1), render(2, "preview", 20), render(3, "preview", 28.4)], 2),
        # The highest version, wherever it is in the list.
        ([render(3), render(1), render(2)], 0),
    ],
    ids=["none", "one", "three", "out-of-order"],
)
def test_it_says_the_last_render_of_each_video(
    two: Machine, renders: list[dict[str, Any]], latest: int | None
) -> None:
    listed(two)  # already in the index, without renders
    edit(manifest(two, "a"), renders=renders)
    expected = None if latest is None else summary_of(renders[latest])

    for _ in range(2):  # read from the manifest and then from the index
        item = listed(two, "--project", "uno")["data"]["items"][0]
        assert item["latest_render"] == expected
        age(two.store)


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"render_id": "rnd_1", "kind": "other", "version": 1, "duration_s": 1.0},
        {"render_id": "rnd_1", "kind": "final", "version": True, "duration_s": 1.0},
        {"render_id": "rnd_1", "kind": "final", "version": 1, "duration_s": "1"},
        {"render_id": 1, "kind": "final", "version": 1, "duration_s": 1.0},
        "rnd_1",
    ],
)
def test_a_row_with_a_senseless_last_render_is_rebuilt(two: Machine, value: object) -> None:
    before = listed(two)["data"]
    with sqlite3.connect(index_file(two)) as db:
        for rowid, item in db.execute("SELECT rowid, item FROM videos").fetchall():
            changed = json.loads(item) | {"latest_render": value}
            db.execute("UPDATE videos SET item = ? WHERE rowid = ?", (json.dumps(changed), rowid))
    db.close()

    assert listed(two)["data"] == before


# The answer and its filters.


def test_it_lists_every_video_with_what_identifies_it(two: Machine) -> None:
    data = listed(two)["data"]

    assert [(i["project_id"], i["slug"]) for i in data["items"]] == [
        ("dos", "d"),
        ("uno", "a"),
        ("uno", "b"),
        ("uno", "c"),
    ]
    item = data["items"][1]
    document = read(manifest(two, "a"))
    assert item["video_id"] == document["id"]
    assert (item["title"], item["kind"], item["status"]) == ("a", "generated", "idea")
    assert item["accounts"] == ["cuenta-uno"]
    assert Path(item["path"]) == manifest(two, "a").parent
    assert data["next_cursor"] is None


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("--project", "uno"), ["a", "b", "c"]),
        (("--project", "dos"), ["d"]),
        (("--status", "review"), ["d", "b"]),
        (("--status", "idea"), ["a", "c"]),
        (("--status", "approved"), []),
        (("--account", "cuenta-uno"), ["d", "a", "b"]),
        (("--account", "cuenta-dos"), ["c"]),
        (("--project", "uno", "--account", "cuenta-uno"), ["a", "b"]),
        (("--project", "uno", "--status", "review"), ["b"]),
        (("--account", "cuenta-uno", "--status", "review"), ["d", "b"]),
        (("--project", "uno", "--account", "cuenta-uno", "--status", "review"), ["b"]),
        (("--project", "uno", "--account", "cuenta-dos", "--status", "review"), []),
    ],
)
def test_filters_return_only_what_meets_all_of_them(
    two: Machine, args: tuple[str, ...], expected: list[str]
) -> None:
    listed(two)  # the other project is in the index too

    assert slugs(listed(two, *args)) == expected


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_following_the_cursors_gives_each_video_once(two: Machine, limit: int) -> None:
    seen: list[str] = []
    cursor: list[str] = []
    for _ in range(10):
        data = listed(two, "--limit", str(limit), *cursor)["data"]
        assert len(data["items"]) <= limit
        seen += [item["slug"] for item in data["items"]]
        if data["next_cursor"] is None:
            break
        cursor = ["--cursor", data["next_cursor"]]

    assert seen == ["d", "a", "b", "c"]


def test_the_cursor_keeps_the_filters(two: Machine) -> None:
    first = listed(two, "--account", "cuenta-uno", "--limit", "2")["data"]
    args = ("--account", "cuenta-uno", "--limit", "2", "--cursor", first["next_cursor"])

    assert slugs(listed(two, *args)) == ["b"]


@pytest.mark.parametrize(
    ("args", "exit_code", "code"),
    [
        (("--project", "No Vale"), 3, "INVALID_IDENTIFIER"),
        (("--account", "../x"), 3, "INVALID_IDENTIFIER"),
        (("--cursor", "no-es-un-cursor"), 3, "INVALID_IDENTIFIER"),
        (("--cursor", "' OR 1=1 --"), 3, "INVALID_IDENTIFIER"),
        (("--project", "nadie"), 4, "PROJECT_NOT_FOUND"),
        (("--status", "publicado"), 2, "USAGE_ERROR"),
        (("--limit", "0"), 2, "USAGE_ERROR"),
        (("--limit", "501"), 2, "USAGE_ERROR"),
    ],
)
def test_a_refused_query_writes_nothing(
    two: Machine, args: tuple[str, ...], exit_code: int, code: str
) -> None:
    before = tree(two.store), tree(two.state)

    result, document = two.run("video", "list", *args)

    assert (result, document["error"]["code"]) == (exit_code, code)
    assert (tree(two.store), tree(two.state)) == before
    assert not list(two.state.glob("index-*"))


def test_an_empty_store_lists_nothing_and_has_no_index(machine: Machine) -> None:
    assert listed(machine)["data"] == {"items": [], "next_cursor": None}
    data = machine.ok("index", "rebuild")["data"]

    assert (data["changed"], data["videos"], data["path"]) == (False, 0, None)
    assert tree(machine.store) == {}


# The index is disposable.


def test_the_index_is_local_and_the_store_is_only_read(two: Machine) -> None:
    before = tree(two.store)

    listed(two)
    two.ok("index", "rebuild")

    assert index_file(two).read_bytes().startswith(b"SQLite format 3")
    assert tree(two.store) == before
    assert not [p for p in two.store.rglob("*") if "sqlite" in p.name]


def test_deleting_the_index_and_rebuilding_it_answers_the_same(two: Machine) -> None:
    before = listed(two)["data"]
    index_file(two).unlink()

    data = two.ok("index", "rebuild")["data"]

    assert (data["changed"], data["videos"], Path(data["path"])) == (True, 4, index_file(two))
    assert listed(two)["data"] == before


def _other_version(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 999")


def _other_tables(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE links")


def _garbled_row(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("UPDATE videos SET item = '{'")


def _truncated(path: Path) -> None:
    path.write_bytes(path.read_bytes()[:5000])


def _link_into_the_store(path: Path) -> None:
    target = path.parent.parent / "store" / "projects" / "uno" / "project.yaml"
    path.unlink()
    path.symlink_to(target)


@pytest.mark.parametrize(
    "damage",
    [
        lambda path: path.unlink(),
        lambda path: path.write_bytes(os.urandom(8192)),
        lambda path: path.write_bytes(b""),
        _other_version,
        _other_tables,
        _garbled_row,
        _truncated,
        _link_into_the_store,
    ],
    ids=["missing", "random", "empty", "version", "tables", "row", "truncated", "link"],
)
def test_a_missing_or_damaged_index_is_rebuilt_before_answering(two: Machine, damage: Any) -> None:
    before = listed(two)["data"]
    store = tree(two.store)
    damage(index_file(two))

    assert listed(two)["data"] == before
    assert tree(two.store) == store
    assert not index_file(two).is_symlink()
    with sqlite3.connect(index_file(two)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == INDEX_VERSION


def test_unchanged_manifests_are_not_read_again(
    two: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed(two)
    loaded: list[str] = []
    original = ManifestFolder.load

    def counting(folder: ManifestFolder, name: str) -> Any:
        if name == "video.json":
            loaded.append(Path(folder.path(name)).parent.name)
        return original(folder, name)

    monkeypatch.setattr(ManifestFolder, "load", counting)

    listed(two)
    assert loaded == []
    edit(manifest(two, "b"), title="Otro")
    listed(two)
    assert loaded == ["20261224-b"]
    loaded.clear()
    two.ok("index", "rebuild")
    assert len(loaded) == 4


# The files win.


def test_a_manifest_changed_outside_gives_the_new_value(two: Machine) -> None:
    assert statuses(two, "--project", "uno")["a"] == "idea"

    put(two, "review", "a")
    age(two.store, seconds=1800)  # as old as a file that another machine wrote a while ago

    assert statuses(two, "--project", "uno")["a"] == "review"
    assert slugs(listed(two, "--status", "idea")) == ["c"]


def test_a_change_of_the_same_size_and_date_is_seen(two: Machine) -> None:
    listed(two)
    path = manifest(two, "a")
    before = path.stat()

    path.write_text(path.read_text().replace('"title": "a"', '"title": "z"'))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

    assert (path.stat().st_size, path.stat().st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    assert listed(two, "--project", "uno")["data"]["items"][0]["title"] == "z"


def test_a_just_written_file_is_read_again_whatever_its_date_says(
    two: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    age(two.store, seconds=0)
    listed(two)
    loaded: list[str] = []
    original = ManifestFolder.load

    def counting(folder: ManifestFolder, name: str) -> Any:
        loaded.append(name)
        return original(folder, name)

    monkeypatch.setattr(ManifestFolder, "load", counting)

    listed(two, "--project", "dos")

    assert "video.json" in loaded


def test_added_and_removed_videos_and_accounts_are_seen(two: Machine) -> None:
    listed(two)

    new_video(two, "e")
    shutil.rmtree(manifest(two, "a").parent)
    publish(two, "c", "cuenta-uno")
    (manifest(two, "b").parent / "publications" / "cuenta-uno.json").unlink()

    assert slugs(listed(two)) == ["d", "b", "c", "e"]
    assert slugs(listed(two, "--account", "cuenta-uno")) == ["d", "c"]


def test_a_removed_project_is_gone(two: Machine) -> None:
    listed(two)

    shutil.rmtree(two.folder("dos"))

    assert slugs(listed(two)) == ["a", "b", "c"]


def test_a_video_that_stops_fitting_its_project_is_reported(two: Machine) -> None:
    listed(two)
    config = two.folder("dos") / "project.yaml"
    config.write_text(config.read_text().replace("kind: generated", "kind: footage"))

    document = listed(two)

    assert slugs(document) == ["a", "b", "c"]
    assert [w["code"] for w in document["warnings"]] == ["MANIFEST_INVALID"]


def test_the_index_is_not_what_shows_a_video(two: Machine) -> None:
    listed(two)
    with sqlite3.connect(index_file(two)) as db:
        db.execute("UPDATE videos SET status = 'approved'")
    video_id = read(manifest(two, "a"))["id"]

    data = two.ok("video", "show", video_id, "--project", "uno")["data"]

    assert data["video"]["status"] == "idea"


# Broken manifests.


def test_a_broken_manifest_among_three_gives_two_results_and_a_warning(two: Machine) -> None:
    listed(two)
    manifest(two, "b").write_text("{", encoding="utf-8")

    for order in (("video", "list", "--project", "uno"), ("index", "rebuild")):
        document = two.ok(*order)
        (warning,) = document["warnings"]
        assert warning["code"] == "MANIFEST_INVALID"
        assert str(manifest(two, "b")) in warning["message"]
    # Also on the next query, and it does not hide the other project.
    again = listed(two)
    assert slugs(again) == ["d", "a", "c"]
    assert len(again["warnings"]) == 1
    # A query about another project says nothing of this one.
    assert listed(two, "--project", "dos")["warnings"] == []


def test_a_broken_project_does_not_hide_the_others(two: Machine) -> None:
    listed(two)
    config = two.folder("uno") / "project.yaml"
    config.write_text("name: [", encoding="utf-8")

    document = listed(two)

    assert slugs(document) == ["d"]
    assert str(config) in document["warnings"][0]["message"]
    exit_code, refused = two.run("video", "list", "--project", "uno")
    assert (exit_code, refused["error"]["code"]) == (3, "MANIFEST_INVALID")


def test_two_videos_with_the_same_identifier_list_once_and_warn(two: Machine) -> None:
    edit(manifest(two, "c"), id=read(manifest(two, "a"))["id"])

    document = listed(two, "--project", "uno")

    assert slugs(document) == ["a", "b"]
    assert str(manifest(two, "c")) in document["warnings"][0]["message"]


def test_linked_publications_are_not_followed_into_another_project(two: Machine) -> None:
    mine = manifest(two, "a").parent / "publications"
    shutil.rmtree(mine)
    mine.symlink_to(manifest(two, "d", "dos").parent / "publications")

    document = listed(two, "--project", "uno", "--account", "cuenta-uno")

    assert slugs(document) == ["b"]
    assert [w["code"] for w in document["warnings"]] == ["PATH_OUTSIDE_PROJECT"]


# Where it lives, several stores and several processes.


def test_two_stores_do_not_share_an_index(
    two: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = listed(two)["data"]
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(other))
    two.ok("project", "create", "uno", "--kind", "generated")
    two.ok("video", "create", "solo", "--project", "uno", "--date", "20261224")

    assert slugs(listed(two)) == ["solo"]
    assert len(list(two.state.glob("index-*.sqlite"))) == 2
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(two.store))
    assert listed(two)["data"] == first


@pytest.mark.parametrize("order", [("video", "list"), ("index", "rebuild")])
def test_a_state_folder_inside_the_store_is_refused(
    two: Machine, monkeypatch: pytest.MonkeyPatch, order: tuple[str, str]
) -> None:
    monkeypatch.setenv("MCC_STATE_DIR", str(two.store / "state"))
    before = tree(two.store)

    exit_code, document = two.run(*order)

    assert (exit_code, document["error"]["code"]) == (3, "WORK_DIR_NOT_USABLE")
    assert tree(two.store) == before


def test_a_store_id_that_is_a_path_is_refused(two: Machine) -> None:
    edit(two.store / "store.json", store_id="x/../../y")

    exit_code, document = two.run("video", "list")

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert not list(two.state.glob("**/*.sqlite"))


def test_an_index_that_cannot_be_written_says_so(two: Machine) -> None:
    listed(two)
    path = index_file(two)
    path.unlink()
    path.mkdir()

    exit_code, document = two.run("video", "list")

    assert (exit_code, document["error"]["code"]) == (3, "WORK_DIR_NOT_USABLE")


def test_a_dry_run_rebuild_writes_nothing(two: Machine) -> None:
    before = tree(two.store), tree(two.state)

    data = two.ok("index", "rebuild", "--dry-run")["data"]

    assert (data["changed"], data["videos"]) == (False, 4)
    assert data["plan"] == {"rebuilds": data["path"]}
    assert (tree(two.store), tree(two.state)) == before


def test_processes_rebuilding_and_listing_at_once_do_not_break_the_index(two: Machine) -> None:
    listed(two)
    orders = [("index", "rebuild"), ("video", "list")] * 4

    running = [two.start(*order) for order in orders]
    results = [(process.communicate(timeout=60), process.returncode) for process in running]

    assert [code for _, code in results] == [0] * len(orders), results
    assert slugs(listed(two)) == ["d", "a", "b", "c"]
    with sqlite3.connect(index_file(two)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert [p.name for p in two.state.glob("*index-*")] == [index_file(two).name]


# What cannot be looked at, hand edits and leftovers.


def test_an_unreadable_video_folder_does_not_hide_its_project(
    two: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed(two)
    closed = manifest(two, "b")
    video_id = read(manifest(two, "a"))["id"]
    original = Path.lstat

    def lstat(path: Path) -> os.stat_result:
        if path == closed:
            raise PermissionError(path)
        return original(path)

    monkeypatch.setattr(Path, "lstat", lstat)

    for order in (("video", "list", "--project", "uno"), ("index", "rebuild")):
        (warning,) = two.ok(*order)["warnings"]
        assert warning["code"] == "MANIFEST_INVALID"
        assert str(closed.parent) in warning["message"]
    assert slugs(listed(two)) == ["d", "a", "c"]
    # Looking for one video still refuses: the closed folder may be it.
    exit_code, refused = two.run("video", "show", video_id, "--project", "uno")
    assert (exit_code, refused["error"]["code"]) == (3, "MANIFEST_INVALID")


def test_a_dangling_manifest_link_is_reported(two: Machine) -> None:
    listed(two)
    path = manifest(two, "b")
    path.unlink()
    path.symlink_to("no-esta.json")

    document = listed(two, "--project", "uno")

    assert slugs(document) == ["a", "c"]
    (warning,) = document["warnings"]
    assert warning["code"] == "MANIFEST_INVALID"
    assert str(path) in warning["message"]


@pytest.mark.parametrize(
    "edit_row",
    [
        "item = json_set(item, '$.video_id', json('[1]'))",
        "item = json_set(item, '$.status', NULL)",
        "item = json_set(item, '$.reserve', 'no')",
        "item = json_set(item, '$.revision', json('true'))",
        "item = json_set(item, '$.title', 7)",
        "item = json_set(item, '$.project_id', 'otro')",
        "status = 'approved'",
        "stamp = x'00'",
    ],
)
def test_a_row_edited_by_hand_rebuilds_the_index(two: Machine, edit_row: str) -> None:
    before = listed(two)["data"]
    with sqlite3.connect(index_file(two)) as db:
        db.execute(f"UPDATE videos SET {edit_row}")

    assert slugs(listed(two, "--status", "approved")) == []
    # As text: `True == 1`, but they are not the same answer.
    assert json.dumps(listed(two)["data"]) == json.dumps(before)


@pytest.mark.parametrize(
    "args",
    [
        ("--project", "dos"),
        ("--status", "idea"),
        ("--account", "cuenta-uno"),
        (),
    ],
)
def test_a_cursor_of_another_query_is_refused(two: Machine, args: tuple[str, ...]) -> None:
    cursor = listed(two, "--project", "uno", "--limit", "1")["data"]["next_cursor"]

    exit_code, document = two.run("video", "list", *args, "--cursor", cursor)

    assert (exit_code, document["error"]["code"]) == (3, "INVALID_IDENTIFIER")
    assert cursor not in str(document)


def test_a_tampered_cursor_is_refused(two: Machine) -> None:
    cursor = listed(two, "--limit", "1")["data"]["next_cursor"]
    text = base64.urlsafe_b64decode(cursor).replace(b"20261224-d", b"20261224-a")
    forged = base64.urlsafe_b64encode(text).decode("ascii")

    exit_code, document = two.run("video", "list", "--cursor", forged)

    assert forged != cursor
    assert (exit_code, document["error"]["code"]) == (3, "INVALID_IDENTIFIER")


def test_a_rebuild_clears_only_its_own_old_leftovers(two: Machine) -> None:
    listed(two)
    name = index_file(two).name
    old = [f".{name}.abcd1234.tmp", f".{name}.abcd1234.tmp-journal"]
    kept = [
        f".{name}.zzzz9999.tmp",  # too recent
        ".index-otro.sqlite.abcd1234.tmp",
        f".{name}.abcd1234.tmp.bak",
        f".{name}.mine.tmp",
    ]
    for leftover in (*old, *kept):
        (two.state / leftover).write_bytes(b"x")
    past = time.time() - 7200
    for leftover in (*old, *kept[1:]):
        os.utime(two.state / leftover, (past, past))

    two.ok("index", "rebuild")

    assert [p for p in old if (two.state / p).exists()] == []
    assert [p for p in kept if not (two.state / p).exists()] == []


def test_the_index_is_only_touched_under_its_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[str] = []
    seen: list[list[str]] = []
    connect = sqlite3.connect

    @contextmanager
    def hold(_: FileLocks, key: str) -> Iterator[None]:
        held.append(key)
        try:
            yield
        finally:
            held.remove(key)

    def spy(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        seen.append(list(held))
        db: sqlite3.Connection = connect(*args, **kwargs)
        return db

    monkeypatch.setattr(FileLocks, "hold", hold)
    monkeypatch.setattr(sqlite3, "connect", spy)
    index = SqliteIndex(str(tmp_path), "sto_1")

    for use in (lambda: index.rebuild(()), lambda: index.entries(None)):
        seen.clear()
        use()
        assert seen and all(locks == [index.path] for locks in seen)


def _wrong_free_list(path: Path) -> None:
    """Damage that no query meets: the header counts free pages that are not there."""
    content = bytearray(path.read_bytes())
    content[36:40] = (3).to_bytes(4, "big")
    path.write_bytes(bytes(content))


def _one_more_column(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE videos ADD COLUMN extra TEXT")


@pytest.mark.parametrize("damage", [_wrong_free_list, _one_more_column])
def test_damage_that_no_query_would_meet_is_repaired_too(two: Machine, damage: Any) -> None:
    listed(two)
    damage(index_file(two))

    listed(two)

    with sqlite3.connect(index_file(two)) as db:
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert len(db.execute("PRAGMA table_info(videos)").fetchall()) == 5


def test_a_link_to_a_good_index_elsewhere_is_replaced(two: Machine, tmp_path: Path) -> None:
    listed(two)
    path = index_file(two)
    elsewhere = tmp_path / "elsewhere.sqlite"
    path.rename(elsewhere)
    path.symlink_to(elsewhere)
    before = elsewhere.read_bytes()
    edit(manifest(two, "a"), title="Otro")

    listed(two)

    assert not path.is_symlink()
    assert elsewhere.read_bytes() == before


def test_a_query_about_one_project_keeps_what_is_held_of_the_others(two: Machine) -> None:
    listed(two)

    listed(two, "--project", "uno")

    with sqlite3.connect(index_file(two)) as db:
        held = db.execute("SELECT count(*) FROM videos WHERE project_id = 'dos'").fetchone()[0]
    assert held == 1
