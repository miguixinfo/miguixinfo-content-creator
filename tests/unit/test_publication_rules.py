"""The limits of Instagram (story 5.3, E05-REQ-05 and 05.2)."""

from dataclasses import replace

import pytest

from mcc.media.adapters.outbound.files import _shown_aspect
from mcc.publishing.application.checks import identity_twin, same_file_elsewhere
from mcc.publishing.domain.rules import (
    INSTAGRAM,
    MediaFacts,
    media_violations,
    text_violations,
)

GOOD = MediaFacts(100_000_000, "h264", 1080, 1920, (1080, 1920), 1, 30.0, 30.0)


def broken(**changes: object) -> list[str]:
    return [v.rule for v in media_violations(replace(GOOD, **changes), INSTAGRAM)]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"container_duration_s": 3.0, "video_duration_s": 3.0},
        {"container_duration_s": 90.0, "video_duration_s": 90.0},
        {"video_codec": "hevc"},
        {"width": 720, "height": 1280, "shown_aspect": (720, 1280)},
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
        ({"width": 1920, "height": 1080, "shown_aspect": (1920, 1080)}, "aspect"),
        ({"height": 1918, "shown_aspect": (1080, 1918)}, "aspect"),
        ({"shown_aspect": None}, "aspect"),
        ({"shown_aspect": (0, 0)}, "aspect"),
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
        replace(
            GOOD,
            width=1920,
            height=1080,
            shown_aspect=(1920, 1080),
            audio_streams=0,
            video_codec="vp9",
        ),
        INSTAGRAM,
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


def test_the_measure_says_how_it_is_shown() -> None:
    for shown, said in [
        ((16, 9), "1080x1920, se ve 16:9"),
        (None, "1080x1920, sin saber cómo se ve"),
    ]:
        found = media_violations(replace(GOOD, shown_aspect=shown), INSTAGRAM)
        assert [v.measured for v in found] == [said]


@pytest.mark.parametrize(
    ("extra", "shown"),
    [
        ({}, (1080, 1920)),
        ({"sample_aspect_ratio": "0:1"}, (1080, 1920)),
        ({"tags": {"rotate": "90"}}, (1920, 1080)),
        ({"tags": {"rotate": "270"}}, (1920, 1080)),
        ({"side_data_list": [{"rotation": -90}]}, (1920, 1080)),
        ({"side_data_list": [{}, {"rotation": 180}], "tags": {"rotate": "90"}}, (1080, 1920)),
        ({"side_data_list": [{"rotation": 45}]}, None),
        ({"tags": {"rotate": "x"}}, None),
        ({"sample_aspect_ratio": "4:0"}, None),
        ({"sample_aspect_ratio": "wide"}, None),
    ],
)
def test_the_shape_shown(extra: dict[str, object], shown: tuple[int, int] | None) -> None:
    assert _shown_aspect({"width": 1080, "height": 1920} | extra) == shown


ONE: dict[str, object] = {
    "publication_id": "pub_1",
    "video_id": "vid_1",
    "account_id": "insta",
    "sha256": "a",
    "status": "scheduled",
    "source": None,
    "post_id": None,
    "url": None,
    "published_at": None,
    "attempts": [],
}


@pytest.mark.parametrize(
    ("where", "changes", "itself"),
    [
        ("uno", {}, True),
        ("dos", {}, False),
        ("uno", {"video_id": "vid_2"}, False),
        ("uno", {"account_id": "otra"}, False),
    ],
    ids=["its copy", "project", "video", "account"],
)
def test_only_its_own_copy_is_the_publication_itself(
    where: str, changes: dict[str, str], itself: bool
) -> None:
    others = [(where, ONE | changes)]

    assert identity_twin("uno", ONE, others) is not itself
    duplicate, unconfirmed = same_file_elsewhere("uno", ONE, others, None)
    assert (duplicate is None and unconfirmed is None) is itself
