"""E04-REQ-08.1, 08.3, 08.4 and 08.5: which seconds are sampled and what makes a composition
fail, without a browser."""

from dataclasses import replace

from mcc.studio.domain.frames import (
    FONT_FAMILY,
    Observation,
    Observed,
    PageError,
    Remote,
    covers,
    frame_seconds,
    judge,
)

GOOD = Observation(
    timeline=True,
    font_loaded=True,
    errors=(),
    remote=(),
    frames=(Observed(1.0, (1080, 1920), False, True), Observed(2.5, (1080, 1920), False, True)),
)


def codes(observation: Observation) -> list[tuple[str, float | None]]:
    return [(f.code, f.second) for f in judge(observation, 1080, 1920)]


def test_a_frame_of_a_phrase_is_at_two_thirds_of_its_duration() -> None:
    assert frame_seconds([(0.0, 3.0), (3.0, 4.0), (10.0, 11.5)]) == (2.0, 3.667, 11.0)


def test_a_sheet_covers_the_phrases_when_it_has_each_of_their_seconds() -> None:
    assert covers((2.0, 3.667, 11.0, 0.5), (2.0, 3.667, 11.0))
    assert not covers((2.0, 11.0), (2.0, 3.667, 11.0))
    assert not covers((2.0, 3.668, 11.0), (2.0, 3.667, 11.0))


def test_a_good_composition_has_no_failures() -> None:
    assert codes(GOOD) == []
    assert FONT_FAMILY == "Bri"


def test_each_thing_the_code_can_see_is_a_failure_with_its_second() -> None:
    frames = GOOD.frames
    cases = [
        (replace(GOOD, errors=(PageError("page", "boom", 1.0),)), [("PAGE_ERROR", 1.0)]),
        (replace(GOOD, errors=(PageError("console", "bad", None),)), [("CONSOLE_ERROR", None)]),
        (replace(GOOD, remote=(Remote("http://x/y", 2.5),)), [("NETWORK_REQUEST", 2.5)]),
        (replace(GOOD, font_loaded=False), [("FONT_NOT_LOADED", None)]),
        (replace(GOOD, timeline=False, frames=()), [("NO_TIMELINE", None)]),
        (
            replace(GOOD, frames=(frames[0], replace(frames[1], uniform=True))),
            [("EMPTY_FRAME", 2.5)],
        ),
        (
            replace(GOOD, frames=(replace(frames[0], canvas=(1080, 1919)), frames[1])),
            [("FRAME_SIZE", 1.0)],
        ),
        (
            replace(GOOD, frames=(frames[0], replace(frames[1], repeatable=False))),
            [("NOT_REPEATABLE", 2.5)],
        ),
    ]
    for observation, expected in cases:
        assert codes(observation) == expected


def test_a_message_of_the_page_is_shortened_and_has_no_secrets() -> None:
    secret = "sk-" + "Zq7Lm2Xv9Tb4" * 4
    message = f"\x1b[31m {secret} " + "x" * 1000

    (failure,) = judge(replace(GOOD, errors=(PageError("page", message, 1.0),)), 1080, 1920)

    assert secret not in failure.message and "\x1b" not in failure.message
    assert len(failure.message) < 300
