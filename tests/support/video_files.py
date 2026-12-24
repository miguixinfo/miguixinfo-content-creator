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
    audio_seconds: float | None = None,
    picture: bool = True,
) -> Path:
    """A grey picture and a tone; `volume_db` None for no audio at all. The tone of
    `sine` sits near -21 LUFS in mono."""
    seconds = frames / fps
    if audio_seconds is not None:
        # `-frames:v` cuts the sound too: each stream is made on its own and then put together.
        picture_only = make(target.with_suffix(".v.mp4"), frames=frames, size=size, fps=fps,
                            volume_db=None)  # fmt: skip
        sound_only = target.with_suffix(".a.m4a")
        chain = f"volume={volume_db}dB,atrim=duration={audio_seconds}"
        ffmpeg("-f", "lavfi", "-i", tone, "-af", chain,
               "-ac", str(channels), "-c:a", "aac", str(sound_only))  # fmt: skip
        ffmpeg("-i", str(picture_only), "-i", str(sound_only), "-map", "0:v", "-map", "1:a",
               "-c", "copy", "-f", "mp4", str(target))  # fmt: skip
        picture_only.unlink()
        sound_only.unlink()
        return target
    source = ["-f", "lavfi", "-i", f"color=c=gray:size={size}:rate={fps}"]
    sound: list[str] = []
    if volume_db is not None:
        source += ["-f", "lavfi", "-i", tone]
        sound = ["-af", f"volume={volume_db}dB", "-ac", str(channels), "-c:a", "aac",
                 "-t", f"{seconds:.3f}"]  # fmt: skip
    drawn = ["-frames:v", str(frames), "-c:v", "libx264", "-preset", "ultrafast",
             "-pix_fmt", "yuv420p"]  # fmt: skip
    if not picture:
        source, drawn = source[4:], []
    ffmpeg(*source, *drawn, *sound, "-f", "mp4", str(target))
    return target
