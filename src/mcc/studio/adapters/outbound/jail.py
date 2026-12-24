"""Runs the renderer with no way out to the network. Standard library only: it is started as
a script, inside a network namespace of its own where the system gives one.

    jail.py <report.json> <isolated 0|1> <chrome> <node> <flags.mjs> -- <command…>

Chrome is started through a wrapper that adds the offline flags, with a proxy of ours that
refuses everything and writes down who was asked for. Inside the namespace nothing but its
own loopback exists, for any process. The command is stopped when the input of this script
closes, so it does not outlive who started it.
"""

import contextlib
import fcntl
import json
import os
import shlex
import signal
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

_SIOCGIFFLAGS = 0x8913
_SIOCSIFFLAGS = 0x8914
_UP = 0x1
_KEPT = 20
_SHOWN = 200
_REFUSAL = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


def loopback_up() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
        request = struct.pack("16sH14x", b"lo", 0)
        flags = struct.unpack("16sH14x", fcntl.ioctl(control, _SIOCGIFFLAGS, request))[1]
        fcntl.ioctl(control, _SIOCSIFFLAGS, struct.pack("16sH14x", b"lo", flags | _UP))


class Sink:
    """A proxy that lets nothing through and remembers what was asked, without its query."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self._lock = threading.Lock()
        self._server = socket.create_server(("127.0.0.1", 0), backlog=64)
        self.url = f"http://127.0.0.1:{self._server.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._refuse, args=(client,), daemon=True).start()

    def _refuse(self, client: socket.socket) -> None:
        with client, contextlib.suppress(OSError):
            client.settimeout(5)
            words = client.recv(4096).split(b"\r\n")[0].split(b" ")
            if len(words) > 1:
                self.note(words[1].decode("latin-1").partition("?")[0][:_SHOWN])
            client.sendall(_REFUSAL)

    def note(self, what: str) -> None:
        with self._lock:
            if len(self.asked) < _KEPT and what not in self.asked:
                self.asked.append(what)


def _stop(process: "subprocess.Popen[bytes]") -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _watch(process: "subprocess.Popen[bytes]") -> None:
    """The input closes when who started this ends, however it ends."""
    while os.read(0, 1024):
        pass
    _stop(process)


def main(argv: list[str]) -> int:
    report, isolated, chrome, node, flags = argv[:5]
    command = argv[argv.index("--") + 1 :]
    if isolated == "1":
        loopback_up()
    sink = Sink()
    said = subprocess.run(
        [node, flags, sink.url], capture_output=True, check=True, timeout=60
    ).stdout
    wrapper = Path(os.environ["TMPDIR"]) / "chrome"
    quoted = " ".join(shlex.quote(flag) for flag in json.loads(said))
    wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(chrome)} "$@" {quoted}\n')
    wrapper.chmod(0o700)
    environment = dict(os.environ) | {
        "HYPERFRAMES_BROWSER_PATH": str(wrapper),
        "PRODUCER_HEADLESS_SHELL_PATH": str(wrapper),
        # For what Node itself would fetch.
        "NODE_USE_ENV_PROXY": "1",
        "HTTP_PROXY": sink.url,
        "HTTPS_PROXY": sink.url,
        "http_proxy": sink.url,
        "https_proxy": sink.url,
        "NO_PROXY": "localhost,127.0.0.1",
        "no_proxy": "localhost,127.0.0.1",
    }
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        env=environment,
        start_new_session=True,
    )
    threading.Thread(target=_watch, args=(process,), daemon=True).start()
    try:
        code = process.wait()
    finally:
        _stop(process)
    Path(report).write_text(json.dumps({"exit_code": code, "asked": sink.asked}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
