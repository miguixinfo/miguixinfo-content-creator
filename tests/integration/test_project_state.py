"""E02-REQ-05, 06, 08 and 12: pause, resume and archive a project.

Most cases run the application in this process, which is much faster than launching `mcc`;
those about processes and locks launch the real command.
"""

import errno
import fcntl
import hashlib
import json
import os
import stat
import subprocess
import sys
import sysconfig
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.shared.api import Actor, CommandError, Event
from mcc.workspace.adapters.outbound import manifests as manifest_files
from mcc.workspace.adapters.outbound.events import FileEventLog
from mcc.workspace.adapters.outbound.locks import FileLocks, lock_file
from mcc.workspace.adapters.outbound.manifests import Disk, FileManifests, ManifestFolder
from mcc.workspace.api import SendBlock, can_send
from mcc.workspace.application.projects import Written
from tests.support.contracts import assert_contract, load

MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
NAME = "project.yaml"


@dataclass
class Machine:
    """A store and the folders of one machine, all inside `tmp_path`."""

    store: Path
    state: Path
    env: dict[str, str]
    capsys: pytest.CaptureFixture[str]

    def run(self, *args: str) -> tuple[int, dict[str, Any]]:
        self.capsys.readouterr()
        exit_code = execute(create_app(), args)
        document: dict[str, Any] = json.loads(self.capsys.readouterr().out)
        assert_contract(document, exit_code)
        return exit_code, document

    def ok(self, *args: str) -> dict[str, Any]:
        exit_code, document = self.run(*args)
        assert exit_code == 0, document
        return document

    def start(self, *args: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [MCC, *args], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )

    def create(self, project_id: str = "uno") -> Path:
        self.ok("project", "create", project_id, "--kind", "generated")
        return self.folder(project_id)

    def folder(self, project_id: str = "uno") -> Path:
        return self.store / "projects" / project_id

    def status(self, project_id: str = "uno") -> str:
        text = (self.folder(project_id) / NAME).read_text(encoding="utf-8")
        status: str = yaml.safe_load(text)["status"]
        return status

    def events(self, project_id: str = "uno") -> list[dict[str, Any]]:
        files = sorted((self.folder(project_id) / "events").glob("*.jsonl"))
        return [json.loads(line) for file in files for line in file.read_text().splitlines()]


@pytest.fixture
def machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Machine:
    store, home, state = (tmp_path / name for name in ("store", "home", "state"))
    store.mkdir()
    home.mkdir()
    for name in [n for n in os.environ if n.startswith(("MCC_", "XDG_"))]:
        monkeypatch.delenv(name)
    values = {
        "HOME": str(home),
        "TMPDIR": str(home),
        "MCC_CONTENT_ROOT": str(store),
        "MCC_STATE_DIR": str(state),
        "MCC_HOST_ID": "nube",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return Machine(store, state, dict(os.environ), capsys)


def tree(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
        )
        for path in folder.rglob("*")
    }


def test_pausing_and_resuming_leaves_two_lines_in_the_file_of_the_machine(
    machine: Machine,
) -> None:
    folder = machine.create()

    paused = machine.ok("project", "pause", "uno")
    resumed = machine.ok("project", "resume", "uno", "--actor", "owner")

    assert paused["data"]["changed"] is True
    assert paused["data"]["project"]["status"] == "paused"
    assert paused["warnings"] == []
    assert resumed["data"]["project"]["status"] == machine.status() == "active"
    events = machine.events()
    assert [(e["from"], e["to"], e["actor"], e["type"]) for e in events] == [
        ("active", "paused", "agent", "project.paused"),
        ("paused", "active", "owner", "project.resumed"),
    ]
    assert [e["request_id"] for e in events] == [
        paused["meta"]["request_id"],
        resumed["meta"]["request_id"],
    ]
    for event in events:
        jsonschema.validate(event, load("event.schema.json"))
        assert event["subject_id"] == "uno"
        assert event["host_id"] == "nube"
        assert event["event_id"].startswith("evt_")
        assert datetime.fromisoformat(event["at"]).utcoffset() is not None
    days = {datetime.fromisoformat(e["at"]).strftime("%Y%m%d") for e in events}
    assert {p.name for p in (folder / "events").iterdir()} == {f"{d}-nube.jsonl" for d in days}


def test_each_machine_appends_only_to_its_own_file(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = machine.create()
    machine.ok("project", "pause", "uno")
    (first,) = (folder / "events").iterdir()
    before = first.read_bytes()

    monkeypatch.setenv("MCC_HOST_ID", "mac")
    machine.ok("project", "resume", "uno")

    assert first.read_bytes() == before
    assert len(list((folder / "events").glob("*-mac.jsonl"))) == 1


def test_a_line_cut_short_does_not_swallow_the_next_one(machine: Machine) -> None:
    folder = machine.create()
    machine.ok("project", "pause", "uno")
    (file,) = (folder / "events").iterdir()
    with file.open("a", encoding="utf-8") as handle:
        handle.write('{"cut')

    machine.ok("project", "resume", "uno")

    lines = file.read_text(encoding="utf-8").splitlines()
    assert lines[1] == '{"cut'
    assert json.loads(lines[2])["to"] == "active"


def _read_only(folder: Path) -> Callable[[], None]:
    (folder / "events").mkdir()
    (folder / "events").chmod(0o500)
    return lambda: (folder / "events").chmod(0o700)


def _a_file(folder: Path) -> Callable[[], None]:
    (folder / "events").write_text("")
    return lambda: None


def _a_link_out(folder: Path) -> Callable[[], None]:
    outside = folder.parent / "otro"
    outside.mkdir()
    (folder / "events").symlink_to(outside)
    return lambda: None


@pytest.mark.parametrize("spoil", [_read_only, _a_file, _a_link_out])
def test_an_event_that_cannot_be_written_warns_and_keeps_the_change(
    machine: Machine, spoil: Callable[[Path], Callable[[], None]]
) -> None:
    folder = machine.create()
    restore = spoil(folder)

    try:
        document = machine.ok("project", "pause", "uno")
    finally:
        restore()

    assert [warning["code"] for warning in document["warnings"]] == ["EVENT_NOT_RECORDED"]
    assert document["data"]["changed"] is True
    assert machine.status() == "paused"
    assert list(machine.store.rglob("*.jsonl")) == []


def test_the_warning_is_also_shown_to_people(machine: Machine) -> None:
    folder = machine.create()
    _a_file(folder)
    machine.capsys.readouterr()

    assert execute(create_app(), ["--human", "project", "pause", "uno"]) == 0

    assert "Aviso [EVENT_NOT_RECORDED]" in machine.capsys.readouterr().out


def change_behind_the_back(monkeypatch: pytest.MonkeyPatch, change: Callable[[Path], None]) -> None:
    """Someone else writes between the read and the write of the order."""
    replace = ManifestFolder.replace

    def late(
        self: ManifestFolder, name: str, document: Mapping[str, Any], fingerprint: str
    ) -> Written:
        change(Path(self.path(name)))
        return replace(self, name, document, fingerprint)

    monkeypatch.setattr(ManifestFolder, "replace", late)


@pytest.mark.parametrize(
    "change",
    [
        lambda path: path.write_text(path.read_text() + "note: ajeno\n"),
        lambda path: path.unlink(),
    ],
    ids=["edited", "removed"],
)
def test_a_manifest_changed_since_it_was_read_is_a_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, change: Callable[[Path], None]
) -> None:
    folder = machine.create()
    left: list[dict[str, str]] = []

    def other(path: Path) -> None:
        change(path)
        left.append(tree(folder))

    change_behind_the_back(monkeypatch, other)

    exit_code, document = machine.run("project", "pause", "uno")

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert tree(folder) == left[0]


def test_of_two_readers_only_the_first_writes(machine: Machine) -> None:
    machine.create()
    store = FileManifests(str(machine.store.resolve())).project("uno")
    first, second = store.load(NAME), store.load(NAME)
    assert first is not None and second is not None

    store.replace(NAME, first.document | {"name": "Primero"}, first.fingerprint)
    with pytest.raises(CommandError) as raised:
        store.replace(NAME, second.document | {"name": "Segundo"}, second.fingerprint)

    assert raised.value.code == "REVISION_CONFLICT"
    assert (store.read(NAME) or {})["name"] == "Primero"
    assert [p.name for p in machine.folder().iterdir()] == [NAME]


def test_an_order_waits_for_the_one_that_holds_the_manifest(machine: Machine) -> None:
    folder = machine.create()
    manifest = folder / NAME
    lock = lock_file(machine.state.resolve(), str(manifest.resolve()))
    with lock.open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        process = machine.start("project", "pause", "uno")
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=1.5)
        assert machine.status() == "active"
        # What the holder writes is what the waiting order then reads.
        manifest.write_text(manifest.read_text().replace("status: active", "status: archived"))

    out, _ = process.communicate(timeout=60)

    assert process.returncode == 5
    assert json.loads(out)["error"]["code"] == "INVALID_TRANSITION"
    assert machine.status() == "archived"


def test_a_lock_that_is_not_released_ends_as_a_conflict(tmp_path: Path) -> None:
    locks = FileLocks(str(tmp_path), timeout=0.1)

    with locks.hold("uno"), pytest.raises(CommandError) as raised, locks.hold("uno"):
        pass

    assert (raised.value.code, raised.value.retryable) == ("WRITE_LOCKED", True)
    # Released on the way out, also after a failure.
    with locks.hold("uno"):
        pass


def test_a_state_folder_that_cannot_hold_locks_is_named(tmp_path: Path) -> None:
    (tmp_path / "locks").write_text("")

    with pytest.raises(CommandError) as raised, FileLocks(str(tmp_path)).hold("uno"):
        pass

    assert raised.value.code == "WORK_DIR_NOT_USABLE"


@pytest.mark.parametrize("repetition", range(2))
def test_two_processes_at_once_lose_no_change(machine: Machine, repetition: int) -> None:
    machine.create()

    processes = [machine.start("project", order, "uno") for order in ("pause", "archive")]
    outputs = [json.loads(p.communicate(timeout=60)[0]) for p in processes]

    pause, archive = outputs
    events = [(e["from"], e["to"]) for e in machine.events()]
    assert archive["ok"] is True
    assert machine.status() == "archived"
    if pause["ok"]:
        assert events == [("active", "paused"), ("paused", "archived")]
    else:
        assert pause["error"]["code"] == "INVALID_TRANSITION"
        assert events == [("active", "archived")]


def test_two_creations_at_once_do_not_overwrite_each_other(machine: Machine) -> None:
    orders = [
        machine.start("project", "create", "uno", "--kind", "generated", "--name", name)
        for name in ("Primero", "Segundo")
    ]
    outputs = [json.loads(p.communicate(timeout=60)[0]) for p in orders]

    assert sorted(p.returncode for p in orders) == [0, 5]
    (winner,) = [o for o in outputs if o["ok"]]
    (loser,) = [o for o in outputs if not o["ok"]]
    assert loser["error"]["code"] == "ALREADY_EXISTS"
    assert winner["data"]["project"]["name"] in (machine.folder() / NAME).read_text()


STATES = ("active", "paused", "archived")
ORDERS = {"resume": "active", "pause": "paused", "archive": "archived"}
ALLOWED = {"active": ["paused", "archived"], "paused": ["active", "archived"], "archived": []}


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("state", STATES)
def test_the_whole_table_of_transitions(machine: Machine, state: str, order: str) -> None:
    folder = machine.create()
    manifest = folder / NAME
    manifest.write_text(manifest.read_text().replace("status: active", f"status: {state}"))
    before = tree(folder)
    target = ORDERS[order]

    exit_code, document = machine.run("project", order, "uno")

    if target == state:
        # Repeating a completed order changes nothing (AD-4).
        assert (exit_code, document["data"]["changed"]) == (0, False)
        assert tree(folder) == before
    elif target in ALLOWED[state]:
        assert (exit_code, document["data"]["changed"]) == (0, True)
        assert machine.status() == target
    else:
        error = document["error"]
        assert (exit_code, error["code"]) == (5, "INVALID_TRANSITION")
        assert error["details"] == {"from": state, "to": target, "allowed": ALLOWED[state]}
        assert tree(folder) == before


def test_archiving_keeps_every_file_and_the_list_shows_it(machine: Machine) -> None:
    folder = machine.create()
    machine.create("dos")
    (folder / "library" / "raw").mkdir(parents=True)
    (folder / "library" / "raw" / "clip.bin").write_bytes(b"original")
    (folder / "notes.md").write_text("nota")
    manifest = folder / NAME
    before = tree(folder)
    other = tree(machine.folder("dos"))
    content = yaml.safe_load(manifest.read_text())

    machine.ok("project", "archive", "uno")

    after = tree(folder)
    (events,) = [p for p in after if p.endswith(".jsonl")]
    assert set(after) - set(before) == {"events", events}
    assert {p for p in before if before[p] != after[p]} == {NAME}
    assert yaml.safe_load(manifest.read_text()) == content | {"status": "archived"}
    # Nothing is written in another project (INV-13).
    assert tree(machine.folder("dos")) == other
    items = machine.ok("project", "list")["data"]["items"]
    assert {i["project_id"]: i["status"] for i in items} == {"uno": "archived", "dos": "active"}


def test_a_dry_run_writes_nothing(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    machine.create()
    monkeypatch.delenv("MCC_HOST_ID")
    before = tree(machine.store), tree(machine.state)

    data = machine.ok("project", "pause", "uno", "--dry-run")["data"]

    assert data["changed"] is False
    assert data["plan"] == {"from": "active", "to": "paused"}
    assert (tree(machine.store), tree(machine.state)) == before


@pytest.mark.parametrize(
    ("args", "exit_code", "code"),
    [
        (("nada",), 4, "PROJECT_NOT_FOUND"),
        (("No Vale",), 3, "INVALID_IDENTIFIER"),
        (("uno", "--actor", "nadie"), 2, "USAGE_ERROR"),
    ],
)
def test_an_order_that_cannot_be_done_writes_nothing(
    machine: Machine, args: tuple[str, ...], exit_code: int, code: str
) -> None:
    machine.create()
    before = tree(machine.store)

    result, document = machine.run("project", "pause", *args)

    assert (result, document["error"]["code"]) == (exit_code, code)
    assert tree(machine.store) == before


def test_the_real_command_answers_in_text_too(machine: Machine) -> None:
    machine.create()

    done = subprocess.run(
        [sys.executable, "-m", "mcc.cli.wiring", "--human", "project", "pause", "uno"],
        env=machine.env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, done.stderr
    assert "uno" in done.stdout and "paused" in done.stdout


def meanwhile(monkeypatch: pytest.MonkeyPatch, other: Callable[[], None]) -> None:
    """Holds the next order right before its first swap and lets `other` run."""
    sync = Disk.sync

    def held(self: Disk, handle: int) -> None:
        monkeypatch.setattr(Disk, "sync", sync)
        other()
        sync(self, handle)

    monkeypatch.setattr(Disk, "sync", held)


def as_another_machine(machine: Machine, *orders: tuple[str, ...]) -> Callable[[], None]:
    """Real processes with a `MCC_STATE_DIR` of their own, so no lock is shared."""
    env = machine.env | {
        "MCC_STATE_DIR": str(machine.state.parent / "state-mac"),
        "MCC_HOST_ID": "mac",
    }

    def run() -> None:
        for order in orders:
            done = subprocess.run(
                [MCC, "project", *order], env=env, capture_output=True, text=True, timeout=60
            )
            assert done.returncode == 0, done.stdout

    return run


CREATE = ("create", "uno", "--kind", "generated")


def test_a_late_creation_does_not_undo_the_pause_of_another_machine(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    left: list[dict[str, str]] = []
    other = as_another_machine(machine, CREATE, ("pause", "uno"))

    def run() -> None:
        other()
        # Without the temporary file of the order that is being held.
        left.append({p: d for p, d in tree(machine.store).items() if not p.endswith(".tmp")})

    meanwhile(monkeypatch, run)

    exit_code, document = machine.run("project", *CREATE)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert tree(machine.store) == left[0]
    assert can_send("uno").block == SendBlock.PROJECT_PAUSED
    # Asked again, it finds the project and leaves it paused.
    assert machine.ok("project", *CREATE)["data"]["changed"] is False
    assert machine.status() == "paused"


def test_two_machines_that_create_the_same_project_write_it_once(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.create("dos")
    meanwhile(monkeypatch, as_another_machine(machine, CREATE))

    document = machine.ok("project", *CREATE)

    assert document["data"]["changed"] is False
    assert machine.status() == "active"


@pytest.fixture
def folder_sync_fails(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    def start() -> None:
        sync = Disk.sync

        def failing(self: Disk, handle: int) -> None:
            if stat.S_ISDIR(os.fstat(handle).st_mode):
                raise OSError(errno.EIO, "no")
            sync(self, handle)

        monkeypatch.setattr(Disk, "sync", failing)

    return start


def test_a_change_whose_folder_cannot_be_synced_is_recorded_and_warns(
    machine: Machine, folder_sync_fails: Callable[[], None]
) -> None:
    machine.create()
    folder_sync_fails()

    document = machine.ok("project", "pause", "uno")

    assert [warning["code"] for warning in document["warnings"]] == ["WRITE_NOT_SYNCED"]
    assert document["data"]["changed"] is True
    assert machine.status() == "paused"
    assert [event["to"] for event in machine.events()] == ["paused"]


def test_a_creation_whose_folder_cannot_be_synced_warns(
    machine: Machine, folder_sync_fails: Callable[[], None]
) -> None:
    folder_sync_fails()

    document = machine.ok("project", *CREATE)

    assert [warning["code"] for warning in document["warnings"]] == ["WRITE_NOT_SYNCED"] * 2
    assert document["data"]["changed"] is True
    assert machine.status() == "active"


def event(at: str) -> Event:
    return Event(
        event_id="evt_" + "0" * 26,
        at=at,
        host_id="nube",
        actor=Actor.AGENT,
        type="project.paused",
        subject_id="uno",
        from_state="active",
        to_state="paused",
        request_id="req",
    )


def test_the_day_of_the_file_is_the_one_in_utc(tmp_path: Path) -> None:
    folder = tmp_path.resolve()

    FileEventLog(str(folder)).append(event("2026-12-24T23:30:00-05:00"))

    assert [path.name for path in (folder / "events").iterdir()] == ["20261225-nube.jsonl"]


def test_a_link_put_in_place_of_the_history_after_the_check_is_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path.resolve() / "uno"
    (folder / "events").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.write_text("intacto")
    check = manifest_files.is_writable_inside

    def then_linked(inside: Path, target: Path) -> bool:
        answer = check(inside, target)
        target.symlink_to(outside)
        return answer

    monkeypatch.setattr("mcc.workspace.adapters.outbound.events.is_writable_inside", then_linked)

    with pytest.raises(OSError):
        FileEventLog(str(folder)).append(event("2026-12-24T10:00:00+00:00"))

    assert outside.read_text() == "intacto"
