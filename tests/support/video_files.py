"""Small MP4 files made with ffmpeg from nothing: what a renderer would leave."""

import shutil
import subprocess
from pathlib import Path


def ffmpeg(*arguments: str) -> None:
    executable = shutil.which("ffmpeg")
    assert executable is not None, "ffmpeg is needed by these tests"
    subprocess.run(
        [executable, "-nostdin", "-v", "error", "-y", *arguments], check=True, timeout=120
    )


def make(
    target: Path,
    *,
    frames: int = 30,
    size: str = "1080x1920",
    fps: int = 30,
    channels: int = 1,
    volume_db: float | None = 0.0,
    tone: str = "sine=frequency=440:sample_rate=48000",
) -> Path:
    """A grey picture and a tone; `volume_db` None for no audio at all. The tone of
    `sine` sits near -21 LUFS in mono."""
    seconds = frames / fps
    source = ["-f", "lavfi", "-i", f"color=c=gray:size={size}:rate={fps}"]
    sound: list[str] = []
    if volume_db is not None:
        source += ["-f", "lavfi", "-i", tone]
        sound = ["-af", f"volume={volume_db}dB", "-ac", str(channels), "-c:a", "aac",
                 "-t", f"{seconds:.3f}"]  # fmt: skip
    ffmpeg(
        *source, "-frames:v", str(frames), "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", *sound, "-f", "mp4", str(target),
    )  # fmt: skip
    return target
