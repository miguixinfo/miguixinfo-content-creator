"""INV-12: no order that copies takes a file away, also with marks of a cleanup."""

import hashlib
import json
import random
from contextlib import nullcontext
from pathlib import Path

from mcc.shared.api import CommandError
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application.pull import Hooks, PullOrder, pull
from mcc.storage.application.push import Order, push
from mcc.storage.application.status import project_parts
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


def test_no_copy_order_takes_a_file_away(tmp_path: Path) -> None:
    rng = random.Random(20261228)
    cloud_root, stores = tmp_path / "cloud", [tmp_path / "one", tmp_path / "two"]
    projects = [store / "projects" / UNIT for store in stores]
    for folder in (cloud_root, *projects):
        folder.mkdir(parents=True)
    cloud = FolderCloud(cloud_root)
    there = cloud_root / "projects" / UNIT
    orders, seen_cleaned, events = 0, 0, 0
    hooks = Hooks(lambda path: nullcontext(), lambda p, c: c, lambda: None, lambda placed: ())

    def put(root: Path, path: str, content: bytes) -> None:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(content)

    while orders < STEPS:
        number = rng.randrange(2)
        here, store = projects[number], stores[number]
        change = rng.randrange(6)
        path = rng.choice(PATHS)
        if change == 0:
            put(here, path, rng.choice(CONTENTS))
        elif change == 1:
            # The cleanup that no order does yet: a mark, and the file leaves the cloud.
            events += 1
            line = {
                "type": f"sync.cloud_{rng.choice(('cleaned', 'cleaned', 'restored'))}",
                "at": f"2026-12-20T12:{events // 60:02d}:{events % 60:02d}+00:00",
                "event_id": f"evt_{events:026d}",
                "subject_id": path,
                "from": "vid_01",
                "to": digest(here / path),
            }
            log = here / "events" / f"20261220-host{number}.jsonl"
            log.parent.mkdir(exist_ok=True)
            with log.open("a") as handle:
                handle.write(json.dumps(line) + "\n")
            (there / path).unlink(missing_ok=True)
        elif change == 2:
            (here / path).unlink(missing_ok=True)

        before = files(there), files(here)
        parts = project_parts(UNIT)
        run_id = f"20261220T000000Z-{orders}"
        try:
            if rng.random() < 0.5:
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
            assert data is not None
            seen_cleaned += any(
                item["change"] == "cloud_cleaned"
                for key in ("not_pushed", "not_pulled")
                for item in data.get(key, ())
            )
        except CommandError:
            # A conflict is an answer too; nothing may be gone after it either.
            pass
        orders += 1
        assert before[0] <= files(there)
        assert before[1] <= files(here)
    assert seen_cleaned > 20
