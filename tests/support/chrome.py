"""Compositions read in a real Chrome by `studio/tests/probe.mjs`.

Without Node, Chrome or the packages of the studio these fail, they do not skip: a skip
would hide a gate.
"""

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from mcc.shared.api import InstallHint
from mcc.shared.wiring import process_runner
from mcc.studio.application.health import CHROME_VARIABLE, NodeCheck, find_chrome

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "studio" / "tests" / "probe.mjs"
# Read now: the fixtures of the store clear the `MCC_` variables.
_NAMED = os.environ.get(CHROME_VARIABLE, "")


@dataclass(frozen=True)
class Seen:
    """What one page showed: its size, its errors and the subtitle words of each second."""

    page: dict[str, Any]

    @property
    def frames(self) -> list[list[tuple[str, str]]]:
        return [[(w["text"], w["color"]) for w in frame] for frame in self.page["frames"]]


@cache
def _tools() -> tuple[str, str]:
    runner = process_runner()
    node = NodeCheck(InstallHint("", ""), runner).probe()
    assert node.ok, f"las pruebas en Chrome necesitan Node: {node.detail}"
    chrome = find_chrome(runner, _NAMED)
    assert chrome, f"las pruebas en Chrome necesitan Chrome: define {CHROME_VARIABLE}"
    executable = runner.find("node")
    assert executable
    return executable, chrome[0]


def read(*pages: tuple[Path, list[float]]) -> list[Seen]:
    """Each composition folder at those seconds, in one browser."""
    node, chrome = _tools()
    request = {
        "chrome": chrome,
        "pages": [{"path": str(folder / "index.html"), "times": times} for folder, times in pages],
    }
    # Chrome puts a socket in its temporary folder, and that of a test is too long a path.
    with tempfile.TemporaryDirectory(dir="/tmp") as short:
        done = subprocess.run(
            [node, str(PROBE)],
            input=json.dumps(request),
            env=os.environ | {"TMPDIR": short},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
    assert done.returncode == 0, done.stderr
    return [Seen(page) for page in json.loads(done.stdout)["pages"]]
