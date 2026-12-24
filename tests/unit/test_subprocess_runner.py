"""The adapters that probe the machine, using only the running interpreter."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.adapters.outbound import machine
from mcc.shared.adapters.outbound.machine import HookFolder, SubprocessRunner


def test_run_returns_the_exit_code_and_the_output() -> None:
    result = SubprocessRunner().run([sys.executable, "-c", "print('hola'); raise SystemExit(3)"])

    assert (result.returncode, result.stdout) == (3, "hola\n")


def test_a_command_that_cannot_start_or_hangs_fails(tmp_path: Path) -> None:
    assert SubprocessRunner().run([str(tmp_path / "no-existe")]).returncode != 0
    slow = [sys.executable, "-c", "import time; time.sleep(30)"]
    assert SubprocessRunner(timeout=0.2).run(slow).returncode != 0


def test_find_prefers_the_local_folder(tmp_path: Path) -> None:
    tool = tmp_path / "mcc-test-tool"
    tool.write_text("#!/bin/sh\n", encoding="utf-8")
    tool.chmod(0o755)

    assert SubprocessRunner().find("mcc-test-tool", tmp_path) == str(tool)
    assert SubprocessRunner().find("mcc-test-tool") is None


def test_only_an_executable_hook_is_read(tmp_path: Path) -> None:
    hook = tmp_path / "pre-push"
    hook.write_text("lefthook\n", encoding="utf-8")

    assert HookFolder().read(hook) is None
    hook.chmod(0o755)
    assert HookFolder().read(hook) == "lefthook\n"
    assert HookFolder().read(tmp_path / "commit-msg") is None


def test_a_probe_waits_five_seconds_at_most(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def record(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        seen.update(options)
        return subprocess.CompletedProcess(command, 0, "")

    monkeypatch.setattr(subprocess, "run", record)
    SubprocessRunner().run(["x"])

    assert machine.PROBE_TIMEOUT_SECONDS == 5
    assert seen["timeout"] == machine.PROBE_TIMEOUT_SECONDS


@pytest.mark.parametrize("method", ["is_file", "read_text"])
def test_a_hook_that_cannot_be_read_counts_as_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, method: str
) -> None:
    hook = tmp_path / "pre-push"
    hook.write_text("lefthook\n", encoding="utf-8")
    hook.chmod(0o755)

    def refuse(*args: object, **kwargs: object) -> None:
        raise PermissionError("denegado")

    monkeypatch.setattr(Path, method, refuse)

    assert HookFolder().read(hook) is None
