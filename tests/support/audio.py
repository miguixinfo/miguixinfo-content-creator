"""Audio made on the spot with ffmpeg: no media file is kept in the repository.

Without ffmpeg these fail, they do not skip: a skip would hide a gate.
"""

import shutil
import subprocess
from functools import cache


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    assert found, "falta ffmpeg: `sudo apt-get install -y ffmpeg` (`brew install ffmpeg`)"
    return found


@cache
def tone(
    seconds: float = 3.0, volume_db: float = -20.0, form: str = "mp3", hertz: int = 220
) -> bytes:
    """A mono sine at 44,100 Hz, as the provider sends its voices."""
    done = subprocess.run(
        [
            *(ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi"),
            *("-i", f"sine=frequency={hertz}:sample_rate=44100:duration={seconds}"),
            *("-af", f"volume={volume_db}dB", "-f", form, "pipe:1"),
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    return done.stdout
