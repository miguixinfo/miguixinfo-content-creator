"""E04-REQ-10.9 and the offline render: the HyperFrames adapter and its jail, with stand-in
programs in place of Node, Chrome and HyperFrames. The real ones are in `tests/render/`."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from mcc.shared.api import CommandError, ProcessResult
from mcc.studio.adapters.outbound import jail
from mcc.studio.adapters.outbound import renderer as module
from mcc.studio.adapters.outbound.renderer import HyperframesRenderer, run_bounded

# Stands in for `offline-flags.mjs`: run by the "node" of the tests, which is Python.
FLAGS = (
    "import json, sys\n"
    "print(json.dumps({'flags': ['--proxy-server=' + sys.argv[1]], "
    "'disabled_features': ['OursA', 'OursB'], 'guard': 'guard()'}))\n"
)
PAGE = '<!doctype html>\n<html><head><meta charset="UTF-8"/></head><body></body></html>'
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
    (folder / "composition" / "index.html").write_text(PAGE)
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
    assert wrapper.startswith("#!/bin/sh\n")
    assert wrapper.splitlines()[-1].startswith('exec /bin/chrome "$@" ')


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


def test_the_page_gets_the_watch_before_any_code_of_its_own(
    repository: Path, tmp_path: Path
) -> None:
    behaves(repository, DRAWS)

    draw(repository, tmp_path)

    page = (tmp_path / "work" / "composition" / "index.html").read_text()
    assert page == PAGE.replace("<head>", "<head><script>guard()</script>")


def test_what_a_killed_render_left_in_the_temporary_folder_is_cleaned(
    repository: Path, tmp_path: Path
) -> None:
    behaves(repository, DRAWS)
    prefix = module.temporary_prefix(tmp_path / "work")
    stale = Path(tempfile.mkdtemp(prefix=prefix, dir="/tmp"))
    (stale / "chrome").write_text("x")
    other = Path(tempfile.mkdtemp(prefix=module.temporary_prefix(tmp_path / "other"), dir="/tmp"))
    link = Path("/tmp") / f"{prefix}linklink"
    link.symlink_to(other)
    (other / "mine").write_text("x")
    try:
        draw(repository, tmp_path)

        assert not stale.exists()
        assert link.is_symlink() and (other / "mine").exists()
    finally:
        link.unlink(missing_ok=True)
        shutil.rmtree(other, ignore_errors=True)
        shutil.rmtree(stale, ignore_errors=True)


def ask(proxy: str, request: str) -> bytes:
    host, port = proxy.removeprefix("http://").split(":")
    with socket.create_connection((host, int(port)), timeout=10) as client:
        client.sendall(request.encode())
        said = b""
        while chunk := client.recv(4096):
            said += chunk
    return said


@pytest.fixture
def served() -> Iterator[tuple[int, list[str]]]:
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


def test_the_proxy_lets_through_only_the_server_of_the_composition(
    served: tuple[int, list[str]], tmp_path: Path
) -> None:
    port, seen = served
    ports = tmp_path / "ports"
    sink = jail.Sink(ports)
    url = f"http://127.0.0.1:{port}/index.html"
    # Before the server is known, not even that.
    assert b"403" in ask(sink.url, f"GET {url} HTTP/1.1\r\nHost: x\r\n\r\n")
    sink.asked.clear()
    ports.write_text(f"{port}\n")

    said = ask(sink.url, f"GET {url} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n")
    local = ask(sink.url, f"GET http://localhost:{port}/a HTTP/1.1\r\nHost: x\r\n\r\n")

    assert said.endswith(b"ok") and local.endswith(b"ok")
    assert seen == ["/index.html", "/a"]
    assert sink.asked == []
    for request in (
        "GET http://127.0.0.1:1/x?k=v HTTP/1.1",
        f"GET http://169.254.169.254:{port}/meta HTTP/1.1",
        f"CONNECT 127.0.0.1:{port} HTTP/1.1",
        "GET http://[::1 HTTP/1.1",
    ):
        assert b"403" in ask(sink.url, f"{request}\r\n\r\n")
    assert seen == ["/index.html", "/a"]
    assert sink.asked == [
        "http://127.0.0.1:1/x",
        f"http://169.254.169.254:{port}/meta",
        f"127.0.0.1:{port}",
        "http://[::1",
    ]


@pytest.mark.parametrize("isolated", ["0", "1"])
def test_the_jail_runs_the_command_behind_the_proxy_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated: str
) -> None:
    """In this process, so that coverage sees it; the renderer runs it as a script."""
    raised: list[bool] = []
    monkeypatch.setattr(jail, "loopback_up", lambda: raised.append(True))
    monkeypatch.setattr(jail, "_watch", lambda process: None)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    flags, page, report = tmp_path / "flags.py", tmp_path / "index.html", tmp_path / "report.json"
    flags.write_text(FLAGS)
    page.write_text("<p>no head</p>")
    command = (
        "import os, urllib.request\n"
        "try:\n urllib.request.urlopen('http://evil.test/x', timeout=10)\n"
        "except OSError:\n pass\n"
        "assert '--import=' in os.environ['NODE_OPTIONS']\n"
        "raise SystemExit(3)"
    )
    argv = [str(report), isolated, "/bin/chrome", sys.executable, str(flags), str(page), "--"]

    assert jail.main([*argv, sys.executable, "-c", command]) == 0

    assert json.loads(report.read_text()) == {"exit_code": 3, "asked": ["http://evil.test/x"]}
    assert raised == ([True] if isolated == "1" else [])
    assert page.read_text() == "<script>guard()</script><p>no head</p>"
    assert "--proxy-server=http://127.0.0.1:" in (tmp_path / "chrome").read_text()


@pytest.mark.parametrize(
    ("given", "disabled"),
    [
        ([], "OursA,OursB"),
        (["--disable-features=Theirs,Other", "--mute-audio"], "OursA,OursB,Theirs,Other"),
        (["--disable-features=One", "a b", "--disable-features=Two"], "OursA,OursB,One,Two"),
    ],
)
def test_chrome_gets_our_flags_and_one_list_of_disabled_features(
    tmp_path: Path, given: list[str], disabled: str
) -> None:
    chrome = tmp_path / "the chrome"
    chrome.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    chrome.chmod(0o700)
    wrapper = tmp_path / "wrapper"
    wrapper.write_text(jail._wrapper(str(chrome), ["--ours=a b"], ["OursA", "OursB"]))
    wrapper.chmod(0o700)

    said = subprocess.run(
        [str(wrapper), *given], capture_output=True, text=True, check=True
    ).stdout.splitlines()

    # The last one is the one Chrome takes.
    assert said == [*given, "--ours=a b", f"--disable-features={disabled}"]


def test_the_jail_stops_the_command_when_its_input_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    read, write = os.pipe()
    real = os.read
    monkeypatch.setattr(os, "read", lambda fd, size: real(read if fd == 0 else fd, size))
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
    )
    os.close(write)
    try:
        jail._watch(process)
        assert process.wait(10) != 0
    finally:
        os.close(read)


@pytest.mark.skipif(shutil.which("unshare") is None, reason="needs unshare")
def test_loopback_is_raised_inside_a_namespace() -> None:
    probe = [shutil.which("unshare") or "", *module.UNSHARE, "true"]
    if subprocess.run(probe, capture_output=True, check=False).returncode:
        pytest.skip("this machine gives no network namespace")
    command = (
        "import socket, sys; sys.path.insert(0, sys.argv[1]); import jail; jail.loopback_up();"
        "s = socket.create_server(('127.0.0.1', 0)); socket.create_connection(s.getsockname())"
    )
    subprocess.run(
        [*probe[:-1], sys.executable, "-c", command, str(module.JAIL.parent)], check=True
    )
