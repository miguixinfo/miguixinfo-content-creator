"""ffmpeg and ffprobe over one local file.

Only the `file` protocol and only an MP4: whatever the file says inside, nothing else is
opened. Argument lists, a time limit, a minimal environment and bounded answers.
"""

import json
import os
import re
import selectors
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Final

from mcc.media.adapters.outbound.ffmpeg import TIMEOUT_S, parse_loudness
from mcc.media.domain.audio import Loudness
from mcc.media.domain.clip import ClipFacts, read_clip
from mcc.media.domain.completeness import completeness
from mcc.media.domain.video import AudioStream, Probe, VideoStream
from mcc.shared.api import TOOL_MISSING, CommandError

_ANSWER_LIMIT: Final = 1024 * 1024
_CHUNK: Final = 64 * 1024
# To read the headers of one clip, even from a slow disk; `TIMEOUT_S` is for what decodes.
INSPECT_TIMEOUT_S: float = 30.0
_INPUT: Final = ("-protocol_whitelist", "file", "-f", "mov")
_ENTRIES: Final = (
    "format=duration:"
    "stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,avg_frame_rate,"
    "nb_read_packets,channels,sample_rate,duration,sample_aspect_ratio:"
    "stream_side_data=rotation:stream_tags=rotate"
)
# A clip of a camera is told by its content, never by its name. No list or playlist is among
# these, so that ffprobe opens nothing but what it is given.
_CAMERA_INPUT: Final = (
    "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm,avi,mpegts",
)  # fmt: skip
# As HyperFrames draws a final render, so that a trimmed one looks the same (story 4.8).
_PICTURE: Final = (
    "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-bf", "0", "-profile:v", "high",
    "-pix_fmt", "yuv420p",
)  # fmt: skip
SOUND_RATE: Final = 48_000
_FRAME: Final = re.compile(rb"^frame=\s*([0-9]+)\n", re.M)
_BITEXACT: Final = ("-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact")


class VideoUnreadable(Exception):
    """A file that cannot be probed, measured or rewritten. Never what ffmpeg said."""


class VideoTimeout(VideoUnreadable):
    """The tool did not end in time."""


class FileTools:
    def probe(self, path: str) -> Probe:
        said = self._run(
            "ffprobe",
            ["-v", "error", *_INPUT, "-count_packets", "-show_entries", _ENTRIES,
             "-of", "json", f"file:{path}"],
        )[0]  # fmt: skip
        try:
            found = json.loads(said)
            streams: list[dict[str, Any]] = found["streams"]
            videos = [s for s in streams if s["codec_type"] == "video"]
            audios = [s for s in streams if s["codec_type"] == "audio"]
            return Probe(
                _video(videos[0]) if videos else None,
                _audio(audios[0]) if audios else None,
                len(videos),
                len(audios),
                Path(path).stat().st_size,
                _seconds(found["format"]),
                _seconds(videos[0]) if videos else None,
                _seconds(audios[0]) if audios else None,
            )
        except (ValueError, KeyError, TypeError, OSError) as error:
            raise VideoUnreadable("no se entiende lo que dice ffprobe") from error

    def inspect(self, descriptor: int) -> ClipFacts:
        """The headers of a file already open: it is not opened again by its name, and it
        is not read whole, as a clip may be of many gigabytes."""
        said = self._run(
            "ffprobe",
            ["-v", "error", *_CAMERA_INPUT, "-show_format", "-show_streams", "-of", "json",
             f"file:/dev/fd/{descriptor}"],
            pass_fds=(descriptor,),
            timeout_s=INSPECT_TIMEOUT_S,
        )[0]  # fmt: skip

        def read(offset: int, length: int) -> bytes:
            return os.pread(descriptor, length, offset)

        try:
            found = json.loads(said)
            facts = read_clip(found)
            form = str(found["format"].get("format_name", ""))
            return replace(
                facts, completeness=completeness(form, read, os.fstat(descriptor).st_size)
            )
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
            raise VideoUnreadable("no se entiende lo que dice ffprobe") from error

    def file_loudness(self, path: str) -> Loudness:
        said = self._run(
            "ffmpeg",
            ["-nostdin", "-hide_banner", "-nostats", *_INPUT, "-i", f"file:{path}",
             "-map", "0:a:0", "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
        )[1]  # fmt: skip
        found = parse_loudness(said.decode("utf-8", "replace"))
        if found is None:
            raise VideoUnreadable("ffmpeg no ha medido el volumen")
        return found

    def remaster(self, source: str, target: str, gain_db: float, ceiling_db: float) -> None:
        limit = 10 ** (ceiling_db / 20)
        # Limited at four times the rate, so that the peaks between samples are held too.
        chain = (
            f"aresample=192000,volume={gain_db:.2f}dB,"
            f"alimiter=limit={limit:.5f}:level=0:latency=1,aresample=48000"
        )
        self._run(
            "ffmpeg",
            ["-nostdin", "-hide_banner", "-v", "error", "-y", *_INPUT, "-i", f"file:{source}",
             "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", chain, "-c:a", "aac",
             "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1", *_BITEXACT,
             "-movflags", "+faststart", "-f", "mp4", f"file:{target}"],
        )  # fmt: skip

    def cut(
        self,
        source: str,
        target: str,
        rate: Fraction,
        first: int,
        last: int,
        heard: Callable[[int], None],
    ) -> None:
        """The frames from `first` up to `last`, which is not in, with their sound, as a final
        render is encoded. The sound is kept whole for `remaster`, which encodes it once, and
        is filled with silence to the end of the picture. `heard` is told of each percent."""
        start, end = (round(frame * SOUND_RATE / rate) for frame in (first, last))
        picture = f"trim=start_frame={first}:end_frame={last},setpts=PTS-STARTPTS"
        sound = (
            f"aresample={SOUND_RATE},apad,atrim=start_sample={start}:end_sample={end},"
            "asetpts=PTS-STARTPTS"
        )
        said = bytearray()
        told = -1

        def progress(chunk: bytes) -> None:
            nonlocal told
            said.extend(chunk)
            done = _FRAME.findall(said)
            del said[: said.rfind(b"\n") + 1]
            percent = min(100, 100 * int(done[-1]) // (last - first)) if done else -1
            if percent > told:
                told = percent
                heard(percent)

        self._run(
            "ffmpeg",
            ["-nostdin", "-hide_banner", "-v", "error", "-nostats", "-progress", "pipe:1", "-y",
             *_INPUT, "-i", f"file:{source}", "-map", "0:v:0", "-map", "0:a:0", "-vf", picture,
             "-af", sound, "-r", f"{rate.numerator}/{rate.denominator}", *_PICTURE,
             "-c:a", "alac", "-map_metadata", "-1", *_BITEXACT,
             "-f", "mp4", f"file:{target}"],
            # Far over what a slow computer takes; what goes before the part is read too.
            timeout_s=TIMEOUT_S + 30.0 * float(last / rate),
            heard=progress,
        )  # fmt: skip

    def version(self) -> str:
        """That of ffmpeg."""
        said = self._run("ffmpeg", ["-version"])[0].decode("utf-8", "replace").split()
        return said[2] if len(said) > 2 else "desconocida"

    def _run(
        self,
        tool: str,
        arguments: list[str],
        pass_fds: tuple[int, ...] = (),
        timeout_s: float = TIMEOUT_S,
        heard: Callable[[bytes], None] | None = None,
    ) -> tuple[bytes, bytes]:
        executable = shutil.which(tool)
        if executable is None:
            raise CommandError(
                TOOL_MISSING,
                f"Falta `{tool}`, que hace falta para medir el vídeo.",
                "Instala ffmpeg y compruébalo con `mcc doctor --profile studio`.",
                details={"missing": [tool]},
            )
        try:
            with subprocess.Popen(
                [str(Path(executable).absolute()), *arguments],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                pass_fds=pass_fds,
                env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"},
            ) as process:
                try:
                    answered = _answer(process, tool, time.monotonic() + timeout_s, heard)
                finally:
                    if process.poll() is None:
                        process.kill()
        except subprocess.TimeoutExpired:
            raise VideoTimeout(f"{tool} no ha terminado a tiempo") from None
        except OSError:
            raise VideoUnreadable(f"{tool} no ha terminado") from None
        if process.returncode != 0:
            raise VideoUnreadable(f"{tool} no puede con el archivo")
        return answered


def _answer(
    process: subprocess.Popen[bytes],
    tool: str,
    deadline: float,
    heard: Callable[[bytes], None] | None,
) -> tuple[bytes, bytes]:
    """What it writes, read as it comes: one that says too much is stopped there."""
    said, logged = bytearray(), bytearray()
    with selectors.DefaultSelector() as selector:
        for pipe, kept in ((process.stdout, said), (process.stderr, logged)):
            assert pipe is not None
            selector.register(pipe, selectors.EVENT_READ, kept)
        while selector.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(tool, 0)
            for key, _ in selector.select(left):
                chunk = os.read(key.fd, _CHUNK)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                if heard is not None and key.data is said:
                    heard(chunk)
                    continue
                key.data.extend(chunk)
                if key.data is said and len(said) > _ANSWER_LIMIT:
                    raise VideoUnreadable(f"{tool} dice demasiado del archivo")
                # Only the end of what ffmpeg logs is of use: its summaries.
                del logged[:-_ANSWER_LIMIT]
    process.wait(timeout=max(0.0, deadline - time.monotonic()))
    return bytes(said), bytes(logged)


def _seconds(said: dict[str, Any]) -> float | None:
    found = said.get("duration")
    return None if found is None else float(found)


def _video(stream: dict[str, Any]) -> VideoStream:
    return VideoStream(
        str(stream["codec_name"]),
        str(stream.get("profile", "")),
        str(stream.get("pix_fmt", "")),
        int(stream["width"]),
        int(stream["height"]),
        str(stream["r_frame_rate"]),
        str(stream["avg_frame_rate"]),
        int(stream["nb_read_packets"]),
        _shown_aspect(stream),
    )


def _shown_aspect(stream: dict[str, Any]) -> tuple[int, int] | None:
    """The display matrix, or the old `rotate` tag without one, and the shape of the pixel.
    Turned by other than quarters, or a shape that is not a ratio, cannot be told."""
    try:
        said = str(stream.get("sample_aspect_ratio", "0:1"))
        # What says nothing means square pixels.
        wide, tall = (1, 1) if said in ("0:1", "N/A") else map(int, said.split(":"))
        turns = [d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d]
        degrees = float(turns[0] if turns else stream.get("tags", {}).get("rotate", 0))
        if degrees % 90 or wide <= 0 or tall <= 0:
            return None
        shown = (int(stream["width"]) * wide, int(stream["height"]) * tall)
    except (ValueError, TypeError):
        return None
    return (shown[1], shown[0]) if degrees % 180 else shown


def _audio(stream: dict[str, Any]) -> AudioStream:
    return AudioStream(
        str(stream["codec_name"]), int(stream["channels"]), int(stream["sample_rate"])
    )
