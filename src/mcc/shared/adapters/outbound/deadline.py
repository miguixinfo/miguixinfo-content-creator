"""The limit of a whole HTTP exchange, shared by the adapters that send paid requests."""

import contextlib
import socket
import threading
import time
from typing import Any


class SocketDeadline:
    """Shuts the socket down when the time is up, so that no wait of `httpx` outlasts it.

    Its own timeouts are per read: headers that drip in never reach them.
    """

    def __init__(self, seconds: float) -> None:
        self.ends = time.monotonic() + seconds
        self._socket: socket.socket | None = None
        self._lock = threading.Lock()
        self._timer = threading.Timer(max(seconds, 0.0), self._cut)
        self._timer.daemon = True

    def __enter__(self) -> "SocketDeadline":
        self._timer.start()
        return self

    def __exit__(self, *error: object) -> None:
        self._timer.cancel()

    def trace(self, event: str, info: dict[str, Any]) -> None:
        """What `httpx` tells of the connection: its socket is kept."""
        if event.endswith(("connect_tcp.complete", "start_tls.complete")):
            with self._lock:
                self._socket = info["return_value"].get_extra_info("socket")
            if time.monotonic() >= self.ends:
                self._cut()

    def _cut(self) -> None:
        with self._lock:
            if self._socket is None:
                return
            # The plain call: that of a TLS socket also drops its state under a reader.
            with contextlib.suppress(OSError):
                socket.socket.shutdown(self._socket, socket.SHUT_RDWR)
