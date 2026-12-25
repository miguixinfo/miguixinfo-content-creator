"""E07-REQ-01.9 to 01.11: what is kept of the answer of ffprobe, written here by hand: the
telemetry track of a GoPro cannot be made with ffmpeg."""

from dataclasses import asdict
from typing import Any

import pytest

from mcc.media.domain.clip import read_clip

VIDEO: dict[str, Any] = {
    "index": 0,
    "codec_type": "video",
    "codec_name": "hevc",
    "width": 320,
    "height": 180,
    "pix_fmt": "yuv420p10le",
    "r_frame_rate": "30000/1001",
    "avg_frame_rate": "2997/100",
}


def answer(*streams: dict[str, Any], **tags: str) -> dict[str, Any]:
    return {
        "streams": [VIDEO, *streams],
        "format": {"duration": "2.5", "start_time": "0.1", "tags": tags},
    }


def test_the_facts_of_a_clip() -> None:
    clip = read_clip(answer(creation_time="2026-05-04T10:11:12.000000Z"))

    assert (clip.duration_s, clip.start_s) == (2.5, 0.1)
    assert clip.recorded_at == "2026-05-04T10:11:12.000000Z"
    assert not clip.has_location and clip.device is None
    (track,) = clip.tracks
    assert (track.bits, track.rate_nominal, track.rate_average) == (10, "30000/1001", "2997/100")
    assert track.rotation == 0 and track.color_transfer is None
    assert clip.has_picture


@pytest.mark.parametrize(
    "telemetry",
    [
        {"codec_type": "data", "codec_tag_string": "gpmd", "tags": {"handler_name": "GoPro MET"}},
        {"codec_type": "data", "codec_tag_string": "camm"},
    ],
)
def test_a_telemetry_track_means_location(telemetry: dict[str, Any]) -> None:
    clip = read_clip(answer({"index": 1, **telemetry}))

    assert clip.has_location
    assert [t.kind for t in clip.tracks] == ["video", "data"]


@pytest.mark.parametrize(
    "tag", ["location", "location-eng", "com.apple.quicktime.location.ISO6709"]
)
def test_coordinates_are_noticed_and_never_kept(tag: str) -> None:
    clip = read_clip(answer(**{tag: "+40.4168-003.7038/"}))

    assert clip.has_location
    assert "40.4168" not in str(asdict(clip))


def test_no_tag_other_than_the_date_and_the_model_is_kept() -> None:
    clip = read_clip(
        answer(
            {"index": 1, "codec_type": "audio", "tags": {"handler_name": "SERIAL-C3441"}},
            serial_number="C3441",
            comment="casa de Fulanito",
            make="Apple",
            model="iPhone 15",
            creation_time="ayer",
        )
    )

    assert clip.device == "Apple iPhone 15"
    assert clip.recorded_at is None
    assert "C3441" not in str(asdict(clip)) and "Fulanito" not in str(asdict(clip))


def test_a_gopro_is_known_by_its_handler() -> None:
    telemetry = {"index": 1, "codec_type": "data", "tags": {"handler_name": "\tGoPro MET"}}

    assert read_clip(answer(telemetry)).device == "GoPro"


@pytest.mark.parametrize(
    ("said", "degrees"),
    [
        ({"side_data_list": [{"rotation": 90}]}, 90),
        ({"side_data_list": [{"rotation": -90}]}, 270),
        # The old tag counts the other way round.
        ({"tags": {"rotate": "90"}}, 270),
    ],
)
def test_the_rotation(said: dict[str, Any], degrees: int) -> None:
    document = answer()
    document["streams"] = [{**VIDEO, **said}]

    assert read_clip(document).tracks[0].rotation == degrees


def test_a_cover_is_not_a_picture() -> None:
    document = answer()
    document["streams"] = [{**VIDEO, "disposition": {"attached_pic": 1}}]

    assert not read_clip(document).has_picture


@pytest.mark.parametrize(
    "broken", [{}, {"streams": [{}], "format": {}}, {"streams": 3, "format": {}}]
)
def test_an_answer_that_cannot_be_understood(broken: dict[str, Any]) -> None:
    with pytest.raises((KeyError, TypeError, ValueError)):
        read_clip(broken)


@pytest.mark.parametrize(
    "said",
    [
        {"tags": {"rotate": "inf"}},
        {"tags": {"rotate": "nan"}},
        {"tags": {"rotate": "1e308"}},
        {"tags": {"rotate": "de lado"}},
        {"side_data_list": [{"rotation": float("inf")}]},
        {"duration": "inf"},
        {"duration": "-1"},
        {"width": "9" * 40},
        {"height": -1},
        {"channels": "dos"},
        {"sample_rate": float("inf")},
        {"bits_per_raw_sample": "1e400"},
        {"r_frame_rate": "30/0"},
        {"avg_frame_rate": "rápido"},
        {"index": float("inf")},
    ],
)
def test_a_field_that_cannot_be_parsed(said: dict[str, Any]) -> None:
    document = answer()
    document["streams"] = [{**VIDEO, **said}]

    with pytest.raises(ValueError):
        read_clip(document)


@pytest.mark.parametrize("field", ["duration", "start_time"])
def test_a_time_of_the_container_that_is_no_number(field: str) -> None:
    document = answer()
    document["format"][field] = "nan"

    with pytest.raises(ValueError):
        read_clip(document)


def test_what_ffprobe_does_not_know_is_left_empty() -> None:
    document = answer()
    document["streams"] = [{**VIDEO, "r_frame_rate": "0/0", "duration": "N/A"}]

    (track,) = read_clip(document).tracks

    assert track.rate_nominal is None and track.duration_s is None


@pytest.mark.parametrize("tag", ["rtmd", "djmd", "dbgi", "mebx", "[0][0][0][0]", None])
def test_a_metadata_track_of_unknown_kind_may_hold_the_place(tag: str | None) -> None:
    track = {"index": 1, "codec_type": "data", "codec_tag_string": tag}

    assert read_clip(answer(track)).has_location == "unknown"
    # What is known to hold it wins.
    assert read_clip(answer(track, location="+1+1/")).has_location is True


def test_a_timecode_track_holds_no_place() -> None:
    track = {"index": 1, "codec_type": "data", "codec_tag_string": "tmcd"}

    assert read_clip(answer(track)).has_location is False
