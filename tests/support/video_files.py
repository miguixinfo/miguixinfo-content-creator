"""Small MP4 files made with ffmpeg from nothing: what a renderer would leave."""

import shutil
import subprocess
from fractions import Fraction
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


# Each frame draws its number in black and white stripes, one per bit.
_BITS = 10


def numbered(
    target: Path,
    *,
    frames: int,
    rate: str = "30",
    size: str = "1080x1920",
    sound_from: int = 0,
    fps: int | None = None,
) -> Path:
    """A video whose frames say their number, and a tone that starts with one of them."""
    seconds = float(frames / Fraction(rate if fps is None else fps))
    starts = float(sound_from / Fraction(rate if fps is None else fps))
    stripes = f"if(mod(floor(N/pow(2,floor(X*{_BITS}/W))),2),235,16)"
    width, height = (int(side) for side in size.split("x"))
    chain = (
        f"color=c=gray:size={_BITS * 4}x16:rate={rate if fps is None else fps},format=yuv420p,"
        f"geq=lum='{stripes}':cb=128:cr=128,scale={width}:{height}:flags=neighbor"
    )
    ffmpeg("-f", "lavfi", "-i", chain, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
           "-af", f"volume='gte(t,{starts})':eval=frame", "-frames:v", str(frames),
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-t", f"{seconds:.6f}", "-f", "mp4", str(target))  # fmt: skip
    return target


def numbers(path: Path) -> list[int]:
    """The number that each frame of a `numbered` video says."""
    raw = _raw("-i", str(path), "-vf", f"scale={_BITS}:1:flags=area,format=gray",
               "-fps_mode", "passthrough", "-f", "rawvideo", "-")  # fmt: skip
    return [
        sum(1 << bit for bit in range(_BITS) if raw[start + bit] > 128)
        for start in range(0, len(raw), _BITS)
    ]


def sound_starts(path: Path) -> float:
    """The second in which something is first heard."""
    raw = memoryview(_raw("-i", str(path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
    heard = (n for n, sample in enumerate(raw.cast("h")) if abs(sample) > 600)
    return next(heard) / 48_000


def _raw(*arguments: str) -> bytes:
    executable = shutil.which("ffmpeg")
    assert executable is not None, "ffmpeg is needed by these tests"
    return subprocess.run(
        [executable, "-nostdin", "-v", "error", *arguments],
        check=True,
        timeout=120,
        stdout=subprocess.PIPE,
    ).stdout
