"""BUG-04 and BUG-05 of bug-slow-tests: `invoke` answers as the installed command does."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from tests.support.cli import MCC, invoke
from tests.support.rclone import FakeRclone, kills_its_caller


def environment(tmp_path: Path) -> dict[str, str]:
    kept = {n: v for n, v in os.environ.items() if not n.startswith(("MCC_", "XDG_"))}
    home, store = tmp_path / "home", tmp_path / "store"
    home.mkdir()
    store.mkdir()
    return kept | {"HOME": str(home), "TMPDIR": str(home), "MCC_CONTENT_ROOT": str(store)}


def comparable(result: subprocess.CompletedProcess[str]) -> tuple[int, Any, str]:
    """All but what changes from one run to the next."""
    said: Any = result.stdout
    if said.startswith("{"):
        said = json.loads(said)
        del said["meta"]["request_id"], said["meta"]["duration_ms"]
    return result.returncode, said, result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ("--version",),
        ("config", "show"),
        ("project", "list", "--human"),
        ("project", "pause", "nada"),
        ("no-existe",),
    ],
)
def test_the_same_answer_as_the_installed_command(tmp_path: Path, args: tuple[str, ...]) -> None:
    env = environment(tmp_path)

    def installed() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [MCC, *args], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60
        )

    installed()  # The first order of a machine also creates what the next ones find.
    real = installed()

    assert comparable(invoke(*args, env=env, cwd=tmp_path)) == comparable(real)


def test_nothing_of_an_order_stays_in_the_process(tmp_path: Path) -> None:
    env = environment(tmp_path) | {"MCC_HOST_ID": "otra"}

    def state() -> tuple[Any, ...]:
        streams = sys.stdout, sys.stderr
        return dict(os.environ), Path.cwd(), sys.argv, streams, tempfile.tempdir

    before = state()

    assert invoke("config", "show", env=env, cwd=tmp_path).returncode == 0

    assert state() == before


@pytest.mark.parametrize(
    "told", [{"kill_after": "a.md"}, {"hooks": [{"command": "cat", "match": "", "kill": True}]}]
)
def test_a_fake_that_kills_its_caller_is_never_run_from_this_process(
    tmp_path: Path, told: dict[str, Any]
) -> None:
    fake = FakeRclone(tmp_path / "bin", tmp_path / "drive")
    assert not kills_its_caller(str(fake.folder))

    fake.configure(**told)

    assert kills_its_caller(str(fake.folder))
