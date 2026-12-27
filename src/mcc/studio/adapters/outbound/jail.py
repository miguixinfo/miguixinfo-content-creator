"""Runs the renderer with no way out to the network. Standard library only: it is started as
a script, inside a network namespace of its own where the system gives one.

    jail.py <report> <isolated 0|1> <chrome> <node> <flags.mjs> <page.html> -- <command…>

Chrome is started through a wrapper that adds the offline flags, with a proxy of ours that
writes down who was asked for and refuses everything but the server of the composition:
loopback and link-local go through it too. The page gets the watch that reports what has its
own way out. Inside the namespace nothing but its own loopback exists, for any process. The
command is stopped when the input of this script closes, so it does not outlive who started
it.
"""

import contextlib
import fcntl
import json
import os
import re
import select
import shlex
import signal
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import unquote, urlsplit

_SIOCGIFFLAGS = 0x8913
_SIOCSIFFLAGS = 0x8914
_UP = 0x1
_KEPT = 20
_SHOWN = 200
_HEAD = 64 * 1024
_IDLE_S = 60
# What the watch of the page asks for when a scene tries what it cannot: see `offline.mjs`.
_TRIED = "http://mcc-blocked.invalid/"
_LOCAL = ("127.0.0.1", "localhost")
# Beside the flags: notes the ports the renderer serves from.
_PORTS = "offline-ports.mjs"
_REFUSAL = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


def loopback_up() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
        request = struct.pack("16sH14x", b"lo", 0)
        flags = struct.unpack("16sH14x", fcntl.ioctl(control, _SIOCGIFFLAGS, request))[1]
        fcntl.ioctl(control, _SIOCSIFFLAGS, struct.pack("16sH14x", b"lo", flags | _UP))


class Sink:
    """A proxy that lets through only the server of the composition, on the loopback ports
    listed in `ports`, and remembers what else was asked, without its query."""

    def __init__(self, ports: Path) -> None:
        self.asked: list[str] = []
        self._ports = ports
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
            threading.Thread(target=self._answer, args=(client,), daemon=True).start()

    def _answer(self, client: socket.socket) -> None:
        with client, contextlib.suppress(OSError):
            client.settimeout(5)
            said = b""
            while b"\r\n\r\n" not in said and len(said) < _HEAD:
                chunk = client.recv(4096)
                if not chunk:
                    break
                said += chunk
            head, _, rest = said.partition(b"\r\n\r\n")
            lines = head.split(b"\r\n")
            words = lines[0].split(b" ")
            if len(words) < 2:
                return
            target = words[1].decode("latin-1").partition("?")[0]
            port = None if words[0] == b"CONNECT" else self._own(target)
            if port is not None:
                _relay(client, port, words, lines[1:], rest)
                return
            if target.startswith(_TRIED):
                target = unquote(target.removeprefix(_TRIED)).partition("?")[0]
            self.note(target[:_SHOWN])
            client.sendall(_REFUSAL)

    def _own(self, target: str) -> int | None:
        """The port of the target if it is the server of the composition."""
        try:
            url = urlsplit(target)
            if url.scheme != "http" or url.hostname not in _LOCAL:
                return None
            listed = self._ports.read_text().split()
            return url.port if str(url.port) in listed else None
        except (ValueError, OSError):
            return None

    def note(self, what: str) -> None:
        with self._lock:
            if len(self.asked) < _KEPT and what not in self.asked:
                self.asked.append(what)


def _relay(
    client: socket.socket, port: int, words: list[bytes], headers: list[bytes], rest: bytes
) -> None:
    """One request to the server of the composition: the connection closes after it, so the
    next one is looked at again."""
    path = b"/" + words[1].split(b"/", 3)[-1] if words[1].count(b"/") > 2 else b"/"
    kept = [
        line
        for line in headers
        if not line.lower().startswith((b"connection:", b"proxy-connection:"))
    ]
    head = b"\r\n".join(
        [b" ".join([words[0], path, *words[2:]]), *kept, b"Connection: close", b"", rest]
    )
    with socket.create_connection(("127.0.0.1", port), timeout=_IDLE_S) as server:
        server.sendall(head)
        other = {client: server, server: client}
        client.settimeout(_IDLE_S)
        while ready := select.select(list(other), [], [], _IDLE_S)[0]:
            for source in ready:
                chunk = source.recv(65536)
                if not chunk:
                    return
                other[source].sendall(chunk)


def _watched(page: Path, guard: str) -> None:
    """Puts the watch before any code of the page."""
    content = page.read_text("utf-8")
    head = re.search(r"<head[^>]*>", content)
    at = head.end() if head else 0
    page.write_text(f"{content[:at]}<script>{guard}</script>{content[at:]}", "utf-8")


def _wrapper(chrome: str, flags: list[str], disabled: list[str]) -> str:
    """The script that starts Chrome with our flags. Chrome takes only the last
    `--disable-features`, so ours carries also what the renderer asked to disable."""
    quoted = " ".join(shlex.quote(flag) for flag in flags)
    return (
        "#!/bin/sh\n"
        f"off={shlex.quote(','.join(disabled))}\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in --disable-features=*) off="$off,${arg#*=}" ;; esac\n'
        "done\n"
        f'exec {shlex.quote(chrome)} "$@" {quoted} "--disable-features=$off"\n'
    )


def _stop(process: "subprocess.Popen[bytes]") -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _watch(process: "subprocess.Popen[bytes]") -> None:
    """The input closes when who started this ends, however it ends."""
    while os.read(0, 1024):
        pass
    _stop(process)


def main(argv: list[str]) -> int:
    report, isolated, chrome, node, flags, page = argv[:6]
    command = argv[argv.index("--") + 1 :]
    if isolated == "1":
        loopback_up()
    temporary = Path(os.environ["TMPDIR"])
    ports = temporary / "ports"
    sink = Sink(ports)
    said = json.loads(
        subprocess.run([node, flags, sink.url], capture_output=True, check=True, timeout=60).stdout
    )
    _watched(Path(page), said["guard"])
    wrapper = temporary / "chrome"
    wrapper.write_text(_wrapper(chrome, said["flags"], said["disabled_features"]))
    wrapper.chmod(0o700)
    environment = dict(os.environ) | {
        "HYPERFRAMES_BROWSER_PATH": str(wrapper),
        "PRODUCER_HEADLESS_SHELL_PATH": str(wrapper),
        # So that the proxy knows which server is that of the composition.
        "NODE_OPTIONS": f"--import={Path(flags).with_name(_PORTS).absolute().as_uri()}",
        "MCC_LISTEN_PORTS": str(ports),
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
