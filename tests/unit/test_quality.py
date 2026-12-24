"""E04-REQ-10, 10.1, 10.2 and 11: the rules of the quality control, over invented measures."""

from dataclasses import replace
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.studio.domain import composition
from mcc.studio.domain.quality import (
    PROFILES,
    Measures,
    expected_frames,
    judge,
    profile_for,
)
from mcc.voice.domain import timings

PROFILE = PROFILES["vertical-1080p"]
GOOD = Measures(
    bytes=1000,
    video_streams=1,
    audio_streams=1,
    video_codec="h264",
    video_profile="High",
    pix_fmt="yuv420p",
    width=1080,
    height=1920,
    nominal_rate="30/1",
    average_rate="30/1",
    frames=61,
    duration_s=2.033,
    container_duration_s=2.033,
    video_duration_s=2.033,
    audio_duration_s=2.033,
    audio_codec="aac",
    channels=2,
    sample_rate=48000,
    integrated_lufs=-14.0,
    true_peak_dbtp=-1.5,
)


def codes(**changes: Any) -> list[str]:
    found = judge(replace(GOOD, **changes), PROFILE, 2.01, 30)
    return [failure.code for failure in found]


def test_the_duration_is_that_of_the_timings_taken_to_the_next_frame() -> None:
    assert expected_frames(2.01, 30) == 61
    assert expected_frames(2.0, 30) == 60
    # 2.1 * 30 is 63.000000000000004 in floating point.
    assert expected_frames(2.1, 30) == 63
    assert codes(frames=60) == codes(frames=61) == codes(frames=62) == []
    assert codes(frames=59) == codes(frames=63) == ["DURATION"]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"width": 720, "height": 1280}, "RESOLUTION"),
        ({"average_rate": "30000/1001"}, "FRAME_RATE"),
        ({"nominal_rate": "60/1"}, "FRAME_RATE"),
        ({"average_rate": "0/0"}, "FRAME_RATE"),
        ({"video_codec": "hevc"}, "VIDEO_CODEC"),
        ({"video_profile": "High 4:4:4 Predictive"}, "VIDEO_PROFILE"),
        ({"pix_fmt": "yuv444p"}, "PIXEL_FORMAT"),
        ({"audio_codec": "mp3"}, "AUDIO_CODEC"),
        ({"channels": 6}, "AUDIO_CHANNELS"),
        ({"sample_rate": 22050}, "SAMPLE_RATE"),
        ({"integrated_lufs": -12.9}, "LOUDNESS"),
        ({"integrated_lufs": -15.1}, "LOUDNESS"),
        ({"integrated_lufs": None}, "LOUDNESS"),
        ({"true_peak_dbtp": -0.9}, "TRUE_PEAK"),
        ({"bytes": 100_000_001}, "FILE_SIZE"),
        ({"audio_streams": 2}, "AUDIO_STREAM"),
        ({"video_streams": 2}, "VIDEO_STREAM"),
    ],
)
def test_each_way_of_not_fitting_is_a_failure(changes: dict[str, Any], code: str) -> None:
    assert codes(**changes) == [code]


def test_the_limits_themselves_pass() -> None:
    for changes in (
        {"integrated_lufs": -13.0},
        {"integrated_lufs": -15.0},
        {"true_peak_dbtp": -1.0},
        {"bytes": 100_000_000},
        {"channels": 1},
    ):
        assert codes(**changes) == []


def test_every_reason_is_said_and_not_only_the_first() -> None:
    found = codes(audio_streams=0, width=720, frames=10, bytes=200_000_000)

    assert found == ["DURATION", "RESOLUTION", "AUDIO_STREAM", "FILE_SIZE"]


def test_the_profile_of_the_project_or_that_of_the_format() -> None:
    assert profile_for("p", None, "9:16").name == "vertical-1080p"
    assert profile_for("p", "", "16:9").width == 1920
    assert profile_for("p", "horizontal-1080p", "9:16").name == "horizontal-1080p"
    with pytest.raises(CommandError) as error:
        profile_for("p", "cine", "9:16")
    assert error.value.code == "MANIFEST_INVALID"


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # 61 frames expected (2.0333 s) and a voice of 1.71 s.
        ({"container_duration_s": 2.066}, []),
        ({"container_duration_s": 2.068}, ["CONTAINER_DURATION"]),
        ({"container_duration_s": None}, ["CONTAINER_DURATION"]),
        ({"audio_duration_s": 1.677}, []),
        ({"audio_duration_s": 1.675}, ["AUDIO_DURATION"]),
        ({"audio_duration_s": 2.066}, []),
        ({"audio_duration_s": 2.068}, ["AUDIO_DURATION"]),
        ({"audio_duration_s": None}, ["AUDIO_DURATION"]),
        ({"audio_streams": 0, "audio_duration_s": None}, ["AUDIO_STREAM"]),
    ],
)
def test_the_container_and_the_sound_have_the_expected_length(
    changes: dict[str, Any], expected: list[str]
) -> None:
    assert codes(**changes) == expected


def test_the_tail_is_that_of_the_voice_timings() -> None:
    assert composition.TAIL_S == timings.TAIL_S
