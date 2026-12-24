"""E04-REQ-10.9 and the offline render: the HyperFrames adapter and its jail, with stand-in
programs in place of Node, Chrome and HyperFrames. The real ones are in `tests/render/`."""

import json
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

from mcc.shared.api import CommandError, ProcessResult
from mcc.studio.adapters.outbound import renderer as module
from mcc.studio.adapters.outbound.renderer import HyperframesRenderer, run_bounded

# Stands in for `offline-flags.mjs`: run by the "node" of the tests, which is Python.
FLAGS = "import json, sys\nprint(json.dumps(['--proxy-server=' + sys.argv[1]]))\n"
# Stands in for HyperFrames: what it does is read from `behaviour.py` beside it.
HYPERFRAMES = """
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
here = Path(__file__).parent
output = Path(sys.argv[sys.argv.index("-o") + 1])
(here / "seen.json").write_text(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ)}))
(here / "wrapper.sh").write_text(Path(os.environ["HYPERFRAMES_BROWSER_PATH"]).read_text())
exec((here / "behaviour.py").read_text())
"""
DRAWS = """
print('@hf-progress {"pct": 36}', flush=True)
print('@hf-progress {"pct": 36}', flush=True)
print('@hf-progress not json', flush=True)
print('   1 KB · 2.0s video · rendered in 1s', flush=True)
print('   screenshot capture · software gpu', flush=True)
output.write_bytes(b"mp4")
"""


class Programs:
    """`node` is this Python, `chrome` is found, and there is no `unshare`."""

    def __init__(self) -> None:
        self.paths = {
            "node": sys.executable,
            "ffmpeg": "/bin/ffmpeg",
            "ffprobe": "/bin/ffprobe",
            "chromium": "/bin/chrome",
        }

    def find(self, name: str, local: Path | None = None) -> str | None:
        return self.paths.get(name)

    def run(self, command: Sequence[str]) -> ProcessResult:
        said = "ffmpeg version 6.1 built" if "ffmpeg" in command[0] else "v22.0.0\n"
        return ProcessResult(0, "Chromium 1" if "chrome" in command[0] else said)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    studio = tmp_path / "repo" / "studio"
    program = studio / "node_modules" / "hyperframes" / "bin" / "hyperframes.mjs"
    program.parent.mkdir(parents=True)
    program.write_text(HYPERFRAMES)
    (studio / "scripts").mkdir()
    (studio / "scripts" / "offline-flags.mjs").write_text(FLAGS)
    return studio.parent


def behaves(repository: Path, code: str) -> None:
    bin_folder = repository / "studio" / "node_modules" / "hyperframes" / "bin"
    (bin_folder / "behaviour.py").write_text(code)


def draw(
    repository: Path, tmp_path: Path, seconds: float = 60, final: bool = True
) -> tuple[Path, object, list[int]]:
    folder = tmp_path / "work"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "composition").mkdir(parents=True)
    progress: list[int] = []
    renderer = HyperframesRenderer(lambda: repository, Programs(), "")
    output, settings = renderer.render(
        folder, fps=30, final=final, seconds=seconds, progress=progress.append
    )
    return output, settings, progress


def seen(repository: Path) -> dict[str, object]:
    folder = repository / "studio" / "node_modules" / "hyperframes" / "bin"
    found: dict[str, object] = json.loads((folder / "seen.json").read_text())
    return found


@pytest.mark.parametrize(("final", "quality"), [(True, "delivery"), (False, "draft")])
def test_hyperframes_gets_a_list_of_arguments_and_a_small_environment(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, final: bool, quality: str
) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", "secret")
    behaves(repository, DRAWS)

    output, settings, progress = draw(repository, tmp_path, final=final)

    assert output.read_bytes() == b"mp4"
    assert progress == [36]
    assert isinstance(settings, dict)
    assert (settings["quality"], settings["network"]) == (quality, "proxy")
    assert settings["capture"] == "screenshot"
    found = seen(repository)
    argv, env = found["argv"], found["env"]
    assert isinstance(argv, list) and isinstance(env, dict)
    assert argv[0] == "render"
    assert argv[argv.index("-q") + 1] == quality
    assert argv[argv.index("-f") + 1] == "30"
    assert {"--no-best-effort", "--refuse-outside-files"} <= set(argv)
    assert "ELEVENLABS_API_KEY" not in env
    assert env["DO_NOT_TRACK"] == env["HYPERFRAMES_NO_TELEMETRY"] == "1"
    assert env["HOME"] == str(tmp_path / "work" / "home")
    assert env["PRODUCER_HEADLESS_SHELL_PATH"] == env["HYPERFRAMES_BROWSER_PATH"]
    wrapper = (
        repository / "studio" / "node_modules" / "hyperframes" / "bin" / "wrapper.sh"
    ).read_text()
    assert f"--proxy-server={env['HTTPS_PROXY']}" in wrapper
    assert wrapper.startswith("#!/bin/sh\nexec /bin/chrome ")


def test_asking_for_the_network_fails_the_render(repository: Path, tmp_path: Path) -> None:
    behaves(
        repository,
        """
for url in ("http://evil.test/p.png?token=abc", "https://example.com/x"):
    try:
        urllib.request.urlopen(url, timeout=10)
    except OSError:
        pass
output.write_bytes(b"mp4")
""",
    )

    with pytest.raises(CommandError) as error:
        draw(repository, tmp_path)

    assert error.value.code == "RENDER_FAILED"
    asked = error.value.details["asked"]
    assert isinstance(asked, list)
    assert asked == ["http://evil.test/p.png", "example.com:443"]


@pytest.mark.parametrize(
    "code", ["print('boom: the reason'); sys.exit(2)", "pass", "output.write_bytes(b'')"]
)
def test_a_program_that_fails_or_draws_nothing_is_a_failed_render(
    repository: Path, tmp_path: Path, code: str
) -> None:
    behaves(repository, code)

    with pytest.raises(CommandError) as error:
        draw(repository, tmp_path)

    assert error.value.code == "RENDER_FAILED"
    if "boom" in code:
        assert "boom: the reason" in str(error.value.details["log"])


def test_a_program_that_does_not_end_is_stopped_with_all_it_started(
    repository: Path, tmp_path: Path
) -> None:
    mark = tmp_path / "alive"
    behaves(
        repository,
        f"""
subprocess.Popen([sys.executable, "-c",
    "import time; time.sleep(6); open({str(mark)!r}, 'w').close()"])
for _ in range(10000):
    print("x" * 200, flush=True)
time.sleep(60)
""",
    )
    started = time.monotonic()

    with pytest.raises(CommandError) as error:
        draw(repository, tmp_path, seconds=3)

    assert time.monotonic() - started < 30
    assert error.value.code == "RENDER_FAILED"
    assert "3 segundos" in error.value.message
    assert len(str(error.value.details["log"])) <= 1500
    time.sleep(5)
    assert not mark.exists()


def test_a_program_that_cannot_start_is_a_failed_render() -> None:
    with pytest.raises(CommandError) as error:
        run_bounded(["/nonexistent"], {}, 5, lambda percent: None)

    assert error.value.code == "RENDER_FAILED"


def test_the_versions_come_from_the_installed_packages(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, version in (("hyperframes", "9.9.9"), ("gsap", "3.0.0")):
        folder = repository / "studio" / "node_modules" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "package.json").write_text(json.dumps({"version": version}))
    monkeypatch.setattr(module, "differences", lambda studio: ())
    renderer = HyperframesRenderer(lambda: repository, Programs(), "")

    assert renderer.tools() == {
        "hyperframes": "9.9.9",
        "gsap": "3.0.0",
        "node": "22.0.0",
        "chrome": "Chromium 1",
        "ffmpeg": "6.1",
    }


@pytest.mark.parametrize("missing", ["node", "chromium", "ffmpeg", "ffprobe", "packages"])
def test_a_tool_that_is_missing_is_named_before_anything(
    repository: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    programs = Programs()
    programs.paths.pop(missing, None)
    wrong = ("hyperframes",) if missing == "packages" else ()
    monkeypatch.setattr(module, "differences", lambda studio: wrong)

    with pytest.raises(CommandError) as error:
        HyperframesRenderer(lambda: repository, programs, "").tools()

    assert error.value.code == "TOOL_MISSING"
