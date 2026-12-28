"""BUG-04 and BUG-05 of bug-slow-tests: `invoke` answers as the installed command does."""

import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.support import cli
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


def replaced_main(monkeypatch: pytest.MonkeyPatch, main: Callable[[], None]) -> None:
    monkeypatch.setattr(cli, "main", main)


def descriptors() -> list[tuple[int, int]]:
    return [(os.fstat(n).st_dev, os.fstat(n).st_ino) for n in (1, 2)]


CHILD = "import os; os.write(1, b'child out\\n'); os.write(2, b'child err\\n')"


def writes_past_the_streams() -> None:
    os.write(1, b"raw out\n")
    os.write(2, b"raw err\n")
    subprocess.run([sys.executable, "-c", CHILD], check=True, timeout=60)
    print("printed out")
    print("printed err", file=sys.stderr)


def test_what_is_written_to_the_descriptors_is_output_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    replaced_main(monkeypatch, writes_past_the_streams)
    before, streams = descriptors(), (sys.stdout, sys.stderr)

    result = invoke(env=environment(tmp_path), cwd=tmp_path)

    assert result.stdout == "raw out\nchild out\nprinted out\n"
    assert result.stderr == "raw err\nchild err\nprinted err\n"
    assert descriptors() == before and (sys.stdout, sys.stderr) == streams
    os.write(1, b"after\n")
    assert capfd.readouterr() == ("after\n", "")


@pytest.mark.parametrize("raised", [RuntimeError, KeyboardInterrupt])
def test_the_descriptors_come_back_when_main_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raised: type[BaseException]
) -> None:
    def main() -> None:
        os.write(2, b"before\n")
        raise raised("boom")

    replaced_main(monkeypatch, main)
    before, streams = descriptors(), (sys.stdout, sys.stderr)

    if raised is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            invoke(env=environment(tmp_path), cwd=tmp_path)
    else:
        result = invoke(env=environment(tmp_path), cwd=tmp_path)
        assert result.returncode == 1
        assert result.stderr.startswith("before\nTraceback")
        assert result.stderr.endswith("RuntimeError: boom\n")

    assert descriptors() == before and (sys.stdout, sys.stderr) == streams


def test_an_exit_with_a_text_says_it_and_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replaced_main(monkeypatch, lambda: sys.exit("no hay sitio"))

    result = invoke(env=environment(tmp_path), cwd=tmp_path)

    assert (result.returncode, result.stdout, result.stderr) == (1, "", "no hay sitio\n")


@pytest.mark.parametrize(("given", "seen"), [(3, 3), (259, 3), (-1, 255)])
def test_an_exit_code_is_one_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, given: int, seen: int
) -> None:
    replaced_main(monkeypatch, lambda: sys.exit(given))

    assert invoke(env=environment(tmp_path), cwd=tmp_path).returncode == seen


def test_the_time_zone_of_the_order_applies_only_to_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def offset() -> str:
        return time.strftime("%z", time.localtime(0))

    replaced_main(monkeypatch, lambda: print(offset()))
    before = offset()

    result = invoke(env=environment(tmp_path) | {"TZ": "Etc/GMT-5"}, cwd=tmp_path)

    assert result.stdout == "+0500\n"
    assert offset() == before


def test_an_order_that_hangs_is_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def main() -> None:
        print("started", flush=True)
        try:
            subprocess.run(["sleep", "30"], check=True)
        except Exception:
            pytest.fail("the limit must not be an error that `mcc` can handle")

    replaced_main(monkeypatch, main)
    monkeypatch.setattr(cli, "TIMEOUT", 0.5)
    before = descriptors()

    with pytest.raises(subprocess.TimeoutExpired) as expired:
        invoke(env=environment(tmp_path), cwd=tmp_path)

    assert expired.value.output == "started\n"
    assert descriptors() == before
