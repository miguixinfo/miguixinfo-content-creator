"""E06-REQ-11, INV-4, INV-12: what `cleanup --execute` can take out of the cloud, in 500 runs.

It never takes a file that is not in the confirmed list, never touches this side, and after it
and `restore --execute` the cloud has the same files with the same hashes. The cloud is a
folder, and the history and the videos are written by the test.
"""

import hashlib
import json
import random
import shutil
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path

from mcc.shared.api import Actor, CommandError, WarningInfo
from mcc.storage.adapters.outbound.local_tree import LocalTree
from mcc.storage.application import cleanup, restore, trash
from mcc.storage.application.push import Order
from mcc.storage.application.status import RemoteFile, project_parts
from mcc.storage.domain.cleanup import Render, is_removable
from mcc.storage.domain.exclusions import path_key
from mcc.storage.domain.marks import marks_in
from mcc.storage.domain.restore import Item
from tests.unit.test_sync_pull_properties import REMOTE, UNIT, FolderCloud

RUNS = 500
NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


class TrashCloud(FolderCloud):
    """`deletefile` as measured with Drive: of two with one name, one goes, to the trash."""

    def __init__(self, root: Path, bin_: Path) -> None:
        super().__init__(root)
        self.bin = bin_
        self.twice: set[str] = set()
        self.taken: list[str] = []
        # What happens to one side while the first file is taken out, and whether it fails.
        self.meanwhile: tuple[str, str] | None = None
        self.fails = False
        # The files of this project here, and whether the copy of each one taken out was the
        # same when it was asked.
        self.here = root
        self.same: dict[str, bool] = {}

    def _list(self, folder: str, pattern: str) -> tuple[RemoteFile, ...] | None:
        listed = super()._list(folder, pattern)
        if listed is None:
            return None
        again = tuple(f for f in listed if f"{folder}/{f.path}" in self.twice)
        return listed + again

    def _happen(self, what: str, path: str) -> None:
        if what == "cloud_changed":
            (self.root / "projects" / UNIT / path).write_bytes(b"changed meanwhile")
        elif what == "cloud_twice":
            self.twice.add(f"projects/{UNIT}/{path}")
        elif what == "local_changed":
            (self.here / path).write_bytes(b"changed meanwhile")
        else:
            (self.here / path).unlink(missing_ok=True)

    def trash(self, folder: str, path: str) -> None:
        full = f"{folder}/{path}"
        target = self.root / full
        inside = full.removeprefix(f"projects/{UNIT}/")
        copy = self.here / inside
        if target.is_file():
            self.same[inside] = copy.is_file() and copy.read_bytes() == target.read_bytes()
        if self.meanwhile:
            self._happen(*self.meanwhile)
            self.meanwhile = None
        if target.is_file():
            kept = self.bin / full
            kept.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(target, kept)
            if full in self.twice:
                self.twice.discard(full)
            else:
                target.unlink()
                self.taken.append(full.removeprefix(f"projects/{UNIT}/"))
        if self.fails:
            self.fails = False
            raise CommandError("PROVIDER_UNAVAILABLE", "cut", "Repite.")


class World:
    """One project with published videos, the same on both sides."""

    def __init__(self, top: Path, rng: random.Random) -> None:
        self.store = top / "store"
        self.here = self.store / "projects" / UNIT
        self.cloud = TrashCloud(top / "cloud", top / "trash")
        self.there = self.cloud.root / "projects" / UNIT
        self.cloud.here = self.here
        self.events = 0
        self.videos: list[str] = []
        self.both("project.yaml", b"project: p\n")
        self.both("library/raw/a.mp4", b"an original")
        for number in range(rng.randrange(1, 4)):
            folder = f"v{number}"
            self.videos.append(folder)
            names = [f"v00{n}.mp4" for n in range(1, rng.randrange(2, 4))]
            for name in names:
                self.both(f"videos/{folder}/renders/{name}", f"{folder} {name}".encode())
            if rng.random() < 0.5:
                self.both(f"videos/{folder}/renders/v001-proxy.mp4", b"a proxy")
            self.both(f"videos/{folder}/renders/v001.json", b"{}")
            days = 3 if rng.random() < 0.05 else 20
            manifest = {"renders": names}
            self.both(f"videos/{folder}/video.json", json.dumps(manifest).encode())
            self.publish(folder, "canal", days, "scheduled" if rng.random() < 0.05 else "published")

    def both(self, path: str, content: bytes) -> None:
        for root in (self.here, self.there):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(content)

    def publish(self, folder: str, account: str, days: int, status: str) -> None:
        """Of its last render."""
        manifest = json.loads((self.here / "videos" / folder / "video.json").read_bytes())
        at = (NOW - timedelta(days=days)).isoformat()
        sha = digest(f"{folder} {manifest['renders'][-1]}".encode())
        note = {"video_id": f"vid_{folder}", "account_id": account, "status": status}
        note |= {"published_at": at, "post_id": "post", "sha256": sha}
        self.both(f"videos/{folder}/publications/{account}.json", json.dumps(note).encode())

    def source(self) -> cleanup.Source:
        videos = []
        for folder in self.videos:
            top = self.here / "videos" / folder
            content = (top / "video.json").read_bytes()
            renders = tuple(
                Render("final", n, f"renders/{name}", digest(f"{folder} {name}".encode()))
                for n, name in enumerate(json.loads(content)["renders"], 1)
            )
            notes = tuple(
                cleanup.SourcePublication(
                    f.stem, f.relative_to(self.here).as_posix(), f.read_bytes()
                )
                for f in sorted((top / "publications").glob("*.json"))
            )
            videos.append(
                cleanup.SourceVideo(
                    f"vid_{folder}",
                    folder,
                    folder,
                    "archived",
                    renders,
                    notes,
                    digest(content),
                    False,
                    False,
                )
            )
        return cleanup.Source(tuple(videos), digest((self.here / "project.yaml").read_bytes()))

    def note(self, kind: str, path: str, video: str, sha: str, after: datetime | None) -> None:
        self.events += 1
        at = NOW + timedelta(seconds=self.events)
        if after is not None and at <= after:
            at = after + timedelta(microseconds=1)
        line = {"type": kind, "at": at.isoformat(), "event_id": f"evt_{self.events:026d}"}
        line |= {"subject_id": path, "from": video, "to": sha, "remote": REMOTE}
        line |= {"request_id": "req-1"}
        log = self.here / "events" / "20261228-host.jsonl"
        log.parent.mkdir(exist_ok=True)
        with log.open("a") as handle:
            handle.write(json.dumps(line) + "\n")

    def order(self, execute: bool, run: int) -> Order:
        parts = project_parts(UNIT)
        return Order(UNIT, parts, REMOTE, True, execute, False, f"20261228T{run:06d}Z-req-1")

    def cleanup(
        self, wanted: tuple[str, ...], plan_id: str | None, execute: bool, run: int
    ) -> trash.CleanupOrder:
        order = trash.CleanupOrder(
            self.order(execute, run), wanted, plan_id, "msg", Actor.AGENT, "req-1"
        )
        trash.check_request(order, "local")
        return order

    def run(self, order: trash.CleanupOrder) -> dict[str, object]:
        def record(marking: trash.Marking) -> tuple[WarningInfo, ...]:
            file = marking.file
            self.note(marking.kind, file.path, file.video_id, file.state.sha256, marking.after)
            return ()

        hooks = trash.Hooks(
            self.source, lambda _: nullcontext(), nullcontext, record, lambda *_: None
        )
        result = trash.cleanup(
            order,
            self.cloud,
            LocalTree(str(self.store)),
            hooks,
            host_id="host",
            now=NOW,
            after_days=14,
            host_role="local",
        )
        assert result.data is not None
        return dict(result.data)

    def restore(self, run: int) -> None:
        def record(item: Item) -> tuple[WarningInfo, ...]:
            mark = item.mark
            self.note("sync.cloud_restored", item.path, item.video_id, mark.sha256, mark.at)
            return ()

        restore.restore(
            restore.RestoreOrder(
                self.order(True, run), tuple(f"vid_{v}" for v in self.videos), "msg"
            ),
            tuple(restore.Video(f"vid_{v}", v) for v in self.videos),
            self.cloud,
            LocalTree(str(self.store)),
            nullcontext,
            record,
            (),
        )


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def content(top: Path) -> dict[str, str]:
    """Every file but the history and what `mcc` keeps for itself."""
    found = {}
    for file in sorted(top.rglob("*")):
        path = file.relative_to(top).as_posix()
        if file.is_file() and not {".mcc", "events"} & set(path.split("/")):
            found[path] = digest(file.read_bytes())
    return found


def perturb(world: World, rng: random.Random, listed: list[str]) -> str:
    """Something that changes between the plan and its confirmation."""
    renders = [p for p in content(world.there) if is_removable(p)]
    path = rng.choice(listed or renders)
    kind = rng.choice(
        ("nothing",) * 6
        + ("local_changed", "local_gone", "cloud_changed", "cloud_more", "cloud_less")
        + ("twice", "both_more", "scheduled", "cut", "meanwhile")
    )
    folder = path.split("/")[1]
    if kind == "local_changed":
        (world.here / path).write_bytes(b"other")
    elif kind == "local_gone":
        (world.here / path).unlink()
    elif kind == "cloud_changed":
        (world.there / path).write_bytes(b"other")
    elif kind == "cloud_more":
        (world.there / "videos" / folder / "renders" / "v009.mp4").write_bytes(b"new")
    elif kind == "cloud_less":
        (world.there / path).unlink()
    elif kind == "twice":
        world.cloud.twice.add(f"projects/{UNIT}/{path}")
    elif kind == "both_more":
        world.both(f"videos/{folder}/renders/v002-proxy.mp4", b"another proxy")
    elif kind == "scheduled":
        world.publish(folder, "otra", 1, "scheduled")
    elif kind == "cut":
        world.cloud.fails = True
    elif kind == "meanwhile":
        what = rng.choice(("cloud_changed", "cloud_twice", "local_changed", "local_gone"))
        world.cloud.meanwhile = what, rng.choice(listed or renders)
    return kind


def test_only_the_confirmed_list_ever_leaves_the_cloud(tmp_path: Path) -> None:
    rng = random.Random(20261228)
    taken_runs, refused, restored = 0, 0, 0
    happened: set[str] = set()

    for number in range(RUNS):
        top = tmp_path / str(number)
        world = World(top, rng)
        wanted = tuple(
            f"vid_{v}" for v in rng.sample(world.videos, rng.randrange(1, len(world.videos) + 1))
        )
        try:
            plan = world.run(world.cleanup(wanted, None, False, 1))["plan"]
        except CommandError:
            plan = None
        listed: list[str] = [f["path"] for f in plan["files"]] if isinstance(plan, dict) else []
        plan_id = str(plan["plan_id"]) if isinstance(plan, dict) else "plan_" + "0" * 32
        assert world.cloud.taken == [], "a plan takes nothing"
        kind = perturb(world, rng, listed)
        meanwhile = world.cloud.meanwhile
        here, there = content(world.store), content(world.there)

        try:
            data = world.run(world.cleanup(wanted, plan_id, True, 2))
            assert data["removed"] == world.cloud.taken
        except CommandError:
            refused += 1

        taken = world.cloud.taken
        assert set(taken) <= set(listed), (number, kind, taken)
        assert all(is_removable(path) for path in taken)
        # This side is as it was: not a byte more or less, but for what someone else did.
        now = content(world.store)
        if meanwhile and world.cloud.meanwhile is None and meanwhile[0].startswith("local_"):
            touched = f"projects/{UNIT}/{meanwhile[1]}"
            assert {p: s for p, s in now.items() if p != touched} == {
                p: s for p, s in here.items() if p != touched
            }, (number, meanwhile)
        else:
            assert now == here, (number, kind)
        if meanwhile and world.cloud.meanwhile is None:
            happened.add(meanwhile[0])
        # The copy here of each file was the same as the one taken out, and its mark stands.
        history = [log.read_bytes() for log in sorted((world.here / "events").glob("*.jsonl"))]
        marks = marks_in(history, REMOTE)
        for path in taken:
            assert world.cloud.same[path], (number, kind, meanwhile, path)
            assert marks[path_key(path)].sha256 == there[path], (number, kind, meanwhile, path)
        left = content(world.there)
        if kind != "meanwhile":
            assert left == {p: s for p, s in there.items() if p not in taken}, (number, kind)
        if kind not in ("nothing", "cut", "meanwhile"):
            assert taken == [], (number, kind)
        taken_runs += bool(taken)

        if taken and kind in ("nothing", "cut"):
            world.restore(3)
            assert content(world.there) == there, (number, kind)
            restored += 1
        shutil.rmtree(top)

    assert taken_runs >= 100, taken_runs
    assert refused >= 100, refused
    assert restored >= 80, restored
    assert happened == {"cloud_changed", "cloud_twice", "local_changed", "local_gone"}
