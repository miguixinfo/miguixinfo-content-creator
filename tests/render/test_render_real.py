"""E04-REQ-10 and 10.8, and the render with no network: HyperFrames and Chrome of this
machine with ffmpeg. `make render-tests`; neither `make check` nor `make studio` runs them.
A tool that is missing makes them fail."""

import json
import math
import os
import platform
import shutil
import subprocess
import threading
import wave
from array import array
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from mcc.cli import wiring as cli
from mcc.studio.adapters.outbound.renderer import UNSHARE, HyperframesRenderer
from tests.integration import test_compose as compose
from tests.integration import test_project_state as state
from tests.integration import test_video as video
from tests.support import chrome

pytestmark = pytest.mark.render

machine = state.machine
# Read now: the fixtures of the store clear the `MCC_` variables.
CHROME = os.environ.get("MCC_CHROME_PATH", "")
NAMESPACES = (
    platform.system() == "Linux"
    and not subprocess.run(
        ["unshare", *UNSHARE, "true"], capture_output=True, check=False
    ).returncode
)
# Two phrases, about two seconds.
PARAGRAPHS = ["La Luna.", "Se va."]
CALM = b"montar([[0, (u, t) => { cielo(); }]]);\n"
# Asks for something only between two sampled seconds: the sheet does not see it.
SNEAKY = (
    b"montar([[0, (u, t) => { cielo(); if (t > 0.05 && t < 0.15) "
    b"new Image().src = 'http://evil.test/p.png'; }]]);\n"
)
ALWAYS = b"montar([[0, (u, t) => { cielo(); fetch('https://evil.test/x').catch(() => 0); }]]);\n"


@pytest.fixture
def made(machine: state.Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> compose.Studio:
    """The store of the other tests with the real `studio/` and its packages."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("MCC_SCRATCH_DIR", str(scratch))
    monkeypatch.setenv("MCC_CHROME_PATH", CHROME)
    monkeypatch.setattr(cli, "project_root", lambda: chrome.ROOT)
    return compose.Studio(machine, chrome.ROOT, scratch)


def spoken(made: compose.Studio, scenes: bytes) -> tuple[str, Path]:
    """A video whose take can be heard: a tone of the same length as the silent one."""
    video_id, folder = made.video(paragraphs=PARAGRAPHS, scenes=scenes)
    take = folder / "voice" / "take-01.wav"
    with wave.open(str(take)) as silent:
        frames, rate = silent.getnframes(), silent.getframerate()
    tone = array("h", (int(3000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(frames)))
    with wave.open(str(take), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(tone.tobytes())
    return video_id, folder


def reviewed(made: compose.Studio, scenes: bytes = CALM) -> tuple[str, Path]:
    video_id, folder = spoken(made, scenes)
    made.m.ok(*video.move(video_id, "production"))
    order = ("video", "frames", video_id, "--project", "uno")
    sheet = made.m.ok(*order)["data"]["sheet"]
    made.m.ok(*order, "--reviewed-by", "agent", "--sheet", sheet)
    return video_id, folder


def render(video_id: str, *extra: str) -> tuple[str, ...]:
    return ("video", "render", video_id, "--project", "uno", *extra)


def test_a_reviewed_composition_is_rendered_measured_and_waits_for_review(
    made: compose.Studio,
) -> None:
    video_id, folder = reviewed(made)

    found, document = made.m.run(*render(video_id))
    assert found == 0, document["error"]
    data: dict[str, Any] = document["data"]

    assert (data["status"], data["render"]["version"]) == ("review", 1)
    measures = data["measures"]
    assert (measures["width"], measures["height"]) == (1080, 1920)
    assert abs(measures["integrated_lufs"] + 14) <= 1
    assert measures["true_peak_dbtp"] <= -1.0
    record = json.loads((folder / "renders" / "v001.json").read_bytes())
    assert record["tools"]["hyperframes"] == "0.10.59"
    # This machine gives network namespaces: losing them is a failure, not a detail.
    assert record["settings"]["network"] == ("namespace" if NAMESPACES else "proxy")
    codes = [warning["code"] for warning in document["warnings"]]
    assert ("ISOLATION_PROXY_ONLY" in codes) is not NAMESPACES
    assert (folder / "renders" / "v001.mp4").is_file()


def test_a_preview_is_rendered_without_a_sheet(made: compose.Studio) -> None:
    video_id, _ = made.video(paragraphs=PARAGRAPHS, scenes=CALM)

    data = made.m.ok(*render(video_id, "--preview"))["data"]

    assert (data["kind"], data["status"]) == ("preview", "script")
    assert data["measures"]["frames"] > 0


@pytest.mark.parametrize("isolated", [True, False])
def test_a_scene_that_asks_for_the_network_fails_the_render(
    made: compose.Studio, monkeypatch: pytest.MonkeyPatch, isolated: bool
) -> None:
    """With the namespace and, where there is none, with the proxy alone."""
    if not isolated:
        monkeypatch.setattr(HyperframesRenderer, "_isolation", lambda self: [])
    video_id, folder = made.video(paragraphs=PARAGRAPHS, scenes=ALWAYS)

    found, document = made.m.run(*render(video_id, "--preview"))

    assert (found, document["error"]["code"]) == (3, "RENDER_FAILED"), document
    assert document["error"]["details"]["asked"] == ["evil.test:443"]
    assert not (folder / "renders").exists()


def test_a_request_between_the_sampled_seconds_fails_the_final_render(
    made: compose.Studio,
) -> None:
    video_id, folder = reviewed(made, SNEAKY)

    found, document = made.m.run(*render(video_id))

    assert (found, document["error"]["code"]) == (3, "RENDER_FAILED"), document
    assert document["error"]["details"]["asked"] == ["http://evil.test/p.png"]
    assert video.read(folder / "video.json")["renders"] == []


def test_the_flags_are_those_of_every_chrome_pointed_at_the_proxy() -> None:
    node = shutil.which("node")
    assert node, "las pruebas de render necesitan Node"
    said = subprocess.run(
        [node, str(chrome.ROOT / "studio/scripts/offline-flags.mjs"), "http://p:1"],
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout
    found = json.loads(said)
    flags = found["flags"]
    assert "RTCPeerConnection" in found["guard"] and "WebTransport" in found["guard"]

    assert "--proxy-server=http://p:1" in flags
    assert "--webrtc-ip-handling-policy=disable_non_proxied_udp" in flags
    assert any(f.startswith("--host-resolver-rules=MAP * ~NOTFOUND") for f in flags)
    # Loopback and link-local also go to the proxy, which only knows the composition's server.
    assert "--proxy-bypass-list=<-loopback>" in flags
    # What a full Chrome asks for by itself.
    assert {"--disable-background-networking", "--disable-component-update"} <= set(flags)
    assert {"--disable-sync", "--gaia-url=https://127.0.0.1:1"} <= set(flags)
    assert "--translate-ranker-model-url=https://127.0.0.1:1" in flags
    assert found["disabled_features"] == [
        "NetworkTimeServiceQuerying",
        "AimEnabled",
        "PreconnectToSearch",
    ]


def test_where_there_is_no_namespace_the_render_warns(
    made: compose.Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HyperframesRenderer, "_isolation", lambda self: [])
    video_id, folder = made.video(paragraphs=PARAGRAPHS, scenes=CALM)

    found, document = made.m.run(*render(video_id, "--preview"))

    assert found == 0, document["error"]
    assert "ISOLATION_PROXY_ONLY" in [w["code"] for w in document["warnings"]]
    record = json.loads((folder / "renders" / "v001.json").read_bytes())
    assert record["settings"]["network"] == "proxy"


@pytest.fixture
def local_server() -> Iterator[tuple[int, list[str]]]:
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


def scene(code: str) -> bytes:
    return f"montar([[0, (u, t) => {{ cielo(); {code} }}]]);\n".encode()


@pytest.mark.parametrize("isolated", [True, False])
def test_loopback_does_not_reach_a_server_of_the_machine(
    made: compose.Studio,
    monkeypatch: pytest.MonkeyPatch,
    local_server: tuple[int, list[str]],
    isolated: bool,
) -> None:
    if not isolated:
        monkeypatch.setattr(HyperframesRenderer, "_isolation", lambda self: [])
    port, seen = local_server
    url = f"http://127.0.0.1:{port}/secret"
    video_id, _ = made.video(
        paragraphs=PARAGRAPHS, scenes=scene(f"fetch('{url}', {{mode: 'no-cors'}}).catch(() => 0);")
    )

    found, document = made.m.run(*render(video_id, "--preview"))

    assert seen == []
    assert (found, document["error"]["code"]) == (3, "RENDER_FAILED"), document
    assert url in document["error"]["details"]["asked"]


@pytest.mark.parametrize(
    ("code", "asked"),
    [
        ("fetch('http://169.254.169.254/meta').catch(() => 0);", "http://169.254.169.254/meta"),
        ("try { new RTCPeerConnection(); } catch (e) {}", "webrtc:RTCPeerConnection"),
        ("try { new WebTransport('https://evil.test/w'); } catch (e) {}", "https://evil.test/w"),
    ],
)
def test_what_has_its_own_way_out_is_reported(
    made: compose.Studio, monkeypatch: pytest.MonkeyPatch, code: str, asked: str
) -> None:
    monkeypatch.setattr(HyperframesRenderer, "_isolation", lambda self: [])
    video_id, _ = made.video(paragraphs=PARAGRAPHS, scenes=scene(code))

    found, document = made.m.run(*render(video_id, "--preview"))

    assert (found, document["error"]["code"]) == (3, "RENDER_FAILED"), document
    assert any(asked in url for url in document["error"]["details"]["asked"]), document
