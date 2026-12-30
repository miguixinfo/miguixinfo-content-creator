"""The bytes that are uploaded: read once and checked, so that no path is opened again (INV-7.2)."""

import hashlib
import os
import stat
from contextlib import suppress

from mcc.shared.api import RENDER_CHANGED, CommandError


def read_checked(path: str, sha256: str, limit: int) -> bytes:
    """The whole file in memory, only if its hash is that one. `limit` is that of the network."""
    content = None
    with suppress(OSError):
        # A pipe never blocks, and a link put there just now is not followed.
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(handle, "rb") as file:
            if stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                content = file.read(limit + 1)
    if content is None or hashlib.sha256(content).hexdigest() != sha256:
        raise CommandError(
            RENDER_CHANGED,
            "El archivo del render ya no es el aprobado.",
            "Espera a que termine de escribirse, o aprueba la versión que haya.",
        )
    return content
