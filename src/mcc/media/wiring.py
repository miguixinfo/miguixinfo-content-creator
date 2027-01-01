"""Builds the media adapters. Only `cli` calls this."""

from collections.abc import Callable
from fractions import Fraction

from mcc.media.adapters.outbound.ffmpeg import Ffmpeg
from mcc.media.adapters.outbound.files import FileTools
from mcc.media.application.health import FiltersCheck
from mcc.media.application.level import level
from mcc.media.application.master import master
from mcc.media.domain.audio import Levelled, Loudness, wav_bytes
from mcc.media.domain.clip import ClipFacts
from mcc.media.domain.video import Mastered, Probe
from mcc.shared.api import CommandError, HealthCheck, InstallHint, ProcessRunner, ToolCheck


class AudioTool:
    def __init__(self) -> None:
        self._ffmpeg = Ffmpeg()

    def require(self) -> None:
        """Fails now if the tool is missing or cannot level, before anything is paid."""
        self._ffmpeg.self_test()

    def decode(self, content: bytes) -> bytes:
        return self._ffmpeg.decode(content)

    def level(self, samples: bytes) -> Levelled:
        return level(self._ffmpeg, samples)

    def wav(self, samples: bytes) -> bytes:
        return wav_bytes(samples)

    def listen(self, wav: bytes) -> bytes:
        return self._ffmpeg.listen(wav)


class VideoTool:
    def __init__(self) -> None:
        self._files = FileTools()

    def probe(self, path: str) -> Probe:
        return self._files.probe(path)

    def inspect(self, descriptor: int) -> ClipFacts:
        """What a clip of a camera is, from a file open to read (E07)."""
        return self._files.inspect(descriptor)

    def loudness(self, path: str) -> Loudness:
        return self._files.file_loudness(path)

    def master(self, source: str, target: str) -> Mastered:
        return master(self._files, source, target)

    def cut(
        self,
        source: str,
        target: str,
        rate: Fraction,
        first: int,
        last: int,
        heard: Callable[[int], None],
    ) -> None:
        self._files.cut(source, target, rate, first, last, heard)

    def version(self) -> str:
        return self._files.version()


def video_tool() -> VideoTool:
    return VideoTool()


def audio_tool() -> AudioTool:
    return AudioTool()


def _levels() -> bool:
    try:
        audio_tool().require()
    except CommandError:
        return False
    return True


def health_checks(runner: ProcessRunner) -> tuple[HealthCheck, ...]:
    """Profile `studio`: what it takes to make a video."""
    install = InstallHint("sudo apt-get install -y ffmpeg", "brew install ffmpeg")
    return (
        ToolCheck("ffmpeg", install, runner, version_argument="-version", profile="studio"),
        FiltersCheck(install, runner, _levels),
    )
