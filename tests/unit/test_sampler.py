"""The process that samples frames: an argument list, a time limit, a bounded answer and
nothing left in the work folder. Node is replaced by a small program."""

import json
import os
import sys
from pathlib import Path

import pytest

from mcc.shared.api import CommandError
from mcc.shared.wiring import process_runner
from mcc.studio.adapters.outbound import sampler as module
from mcc.studio.adapters.outbound.sampler import NodeSampler

FILES = {"index.html": b"<!--page-->", "assets/f.woff2": b"font"}
REPORT = {
    "timeline": True,
    "font_loaded": True,
    "errors": [{"kind": "page", "message": "boom", "second": None}],
    "remote": [],
    "frames": [{"second": 1.5, "canvas": [10, 20], "uniform": False, "repeatable": True}],
    "size": [300, 577],
}


def fake(tmp_path: Path, body: str) -> NodeSampler:
    """A `node` that runs `body`; a `chromium` that answers its version."""
    (tmp_path / "scripts").mkdir()
    node = tmp_path / "node"
    node.write_text(
        f"#!{sys.executable}\nimport json, os, sys, time\nfrom pathlib import Path\n"
        "args = sys.argv[2:]\n"
        f"Path({str(tmp_path / 'argv.json')!r}).write_text(json.dumps(sys.argv[1:]))\n" + body,
        encoding="utf-8",
    )
    node.chmod(0o755)
    chrome = tmp_path / "chromium"
    chrome.write_text("#!/bin/sh\necho Chromium 1\n", encoding="utf-8")
    chrome.chmod(0o755)

    class Runner:
        def find(self, name: str, local: Path | None = None) -> str | None:
            return str(node) if name == "node" else process_runner().find(name)

        run = process_runner().run

    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return NodeSampler(str(scratch), "uno", lambda: tmp_path, Runner(), str(chrome))


ANSWER = (
    f"Path(args[2]).write_text({json.dumps(json.dumps(REPORT))})\n"
    "Path(args[3]).write_bytes(Path(args[1]).read_bytes())\n"
)


def sample(sampler: NodeSampler) -> object:
    return sampler.sample(FILES, (1.5,), 10, 20, "Bri")


def left(tmp_path: Path) -> list[str]:
    return [p.name for p in (tmp_path / "scratch").rglob("*") if not p.is_dir()]


def test_the_script_gets_paths_as_arguments_and_its_answer_is_read(tmp_path: Path) -> None:
    sampler = fake(tmp_path, ANSWER)

    result = sampler.sample(FILES, (1.5,), 10, 20, "Bri")

    assert result.sheet == b"<!--page-->" and result.size == (300, 577)
    assert result.observation.errors[0].message == "boom"
    script, chrome, page, report, sheet, *rest = json.loads((tmp_path / "argv.json").read_text())
    assert script == str(tmp_path / "studio" / "scripts" / "sample-frames.mjs")
    assert chrome == str(tmp_path / "chromium")
    assert page.startswith(str(tmp_path / "scratch" / "studio" / "uno"))
    assert page.endswith("/index.html") and report != sheet
    assert rest == ["10", "20", "Bri", "1.5", str(module.FRAME_LIMIT)]
    assert left(tmp_path) == []


@pytest.mark.parametrize(
    "body",
    [
        "sys.exit(1)\n",
        "print('nothing written')\n",
        "Path(args[2]).write_text('{')\nPath(args[3]).write_bytes(b'x')\n",
        "Path(args[2]).write_text('[' * 100000)\nPath(args[3]).write_bytes(b'x')\n",
        ANSWER + "Path(args[2]).write_text(' ' * (3 * 1024 * 1024))\n",
        ANSWER.replace("1.5", "9.5"),
    ],
)
def test_an_answer_that_cannot_be_used_is_a_failure_of_the_tool(tmp_path: Path, body: str) -> None:
    with pytest.raises(CommandError) as raised:
        sample(fake(tmp_path, body))

    assert raised.value.code == "SAMPLER_FAILED"
    assert left(tmp_path) == []


def test_a_browser_that_hangs_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "time_limit", lambda frames: 0.5)
    monkeypatch.setattr(module, "GRACE_S", 0.5)
    sampler = fake(
        tmp_path,
        f"Path({str(tmp_path / 'pid')!r}).write_text(str(os.getpid()))\n"
        "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)\n",
    )

    with pytest.raises(CommandError) as raised:
        sample(sampler)

    assert raised.value.code == "SAMPLER_FAILED"
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)
    assert left(tmp_path) == []


def test_without_node_or_chrome_it_says_which_is_missing(tmp_path: Path) -> None:
    sampler = fake(tmp_path, ANSWER)
    (tmp_path / "chromium").unlink()

    with pytest.raises(CommandError) as raised:
        sample(sampler)

    assert raised.value.code == "TOOL_MISSING" and "Chrome" in raised.value.message
