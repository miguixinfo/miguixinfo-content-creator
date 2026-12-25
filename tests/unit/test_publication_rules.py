"""The limits of Instagram (story 5.3, E05-REQ-05 and 05.2)."""

from dataclasses import replace

import pytest

from mcc.publishing.domain.rules import (
    INSTAGRAM,
    MediaFacts,
    media_violations,
    text_violations,
)

GOOD = MediaFacts(100_000_000, "h264", 1080, 1920, 1, 30.0, 30.0)


def broken(**changes: object) -> list[str]:
    return [v.rule for v in media_violations(replace(GOOD, **changes), INSTAGRAM)]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"container_duration_s": 3.0, "video_duration_s": 3.0},
        {"container_duration_s": 90.0, "video_duration_s": 90.0},
        {"video_codec": "hevc"},
        {"width": 720, "height": 1280},
        {"video_duration_s": None},
    ],
)
def test_what_is_within_the_limits(changes: dict[str, object]) -> None:
    assert broken(**changes) == []


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"container_duration_s": 90.001}, "duration"),
        ({"video_duration_s": 95.0}, "duration"),
        ({"container_duration_s": 2.999}, "duration"),
        ({"video_duration_s": 2.0}, "duration"),
        ({"container_duration_s": None, "video_duration_s": None}, "duration"),
        ({"width": 1920, "height": 1080}, "aspect"),
        ({"width": 1080, "height": 1918}, "aspect"),
        ({"width": None, "height": None}, "aspect"),
        ({"video_codec": "vp9"}, "video_codec"),
        ({"video_codec": None}, "video_codec"),
        ({"audio_streams": 0}, "audio"),
        ({"size_bytes": 100_000_001}, "size"),
    ],
)
def test_each_limit(changes: dict[str, object], rule: str) -> None:
    assert broken(**changes) == [rule]


def test_every_broken_limit_is_listed_with_the_limit_and_the_measure() -> None:
    found = media_violations(
        replace(GOOD, width=1920, height=1080, audio_streams=0, video_codec="vp9"), INSTAGRAM
    )

    assert [v.rule for v in found] == ["aspect", "video_codec", "audio"]
    assert found[0].document() == {"rule": "aspect", "limit": "9:16", "measured": "1920x1080"}


@pytest.mark.parametrize(
    ("caption", "rules"),
    [
        ("a" * 2200, []),
        ("a" * 2201, ["caption_length"]),
        ("#a " * 30, []),
        ("#a " * 31, ["hashtags"]),
        ("#a" * 16 + "\uff03b" * 15, ["hashtags"]),
        ("nº # solo", []),
        ("", ["caption_empty"]),
        ("  \n ", ["caption_empty"]),
        (None, ["caption_empty"]),
        ("#a " * 800, ["caption_length", "hashtags"]),
        # The story gives no limit of mentions.
        ("@a " * 100, []),
    ],
)
def test_the_text(caption: str | None, rules: list[str]) -> None:
    assert [v.rule for v in text_violations(caption, INSTAGRAM)] == rules
