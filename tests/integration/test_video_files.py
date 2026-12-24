"""E04-REQ-10.1 and 10.2: probing, measuring and mastering real files made with ffmpeg."""

from pathlib import Path

import pytest

from mcc.media.api import VideoUnreadable, video_tool
from mcc.studio.domain.quality import PROFILES, Measures, judge
from tests.support.video_files import ffmpeg, make

PROFILE = PROFILES["vertical-1080p"]
# A tone at full scale between its samples: a quarter of the rate, half a step off.
PEAKY = "aevalsrc='sin(2*PI*12000*t+PI/4)*1.414':s=48000"


def measures(path: Path) -> Measures:
    tool = video_tool()
    probe = tool.probe(str(path))
    video, audio = probe.video, probe.audio
    assert video is not None and audio is not None
    loud = tool.loudness(str(path))
    return Measures(
        probe.size_bytes, probe.video_streams, probe.audio_streams, video.codec, video.profile,
        video.pix_fmt, video.width, video.height, video.nominal_rate, video.average_rate,
        video.frames, None, probe.container_duration_s, probe.video_duration_s,
        probe.audio_duration_s, audio.codec, audio.channels, audio.sample_rate,
        loud.integrated_lufs, loud.true_peak_db,
    )  # fmt: skip


def codes(path: Path, duration_s: float = 2.0) -> list[str]:
    return [failure.code for failure in judge(measures(path), PROFILE, duration_s, 30)]


def at(tmp_path: Path, name: str, lufs: float, channels: int = 1) -> Path:
    """A file whose volume is `lufs`, adjusted from what the plain tone measures."""
    plain = make(tmp_path / "plain.mp4", frames=60, channels=channels)
    loud = video_tool().loudness(str(plain)).integrated_lufs
    assert loud is not None
    return make(tmp_path / name, frames=60, channels=channels, volume_db=round(lufs - loud, 2))


def test_it_probes_what_the_file_holds(tmp_path: Path) -> None:
    path = make(tmp_path / "a.mp4", frames=45, size="1920x1080", channels=2)

    probe = video_tool().probe(str(path))

    assert probe.video is not None and probe.audio is not None
    assert (probe.video.codec, probe.video.width, probe.video.height) == ("h264", 1920, 1080)
    assert (probe.video.nominal_rate, probe.video.average_rate) == ("30/1", "30/1")
    assert (probe.video.frames, probe.video.pix_fmt) == (45, "yuv420p")
    assert (probe.audio.codec, probe.audio.channels, probe.audio.sample_rate) == ("aac", 2, 48000)
    assert probe.size_bytes == path.stat().st_size


@pytest.mark.parametrize(("frames", "failed"), [(61, []), (62, ["DURATION", "CONTAINER_DURATION"])])
def test_one_frame_more_passes_and_two_do_not(
    tmp_path: Path, frames: int, failed: list[str]
) -> None:
    path = make(tmp_path / "a.mp4", frames=frames, volume_db=7)

    assert [code for code in codes(path) if code != "LOUDNESS"] == failed


@pytest.mark.parametrize(
    ("lufs", "channels", "failed"),
    [(-14.0, 1, []), (-14.0, 2, []), (-11.0, 1, ["LOUDNESS"]), (-17.0, 2, ["LOUDNESS"])],
)
def test_the_volume_of_the_file_is_measured(
    tmp_path: Path, lufs: float, channels: int, failed: list[str]
) -> None:
    assert codes(at(tmp_path, "a.mp4", lufs, channels)) == failed


def test_a_true_peak_over_the_limit_fails(tmp_path: Path) -> None:
    path = make(tmp_path / "a.mp4", frames=60, tone=PEAKY)

    found = measures(path)

    assert found.true_peak_dbtp is not None and found.true_peak_dbtp > -1.0
    assert "TRUE_PEAK" in codes(path)


@pytest.mark.parametrize(
    "made", [{"volume_db": -12.0}, {"volume_db": 12.0, "channels": 2}, {"tone": PEAKY}]
)
def test_mastering_brings_the_file_to_the_target(tmp_path: Path, made: dict[str, object]) -> None:
    source = make(tmp_path / "a.mp4", frames=90, **made)  # type: ignore[arg-type]
    before = source.read_bytes()
    target = tmp_path / "final.mp4"

    video_tool().master(str(source), str(target))

    found = measures(target)
    assert found.integrated_lufs is not None and abs(found.integrated_lufs + 14) <= 0.5
    assert found.true_peak_dbtp is not None and found.true_peak_dbtp <= -1.0
    assert (found.frames, found.sample_rate, found.audio_codec) == (90, 48000, "aac")
    assert source.read_bytes() == before


def test_the_same_source_is_mastered_to_the_same_bytes(tmp_path: Path) -> None:
    source = make(tmp_path / "a.mp4", frames=30)

    for name in ("b.mp4", "c.mp4"):
        video_tool().master(str(source), str(tmp_path / name))

    assert (tmp_path / "b.mp4").read_bytes() == (tmp_path / "c.mp4").read_bytes()


def test_silence_is_left_as_it_is(tmp_path: Path) -> None:
    source = make(tmp_path / "a.mp4", frames=30, tone="anullsrc=r=48000:cl=mono")

    video_tool().master(str(source), str(tmp_path / "b.mp4"))

    assert codes(tmp_path / "b.mp4", 1.0) == ["LOUDNESS"]


def test_only_a_local_mp4_is_read(tmp_path: Path) -> None:
    listing = tmp_path / "a.mp4"
    listing.write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/x.ts\n", encoding="utf-8")
    ffmpeg("-f", "lavfi", "-i", "sine=duration=1", str(tmp_path / "a.wav"))

    for path in (listing, tmp_path / "a.wav", tmp_path / "missing.mp4"):
        with pytest.raises(VideoUnreadable):
            video_tool().probe(str(path))
