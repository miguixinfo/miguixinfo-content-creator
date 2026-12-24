"""Story 4.6, L2: first composes of one composition at once, with real processes."""

import multiprocessing
from multiprocessing.synchronize import Barrier
from pathlib import Path

from mcc.studio.adapters.outbound.scratch import ScratchCompositions

PROCESSES = 6
ROUNDS = 150
FILES = {"index.html": b"page", "assets/voz.wav": b"voice" * 1000, "assets/gsap.min.js": b"g"}


def _compose(scratch: str, together: Barrier, results: "multiprocessing.Queue[str]") -> None:
    store = ScratchCompositions(scratch)
    for number in range(ROUNDS):
        together.wait(timeout=60)
        try:
            changed = store.write("uno", "vid_1", f"mark-{number}", FILES)
        except Exception as error:
            results.put(f"error {number}: {error.__cause__ or error}")
        else:
            results.put(f"{number} {changed}")


def test_the_same_composition_written_at_once_is_written_once(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    together = context.Barrier(PROCESSES)
    results: multiprocessing.Queue[str] = context.Queue()
    workers = [
        context.Process(target=_compose, args=(str(tmp_path), together, results))
        for _ in range(PROCESSES)
    ]
    for worker in workers:
        worker.start()
    found = [results.get(timeout=60) for _ in range(PROCESSES * ROUNDS)]
    for worker in workers:
        worker.join(timeout=60)

    assert [line for line in found if line.startswith("error")] == []
    assert sorted(line for line in found if line.endswith("True")) == sorted(
        f"{number} True" for number in range(ROUNDS)
    )
    folder = tmp_path / "studio" / "uno" / "vid_1"
    assert sorted(path.name for path in folder.iterdir()) == sorted(
        f"mark-{number}" for number in range(ROUNDS)
    )
