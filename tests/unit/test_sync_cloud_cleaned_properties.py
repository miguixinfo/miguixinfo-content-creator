"""INV-12: no order that copies takes a file away, also with marks of a cleanup, nor `restore`.

And what a mark that stands holds back stays out of the cloud after a `push`.
"""

import hashlib
import json
import random
from collections.abc import Mapping
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from mcc.shared.api import CommandError
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application.pull import Hooks, PullOrder, pull
from mcc.storage.application.push import Order, push
from mcc.storage.application.restore import RestoreOrder, Video, restore
from mcc.storage.application.status import project_parts
from mcc.storage.domain.restore import Item
from tests.unit.test_sync_pull_properties import REMOTE, UNIT, FolderCloud

RENDERS = tuple(f"videos/v{n}/renders/v001.mp4" for n in range(3))
CONTENTS = (b"one", b"two", b"three")
# A mark of a path that is not a render means nothing.
PATHS = (*RENDERS, "notes.md")
STEPS = 500


def files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes() if file.is_file() else b"").hexdigest()


def put(root: Path, path: str, content: bytes) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_bytes(content)


def standing(*roots: Path) -> dict[str, str]:
    """The hash of each path whose last event, of the logs that are seen, is a cleanup."""
    last: dict[str, dict[str, Any]] = {}
    for root in roots:
        for log in root.glob("events/*.jsonl"):
            for line in log.read_text("utf-8").splitlines():
                event = json.loads(line)
                if event["at"] > last.get(event["subject_id"], {"at": ""})["at"]:
                    last[event["subject_id"]] = event
    return {p: e["to"] for p, e in last.items() if e["type"] == "sync.cloud_cleaned"}


def settle(here: Path, there: Path, paths: list[str]) -> None:
    """What a person does with a conflict: this side takes the version of the cloud, and what
    the cloud lacks is forgotten by the base, as something new."""
    for path in paths:
        if (there / path).is_file():
            put(here, path, (there / path).read_bytes())
    base = here.parents[1] / ".mcc" / "sync" / f"{UNIT}.json"
    base.unlink(missing_ok=True)


def test_restore_never_takes_a_file_away(tmp_path: Path) -> None:
    rng = random.Random(20261229)
    cloud_root, store = tmp_path / "cloud", tmp_path / "one"
    here, there = store / "projects" / UNIT, cloud_root / "projects" / UNIT
    here.mkdir(parents=True)
    there.mkdir(parents=True)
    cloud = FolderCloud(cloud_root)
    videos = tuple(Video(f"vid_{n}", f"v{n}") for n in range(3))
    events, restored, refused = 0, 0, 0

    def note(path: str, kind: str, sha256: str) -> None:
        nonlocal events
        events += 1
        line = {
            "type": f"sync.cloud_{kind}",
            "at": f"2026-12-20T12:{events // 60:02d}:{events % 60:02d}+00:00",
            "event_id": f"evt_{events:026d}",
            "subject_id": path,
            "from": "vid_01",
            "to": sha256,
            "remote": REMOTE,
        }
        log = here / "events" / "20261220-host.jsonl"
        log.parent.mkdir(exist_ok=True)
        with log.open("a") as handle:
            handle.write(json.dumps(line) + "\n")

    def record(item: Item) -> tuple[()]:
        note(item.path, "restored", item.mark.sha256)
        return ()

    for number in range(STEPS):
        path, change = rng.choice(RENDERS), rng.randrange(6)
        if change == 0:
            put(here, path, rng.choice(CONTENTS))
        elif change in (1, 2) and (here / path).is_file():
            note(path, "cleaned", digest(here / path))
            (there / path).unlink(missing_ok=True)
        elif change == 3:
            (here / path).unlink(missing_ok=True)
        elif change == 4:
            put(there, path, rng.choice(CONTENTS))

        before = files(there), files(here)
        contents = {p: digest(there / p) for p in before[0]}
        wanted = tuple(rng.sample([v.video_id for v in videos], rng.randrange(1, 4)))
        order = Order(
            UNIT, project_parts(UNIT), REMOTE, False, True, False, f"20261220T000000Z-{number}"
        )
        try:
            result = restore(
                RestoreOrder(order, wanted, "msg"),
                videos,
                cloud,
                LocalTree(str(store)),
                nullcontext,
                record,
                (),
            )
            assert result.data is not None
            restored += len(result.data["restored"])
        except CommandError:
            refused += 1
        assert before[0] <= files(there)
        assert before[1] <= files(here)
        # Nothing that the cloud had is replaced either.
        assert contents == {p: digest(there / p) for p in before[0]}
    assert restored >= 50, restored
    assert refused >= 30, refused


def test_no_copy_order_takes_a_file_away(tmp_path: Path) -> None:
    rng = random.Random(20261228)
    cloud_root, stores = tmp_path / "cloud", [tmp_path / "one", tmp_path / "two"]
    projects = [store / "projects" / UNIT for store in stores]
    for folder in (cloud_root, *projects):
        folder.mkdir(parents=True)
    cloud = FolderCloud(cloud_root)
    there = cloud_root / "projects" / UNIT
    orders, copied_with_marks, held, events = 0, 0, 0, 0
    hooks = Hooks(lambda path: nullcontext(), lambda p, c: c, lambda: None, lambda placed: ())

    while orders < STEPS:
        number = rng.randrange(2)
        here, store = projects[number], stores[number]
        change = rng.randrange(5)
        path = rng.choice(PATHS)
        if change == 0:
            put(here, path, rng.choice(CONTENTS))
        elif change in (1, 2):
            # The cleanup that no order does yet: a mark, and the file leaves the cloud.
            events += 1
            line = {
                "type": f"sync.cloud_{rng.choice(('cleaned', 'cleaned', 'restored'))}",
                "at": f"2026-12-20T12:{events // 60:02d}:{events % 60:02d}+00:00",
                "event_id": f"evt_{events:026d}",
                "subject_id": path,
                "from": "vid_01",
                "to": digest(here / path),
                "remote": REMOTE,
            }
            log = here / "events" / f"20261220-host{number}.jsonl"
            log.parent.mkdir(exist_ok=True)
            with log.open("a") as handle:
                handle.write(json.dumps(line) + "\n")
            (there / path).unlink(missing_ok=True)
        elif change == 3:
            (here / path).unlink(missing_ok=True)

        before = files(there), files(here)
        parts = project_parts(UNIT)
        run_id = f"20261220T000000Z-{orders}"
        pushing = rng.random() < 0.5
        marks = standing(here, there)
        # Out of the cloud, and here with what was taken out: `push` leaves it there.
        out = [
            p
            for p, sha256 in marks.items()
            if p in RENDERS and not (there / p).exists() and digest(here / p) == sha256
        ]
        out = [p for p in out if (here / p).is_file()]
        conflicts: list[str] = []
        data: Mapping[str, Any] | None
        try:
            if pushing:
                result = push(
                    Order(UNIT, parts, REMOTE, False, True, True, run_id),
                    cloud,
                    LocalTree(str(store)),
                    nullcontext,
                )
            else:
                result = pull(
                    PullOrder(UNIT, parts, REMOTE, False, True, f"host{number}", run_id),
                    cloud,
                    LocalTree(str(store)),
                    hooks,
                )
            data = result.data
        except CommandError as error:
            # A conflict is an answer too; nothing may be gone after it either.
            data = error.data
            if error.code == "SYNC_CONFLICT":
                assert data is not None
                conflicts = [item["path"] for item in data["conflicts"]]
        orders += 1
        assert before[0] <= files(there)
        assert before[1] <= files(here)
        if pushing:
            held += len(out)
            assert not [p for p in out if (there / p).exists()]
        if data is not None:
            marked = any(
                item["change"] == "cloud_cleaned"
                for key in ("not_pushed", "not_pulled")
                for item in data.get(key, ())
            )
            copied_with_marks += marked and bool(data.get("uploaded") or data.get("downloaded"))
        if conflicts:
            settle(here, there, conflicts)
    assert copied_with_marks >= 150, copied_with_marks
    assert held >= 100, held
