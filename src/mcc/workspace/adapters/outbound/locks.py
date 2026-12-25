"""Locks in `MCC_STATE_DIR`, never in the store: they mean nothing to another machine."""

import fcntl
import hashlib
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcc.shared.api import WORK_DIR_NOT_USABLE, WRITE_LOCKED, CommandError

# A write takes milliseconds; more than this means that something is stuck.
TIMEOUT_SECONDS = 10.0
POLL_SECONDS = 0.02


def lock_file(state_dir: Path, key: str) -> Path:
    return state_dir / "locks" / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.lock"


class FileLocks:
    """`flock` on a file that stays; the system releases it when its process ends."""

    def __init__(self, state_dir: str, timeout: float = TIMEOUT_SECONDS) -> None:
        self._state_dir = Path(state_dir)
        self._timeout = timeout

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        with self.hold_open(key):
            yield

    @contextmanager
    def hold_open(self, key: str) -> Iterator[int]:
        """As `hold`, giving the file of the lock: a process that inherits it keeps the lock."""
        path = lock_file(self._state_dir, key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = path.open("a")
        except OSError as error:
            raise _unusable(self._state_dir) from error
        with handle:
            deadline = time.monotonic() + self._timeout
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as error:
                    if time.monotonic() >= deadline:
                        raise _locked() from error
                    time.sleep(POLL_SECONDS)
                except OSError as error:
                    raise _unusable(self._state_dir) from error
            # Closing it releases the lock, once no process that inherited it has it open.
            yield handle.fileno()


def _locked() -> CommandError:
    return CommandError(
        WRITE_LOCKED,
        "Otra orden de esta máquina está escribiendo y no ha terminado a tiempo.",
        "Espera a que termine y repite la orden.",
        retryable=True,
    )


def _unusable(state_dir: Path) -> CommandError:
    return CommandError(
        WORK_DIR_NOT_USABLE,
        f"No se pueden crear bloqueos en MCC_STATE_DIR: «{state_dir}».",
        "Corrige MCC_STATE_DIR o los permisos de la carpeta.",
        details={"variable": "MCC_STATE_DIR", "path": str(state_dir)},
    )
