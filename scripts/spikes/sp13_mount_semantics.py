"""Spike SP-13: atomic replace, visibility and appends of a folder, from one machine.

Usage: sp13_mount_semantics.py FOLDER, where FOLDER exists and is empty. It writes only inside
FOLDER, leaves its files there and prints the figures as JSON. See docs/decisions.md, SP-13.
"""

import argparse
import json
import multiprocessing
import os
import statistics
import time
from collections import Counter
from collections.abc import Sequence
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import Any

SIZE = 256 * 1024
WRITERS = 2


def replace(target: Path, content: bytes) -> None:
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    temporary.write_bytes(content)
    temporary.replace(target)  # os.replace


def version(number: int) -> bytes:
    letter = b"ab"[number % 2 : number % 2 + 1]
    return letter * SIZE


def keep_replacing(target: Path, stop: Event, count: Any) -> None:
    while not stop.is_set():
        replace(target, version(count.value + 1))
        count.value += 1


def atomic(folder: Path, reads: int) -> dict[str, Any]:
    target = folder / "atomic.bin"
    replace(target, version(0))
    stop, count = multiprocessing.Event(), multiprocessing.Value("i", 0)
    writer = multiprocessing.Process(target=keep_replacing, args=(target, stop, count))
    writer.start()
    while count.value == 0 and writer.is_alive():
        time.sleep(0.001)
    outcomes: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    changes, previous = 0, b""
    first, started = count.value, time.monotonic()
    for _ in range(reads):
        try:
            content = target.read_bytes()
        except OSError as error:
            outcomes["failed"] += 1
            errors[type(error).__name__] += 1
            continue
        if not content:
            outcomes["empty"] += 1
        elif content not in (version(0), version(1)):
            outcomes["partial"] += 1
        else:
            outcomes["complete"] += 1
            changes += bool(previous) and content != previous
            previous = content
    seconds, replaced = time.monotonic() - started, count.value - first
    stop.set()
    writer.join()
    return {
        "reads": reads,
        **{name: outcomes[name] for name in ("complete", "partial", "empty", "failed")},
        "errors": dict(errors),
        "replaces_during_reads": replaced,
        "version_changes_seen": changes,
        "seconds": round(seconds, 3),
        "writer_exit": writer.exitcode,
    }


def write_after(target: Path, content: bytes, started: Any) -> None:
    started.put(time.monotonic())
    replace(target, content)
    started.put(time.monotonic())


def visibility(folder: Path, repetitions: int, limit: float = 60.0) -> dict[str, Any]:
    target = folder / "visibility.txt"
    replace(target, b"-1")
    seen_after: list[float] = []
    write_took: list[float] = []
    for number in range(repetitions):
        expected = str(number).encode()
        times: Any = multiprocessing.Queue()
        writer = multiprocessing.Process(target=write_after, args=(target, expected, times))
        writer.start()
        started = times.get(timeout=limit)
        while True:
            try:
                found = target.read_bytes() == expected
            except OSError:
                found = False
            seen = time.monotonic()
            if found:
                break
            if seen - started > limit:
                raise TimeoutError(f"write {number} not visible after {limit} s")
            time.sleep(0.001)
        write_took.append(times.get(timeout=limit) - started)
        seen_after.append(seen - started)
        writer.join()
    return {
        "repetitions": repetitions,
        "seen_ms": summary(seen_after),
        "write_ms": summary(write_took),
    }


def summary(seconds: Sequence[float]) -> dict[str, float]:
    return {
        "median": round(statistics.median(seconds) * 1000, 2),
        "max": round(max(seconds) * 1000, 2),
    }


def append(target: Path, writer: int, lines: int, errors: Any) -> None:
    for number in range(lines):
        try:
            with target.open("ab") as stream:
                stream.write(f"{writer}-{number:05d}\n".encode())
        except OSError:
            with errors.get_lock():
                errors.value += 1


def lost(targets: Sequence[Path], lines: int) -> int:
    expected = {f"{writer}-{number:05d}" for writer in range(WRITERS) for number in range(lines)}
    found = {
        line for path in set(targets) for line in path.read_text("utf-8", "replace").split("\n")
    }
    return len(expected - found)


def appends(folder: Path, lines: int, settle: float) -> dict[str, Any]:
    layouts = {
        "common_file": [folder / "common.jsonl"] * WRITERS,
        "file_per_process": [folder / f"host{writer}.jsonl" for writer in range(WRITERS)],
    }
    result = {}
    for name, targets in layouts.items():
        errors = multiprocessing.Value("i", 0)
        processes = [
            multiprocessing.Process(target=append, args=(target, writer, lines, errors))
            for writer, target in enumerate(targets)
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join()
        at_once = lost(targets, lines)
        time.sleep(settle)
        result[name] = {
            "written": lines * WRITERS,
            "lost": at_once,
            "lost_after_settle": lost(targets, lines),
            "write_errors": errors.value,
        }
    return result


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--reads", type=int, default=1000)
    parser.add_argument("--repetitions", type=int, default=50)
    parser.add_argument("--lines", type=int, default=200)
    parser.add_argument("--settle", type=float, default=30.0)
    options = parser.parse_args(arguments)
    if any(options.folder.iterdir()):
        parser.error("FOLDER must be empty")
    figures = {
        "atomic": atomic(options.folder, options.reads),
        "visibility": visibility(options.folder, options.repetitions),
        "appends": appends(options.folder, options.lines, options.settle),
    }
    print(json.dumps(figures, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
