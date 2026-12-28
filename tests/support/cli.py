"""Run `mcc` in this process, with the same observable result as running the command.

`invoke` stands in for `subprocess.run([MCC, ...], env=..., cwd=..., text=True)`: it gives `mcc`
that environment and that folder, calls the same `main()` as the installed command, and returns
its exit code, stdout and stderr. It saves the start of an interpreter for every order.

Output is what reaches `sys.stdout` and `sys.stderr` and also descriptors 1 and 2, where a child
that inherits them writes. An order in this process that takes more than `TIMEOUT` seconds is
interrupted with `subprocess.TimeoutExpired`, as the launched one.

Whatever is about the process itself keeps launching it: the installed command and its help,
bytes that are not UTF-8, signals, kills, locks between processes and orders that must not share
memory. `invoke` also launches it when the fake rclone is told to kill its caller.
"""

import io
import os
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
import traceback
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from mcc.cli.wiring import main
from tests.support.rclone import kills_its_caller

MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
TIMEOUT = 60.0


class _TooLong(BaseException):
    """Not an `Exception`, so that no handler of `mcc` takes it for a failure of the order."""


def invoke(*args: str, env: Mapping[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    command = [MCC, *args]
    if kills_its_caller(env.get("PATH", os.defpath)):
        return subprocess.run(
            command,
            cwd=cwd,
            env=dict(env),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=TIMEOUT,
        )

    with tempfile.TemporaryFile() as first, tempfile.TemporaryFile() as second:
        out = io.TextIOWrapper(first, encoding="utf-8")
        # As the `stderr` of a process: each line leaves at once, and nothing fails to be written.
        err = io.TextIOWrapper(
            second, encoding="utf-8", errors="backslashreplace", line_buffering=True
        )
        code: int | None = None
        try:
            with _process(command, env, cwd), _output(out, err), _time_limit():
                code = _exit_code()
        except _TooLong:
            pass
        said = _read(out), _read(err)
    if code is None:
        raise subprocess.TimeoutExpired(command, TIMEOUT, *said)
    return subprocess.CompletedProcess(command, code, *said)


def _exit_code() -> int:
    """Run `main` and end as the interpreter would."""
    try:
        main()
    except SystemExit as exit_:
        if exit_.code is None:
            return 0
        if isinstance(exit_.code, int):
            return exit_.code & 0xFF
        print(exit_.code, file=sys.stderr)
        return 1
    except Exception:
        traceback.print_exc()
        return 1
    return 0


@contextmanager
def _process(command: list[str], env: Mapping[str, str], cwd: Path) -> Iterator[None]:
    """The environment, folder and arguments of a new process, and back."""
    environment, folder = dict(os.environ), Path.cwd()
    argv, temporary = sys.argv, tempfile.tempdir
    # The C library reads `TZ` once: it has to be told of a change.
    zoned = "TZ" in env or "TZ" in environment
    try:
        # `mcc` keeps `os.environ` itself: its content changes, not the object.
        _replace_environment(env)
        if zoned:
            time.tzset()
        os.chdir(cwd)
        # `TMPDIR` is read again, as by a new process.
        tempfile.tempdir = None
        sys.argv = command
        yield
    finally:
        sys.argv, tempfile.tempdir = argv, temporary
        os.chdir(folder)
        _replace_environment(environment)
        if zoned:
            time.tzset()


def _replace_environment(env: Mapping[str, str]) -> None:
    values = dict(env)  # `env` may be `os.environ` itself.
    os.environ.clear()
    os.environ.update(values)


@contextmanager
def _output(out: io.TextIOWrapper, err: io.TextIOWrapper) -> Iterator[None]:
    """Send `sys.stdout`, `sys.stderr` and descriptors 1 and 2 to `out` and `err`, and back.

    What is restored is whatever was there, so it lives with the capture of pytest.
    """
    streams = sys.stdout, sys.stderr
    _flush(*streams, sys.__stdout__, sys.__stderr__)
    kept = os.dup(1), os.dup(2)
    try:
        os.dup2(out.fileno(), 1)
        os.dup2(err.fileno(), 2)
        sys.stdout, sys.stderr = out, err
        yield
    finally:
        try:
            # What was written past the replaced streams belongs to this order too.
            _flush(sys.__stdout__, sys.__stderr__)
        finally:
            sys.stdout, sys.stderr = streams
            for number, saved in enumerate(kept, 1):
                os.dup2(saved, number)
                os.close(saved)


def _flush(*streams: object) -> None:
    for stream in streams:
        if isinstance(stream, io.TextIOWrapper) and not stream.closed:
            stream.flush()


@contextmanager
def _time_limit() -> Iterator[None]:
    """Interrupt an order that hangs, so that the suite names its test instead of stopping."""

    def expire(number: int, frame: object) -> None:
        raise _TooLong

    handler = signal.signal(signal.SIGALRM, expire)
    timer = signal.setitimer(signal.ITIMER_REAL, TIMEOUT)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *timer)
        signal.signal(signal.SIGALRM, handler)


def _read(stream: io.TextIOWrapper) -> str:
    stream.flush()
    stream.seek(0)
    # Universal newlines, as `text=True` reads a pipe.
    return io.TextIOWrapper(io.BytesIO(stream.buffer.read()), encoding="utf-8").read()
