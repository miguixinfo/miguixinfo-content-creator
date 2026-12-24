"""E04-REQ-08 and 09 in a real Chrome with the network blocked (`make studio`): the sheet of
a synthetic composition and every failure that the code can see."""

import hashlib
import http.server
import os
import select
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from mcc.studio.adapters.outbound import sampler
from tests.chrome import test_compositions as compositions
from tests.integration import test_compose as compose
from tests.integration import test_script as scripts
from tests.integration import test_video as video
from tests.support import chrome, studio

pytestmark = pytest.mark.chrome

machine = compositions.machine
made = compositions.made
# Five phrases.
PARAGRAPHS = ["Uno, dos y tres.", "La Luna se va.", "Nada, de nada."]
SCENES = b"montar([[0, (u, t) => { g.fillStyle = '#2a4'; g.fillRect(0, 0, 300, 300); }]]);\n"


@pytest.fixture(autouse=True)
def named_chrome(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixtures of the store clear the `MCC_` variables: put the browser back."""
    monkeypatch.setenv("MCC_CHROME_PATH", chrome._tools()[1])


@dataclass
class Video:
    made: compose.Studio
    video_id: str
    folder: Path
    project: str

    def order(self, *extra: str) -> tuple[str, ...]:
        return ("video", "frames", self.video_id, "--project", self.project, *extra)

    def sheet(self, *extra: str) -> dict[str, Any]:
        data: dict[str, Any] = self.made.m.ok(*self.order(*extra))["data"]
        assert not list(self.made.scratch.rglob(".frames.*"))
        return data

    def refused(self) -> list[dict[str, Any]]:
        exit_code, document = self.made.m.run(*self.order())
        assert (exit_code, document["error"]["code"]) == (3, "FRAMES_FAILED"), document
        assert not (self.folder / "qa").exists()
        assert not list(self.made.scratch.rglob(".frames.*"))
        found: list[dict[str, Any]] = document["error"]["details"]["failures"]
        return found

    def failures(self) -> list[tuple[str, float | None]]:
        return [(f["code"], f["second"]) for f in self.refused()]

    def codes(self) -> set[str]:
        return {code for code, _ in self.failures()}


def new(made: compose.Studio, scenes: bytes = SCENES, aspect: str = "9:16") -> Video:
    project = f"p{len(list(made.m.store.glob('projects/*')))}"
    video.project(made.m, project)
    video_id = video.new_video(made.m, "mi-video", project, "--aspect", aspect,
                               "--learning-id", "a", "--variable", "hook")  # fmt: skip
    made.m.ok(*video.move(video_id, "script", project))
    folder = video.manifest(made.m, "mi-video", project).parent
    scripts.write(folder / "script.json", scripts.script(paragraphs=PARAGRAPHS, aspect=aspect))
    (folder / "scenes.js").write_bytes(scenes)
    studio.voice(folder, PARAGRAPHS)
    return Video(made, video_id, folder, project)


def expected_seconds() -> list[float]:
    return [round((p.start_s + 2 * p.end_s) / 3, 3) for p in studio.times(PARAGRAPHS).phrases]


def probe(path: str) -> str:
    """`mjpeg,<width>,<height>` of a JPEG, read from its frame header (no ffprobe in this job)."""
    data = Path(path).read_bytes()
    assert data[:2] == b"\xff\xd8", "not a JPEG"
    at = 2
    while at + 9 < len(data):
        assert data[at] == 0xFF, "broken JPEG"
        marker = data[at + 1]
        length = int.from_bytes(data[at + 2 : at + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(data[at + 5 : at + 7], "big")
            width = int.from_bytes(data[at + 7 : at + 9], "big")
            return f"mjpeg,{width},{height}"
        at += 2 + length
    raise AssertionError("JPEG without a frame header")


# Frames of 300x533 or 480x270 with 44 pixels of label, up to 7 or 4 to a row.
@pytest.mark.parametrize(("aspect", "size"), [("9:16", "1500,577"), ("16:9", "1920,628")])
def test_one_frame_per_phrase_in_one_image_that_comes_out_the_same(
    made: compose.Studio, aspect: str, size: str
) -> None:
    subject = new(made, aspect=aspect)

    first, second = subject.sheet(), subject.sheet()

    assert first["seconds"] == expected_seconds()
    assert (first["sheet"], second["sheet"]) == ("qa/sheet-v001.jpg", "qa/sheet-v002.jpg")
    assert probe(first["path"]) == f"mjpeg,{size}"
    assert first["sheet_sha256"] == second["sheet_sha256"]
    assert hashlib.sha256(Path(first["path"]).read_bytes()).hexdigest() == first["sheet_sha256"]


def test_the_chosen_seconds_are_the_ones_drawn(made: compose.Studio) -> None:
    data = new(made).sheet("--at", "0.5", "--at", "1.5")

    assert (data["seconds"], probe(data["path"])) == ([0.5, 1.5], "mjpeg,600,577")


def test_a_reviewed_sheet_lets_the_video_go_to_render(made: compose.Studio) -> None:
    subject = new(made)
    made.m.ok(*video.move(subject.video_id, "production", subject.project))
    sheet = subject.sheet()["sheet"]
    subject.sheet("--reviewed-by", "agent", "--sheet", sheet)

    made.m.ok(*video.move(subject.video_id, "render", subject.project))


def scene(code: str) -> bytes:
    return f"montar([[0, (u, t) => {{ {code} }}]]);\n".encode()


def test_a_scene_that_throws_says_at_which_second(made: compose.Studio) -> None:
    at = expected_seconds()[1]
    subject = new(made, scene(f"if (t > {at - 0.01} && t < {at + 0.01}) throw Error('roto');"))

    assert subject.failures() == [("PAGE_ERROR", at)]


def test_an_error_written_to_the_console_is_a_failure(made: compose.Studio) -> None:
    assert new(made, scene("console.error('mal')")).codes() == {"CONSOLE_ERROR"}


def test_scenes_that_never_reach_montar_have_no_timeline(made: compose.Studio) -> None:
    assert new(made, b"nada();\n").codes() == {"NO_TIMELINE", "PAGE_ERROR"}


def test_a_typeface_that_does_not_load_is_a_failure(made: compose.Studio) -> None:
    subject = new(made)
    font = made.m.folder(subject.project) / "library" / "assets" / "f.woff2"
    font.parent.mkdir(parents=True, exist_ok=True)
    font.write_bytes(b"not a typeface")

    assert "FONT_NOT_LOADED" in subject.codes()


def test_a_frame_of_one_colour_is_empty(made: compose.Studio) -> None:
    black = "g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.fillText = g.strokeText = () => {};"

    failures = new(made, scene(black)).failures()

    assert failures == [("EMPTY_FRAME", at) for at in expected_seconds()]


def test_a_canvas_of_another_size_is_a_failure(made: compose.Studio) -> None:
    assert new(made, scene("if (C.width !== 1000) C.width = 1000;")).codes() == {"FRAME_SIZE"}


@pytest.mark.parametrize(
    "code",
    [
        "g.fillStyle = `hsl(${Math.random() * 360},90%,50%)`; g.fillRect(0, 0, 500, 500);",
        "g.fillStyle = '#fff'; g.fillRect(window.n = (window.n || 0) + 7, 0, 50, 50);",
    ],
)
def test_a_second_that_gives_two_images_is_refused(made: compose.Studio, code: str) -> None:
    assert new(made, scene(code)).codes() == {"NOT_REPEATABLE"}


@pytest.fixture
def server() -> Iterator[tuple[str, list[str]]]:
    """A server of this machine that notes what reaches it."""
    received: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            received.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"127.0.0.1:{httpd.server_port}", received
        finally:
            httpd.shutdown()


def test_nothing_the_composition_asks_leaves_it(
    made: compose.Studio, server: tuple[str, list[str]]
) -> None:
    host, received = server
    scenes = (
        f"new Image().src = 'http://{host}/image';\n"
        f"fetch('http://{host}/fetch').catch(() => {{}});\n"
        f"new WebSocket('ws://{host}/socket');\n"
    ).encode()

    failures = new(made, scenes + SCENES).refused()

    asked = {f["message"] for f in failures if f["code"] == "NETWORK_REQUEST"}
    assert asked == {f"http://{host}/image", f"http://{host}/fetch", f"ws://{host}/socket"}
    assert received == []


def test_what_is_not_seen_by_the_page_does_not_leave_either(
    made: compose.Studio, server: tuple[str, list[str]]
) -> None:
    """A worker asks outside the sight of the page: only the flags of the browser stop it."""
    host, received = server
    worker = f"fetch('http://{host}/worker').catch(() => {{}})"
    scenes = f'new Worker(URL.createObjectURL(new Blob(["{worker}"])));\n'.encode() + SCENES
    subject = new(made, scenes)

    made.m.run(*subject.order())

    assert received == []


def test_a_file_outside_the_composition_is_not_read(made: compose.Studio, tmp_path: Path) -> None:
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"x")
    scenes = f"new Image().src = '{outside.as_uri()}';\n".encode() + SCENES

    assert "NETWORK_REQUEST" in new(made, scenes).codes()


@dataclass
class Sinks:
    """A TCP and a UDP socket of this machine that note whatever reaches them."""

    tcp: int
    udp: int
    received: list[str]


@pytest.fixture
def sinks() -> Iterator[Sinks]:
    received: list[str] = []
    stop = threading.Event()
    with socket.socket() as tcp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        tcp.bind(("127.0.0.1", 0))
        tcp.listen(16)
        udp.bind(("127.0.0.1", 0))

        def watch() -> None:
            while not stop.is_set():
                for ready in select.select([tcp, udp], [], [], 0.05)[0]:
                    if ready is tcp:
                        tcp.accept()[0].close()
                        received.append("tcp")
                    else:
                        udp.recv(2048)
                        received.append("udp")

        thread = threading.Thread(target=watch, daemon=True)
        thread.start()
        try:
            yield Sinks(tcp.getsockname()[1], udp.getsockname()[1], received)
        finally:
            time.sleep(0.2)
            stop.set()
            thread.join(5)


RTC = (
    "const c = new {name}({{iceServers: [{{urls: 'stun:127.0.0.1:{udp}'}}]}});"
    "c.createDataChannel('x'); c.createOffer().then((o) => c.setLocalDescription(o));"
)
# What a scene writes and what the order has to name.
ESCAPES = {
    "webrtc": (RTC.replace("{name}", "RTCPeerConnection"), "webrtc:RTCPeerConnection"),
    "webkit-webrtc": (
        RTC.replace("{name}", "webkitRTCPeerConnection"),
        "webrtc:webkitRTCPeerConnection",
    ),
    "webrtc-caught": (
        f"try {{{{ {RTC.replace('{name}', 'RTCPeerConnection')} }}}} catch {{{{}}}}",
        "webrtc:RTCPeerConnection",
    ),
    "webrtc-in-a-frame": (
        "const f = document.body.appendChild(document.createElement('iframe'));"
        + RTC.replace("{name}", "f.contentWindow.RTCPeerConnection"),
        "webrtc:RTCPeerConnection",
    ),
    "webtransport": (
        "new WebTransport('https://127.0.0.1:{udp}/t').ready.catch(() => {{}});",
        "https://127.0.0.1:{udp}/t",
    ),
    "beacon": (
        "navigator.sendBeacon('http://127.0.0.1:{tcp}/b', 'x');",
        "http://127.0.0.1:{tcp}/b",
    ),
    "event-source": ("new EventSource('http://127.0.0.1:{tcp}/e');", "http://127.0.0.1:{tcp}/e"),
    "window-open": ("window.open('http://127.0.0.1:{tcp}/w');", "http://127.0.0.1:{tcp}/w"),
    "blank-link": (
        "const a = document.body.appendChild(document.createElement('a'));"
        "a.target = '_blank'; a.href = 'http://127.0.0.1:{tcp}/l'; a.click();",
        "http://127.0.0.1:{tcp}/l",
    ),
    "navigation": ("location.href = 'http://127.0.0.1:{tcp}/n';", "http://127.0.0.1:{tcp}/n"),
    "ping": (
        "const a = document.body.appendChild(document.createElement('a'));"
        "a.href = '#'; a.ping = 'http://127.0.0.1:{tcp}/p'; a.click();",
        "http://127.0.0.1:{tcp}/p",
    ),
    "preconnect": (
        "for (const rel of ['preconnect', 'dns-prefetch']) {{"
        "const l = document.createElement('link'); l.rel = rel;"
        "l.href = 'http://127.0.0.1:{tcp}'; document.head.appendChild(l); }}",
        None,
    ),
    "service-worker": (
        "navigator.serviceWorker.register('http://127.0.0.1:{tcp}/s.js').catch(() => {{}});",
        None,
    ),
}


@pytest.mark.parametrize("escape", ESCAPES)
def test_no_way_out_reaches_the_machine(made: compose.Studio, sinks: Sinks, escape: str) -> None:
    code, named = ESCAPES[escape]
    ports = {"tcp": sinks.tcp, "udp": sinks.udp}
    subject = new(made, f"{code.format(**ports)}\n".encode() + SCENES)

    exit_code, document = made.m.run(*subject.order())
    time.sleep(0.5)

    assert sinks.received == []
    if named is not None:
        assert (exit_code, document["error"]["code"]) == (3, "FRAMES_FAILED"), document
        failures = document["error"]["details"]["failures"]
        asked = {f["message"] for f in failures if f["code"] == "NETWORK_REQUEST"}
        assert named.format(**ports) in asked, failures


@pytest.mark.parametrize("kind", ["webtransport", "websocket"])
def test_a_worker_does_not_reach_the_machine_either(
    made: compose.Studio, sinks: Sinks, kind: str
) -> None:
    code = {
        "webtransport": f"new WebTransport('https://127.0.0.1:{sinks.udp}/t')",
        "websocket": f"new WebSocket('ws://127.0.0.1:{sinks.tcp}/s')",
    }[kind]
    scenes = f'new Worker(URL.createObjectURL(new Blob(["{code}"])));\n'.encode() + SCENES
    subject = new(made, scenes)

    made.m.run(*subject.order())
    time.sleep(0.5)

    assert sinks.received == []


def test_the_flags_alone_keep_webrtc_in_the_machine(sinks: Sinks) -> None:
    """Without the watch inside the page: what the flags of every launch stop by themselves."""
    node, browser = chrome._tools()
    offline = chrome.ROOT / "studio" / "scripts" / "offline.mjs"
    script = f"""
      import puppeteer from "puppeteer-core";
      import {{ OFFLINE_ARGS }} from "{offline.as_uri()}";
      const browser = await puppeteer.launch(
        {{ executablePath: "{browser}", headless: true, args: OFFLINE_ARGS }});
      const page = await browser.newPage();
      await page.evaluate(async () => {{ {RTC.format(name="RTCPeerConnection", udp=sinks.udp)}
        await new Promise((done) => setTimeout(done, 2000)); }});
      await browser.close();
    """
    with tempfile.TemporaryDirectory(dir="/tmp") as short:
        subprocess.run(
            [node, "--input-type=module"],
            input=script,
            cwd=chrome.ROOT / "studio",
            env=os.environ | {"TMPDIR": short},
            text=True,
            check=True,
            timeout=60,
        )

    assert sinks.received == []


def test_a_page_that_keeps_what_it_chose_at_load_is_not_repeatable(made: compose.Studio) -> None:
    """Only a second page shows it: in the same one the two passes agree."""
    code = "window.tint ??= Math.random() * 360; g.fillStyle = `hsl(${window.tint},90%,50%)`;"

    assert new(made, scene(code + "g.fillRect(0, 0, 500, 500);")).codes() == {"NOT_REPEATABLE"}


NOISE = (
    "const d = g.createImageData(C.width, C.height), a = new Uint32Array(d.data.buffer);"
    "let s = Math.floor(t * 1000) + 1;"
    "for (let i = 0; i < a.length; i++) { s ^= s << 13; s ^= s >>> 17; s ^= s << 5;"
    "a[i] = s | 0xff000000; } g.putImageData(d, 0, 0);"
)


def test_many_heavy_frames_make_a_sheet(made: compose.Studio) -> None:
    subject = new(made, scene(NOISE))
    at = [arg for n in range(24) for arg in ("--at", f"{n / 10}")]

    assert len(subject.sheet(*at)["seconds"]) == 24


def test_a_frame_over_the_bound_is_said(
    made: compose.Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sampler, "FRAME_LIMIT", 1000)

    exit_code, document = made.m.run(*new(made).order())

    assert (exit_code, document["error"]["code"]) == (7, "SAMPLER_FAILED"), document
    assert "más que el límite de 1000" in document["error"]["message"]
