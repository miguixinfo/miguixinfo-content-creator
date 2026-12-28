"""Run `mcc` in this process, with the same observable result as running the command.

`invoke` stands in for `subprocess.run([MCC, ...], env=..., cwd=..., text=True)`: it gives `mcc`
that environment and that folder, calls the same `main()` as the installed command, and returns
its exit code, stdout and stderr. It saves the start of an interpreter for every order.

Whatever is about the process itself keeps launching it: the installed command and its help,
bytes that are not UTF-8, signals, kills, locks between processes and orders that must not share
memory. `invoke` also launches it when the fake rclone is told to kill its caller.
"""

import io
import os
import subprocess
import sys
import sysconfig
import tempfile
import traceback
from collections.abc import Mapping
from pathlib import Path

from mcc.cli.wiring import main
from tests.support.rclone import kills_its_caller

MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")


def invoke(*args: str, env: Mapping[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    if kills_its_caller(env.get("PATH", os.defpath)):
        return subprocess.run(
            [MCC, *args],
            cwd=cwd,
            env=dict(env),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )

    environment, folder = dict(os.environ), Path.cwd()
    argv, streams = sys.argv, (sys.stdout, sys.stderr)
    temporary = tempfile.tempdir
    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8") for _ in range(2))
    try:
        # `mcc` keeps `os.environ` itself: its content changes, not the object.
        os.environ.clear()
        os.environ.update(env)
        os.chdir(cwd)
        # `TMPDIR` is read again, as by a new process.
        tempfile.tempdir = None
        sys.argv, sys.stdout, sys.stderr = [MCC, *args], out, err
        try:
            main()
            code = 0
        except SystemExit as exit_:
            code = exit_.code if isinstance(exit_.code, int) else int(exit_.code is not None)
        except Exception:
            traceback.print_exc()
            code = 1
    finally:
        sys.argv, (sys.stdout, sys.stderr) = argv, streams
        tempfile.tempdir = temporary
        os.chdir(folder)
        os.environ.clear()
        os.environ.update(environment)
    said: list[str] = []
    for stream in (out, err):
        stream.flush()
        raw = stream.buffer
        assert isinstance(raw, io.BytesIO)
        # Universal newlines, as `text=True` reads a pipe.
        said.append(io.TextIOWrapper(io.BytesIO(raw.getvalue()), encoding="utf-8").read())
    return subprocess.CompletedProcess([MCC, *args], code, said[0], said[1])
