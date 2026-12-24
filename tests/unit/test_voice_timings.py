"""E04-REQ-02.6: the second of every phrase and word, from the script and its voice.

The expected numbers are worked out by hand, not with the code under test.
"""

import json
import random
from array import array
from dataclasses import replace
from itertools import pairwise

import jsonschema
import pytest

from mcc.voice.adapters.outbound.timings_file import timings_bytes
from mcc.voice.domain.speech import Alignment
from mcc.voice.domain.timings import Take, Timings, timings, voice_track
from tests.support.contracts import load


def spoken(text: str, step: float = 0.1, first: float = 0.0) -> Alignment:
    """One character each `step` seconds, one right after another."""
    starts = tuple(first + i * step for i in range(len(text)))
    return Alignment(tuple(text), starts, (*starts[1:], first + len(text) * step))


PARAGRAPHS = ("¿Qué? Sí, ya...", "Fin.")


def read(result: Timings) -> list[tuple[float, float, str, int, tuple[float, ...]]]:
    return [(p.start_s, p.end_s, p.text, p.paragraph, p.word_offsets_s) for p in result.phrases]


def times(text: str, step: float, first: float) -> Alignment:
    """As `spoken`, with the times written with six decimals."""
    starts = tuple(round(first + i * step, 6) for i in range(len(text)))
    return Alignment(tuple(text), starts, tuple(round(at + step, 6) for at in starts))


def test_a_single_take_cuts_phrases_and_words() -> None:
    result = timings(PARAGRAPHS, True, [Take(spoken("¿Qué? Sí, ya... Fin."), 88_200)])

    assert read(result) == [
        (0.04, 0.34, "¿Qué?", 0, (0.0,)),
        (0.54, 0.74, "Sí,", 0, (0.0,)),
        (0.94, 1.14, "ya...", 0, (0.0,)),
        (1.54, 1.84, "Fin.", 1, (0.0,)),
    ]
    assert [p.index for p in result.phrases] == [0, 1, 2, 3]
    assert result.duration_s == 2.56


def test_words_count_from_the_start_of_their_phrase() -> None:
    result = timings(
        ("Uno dos  tres.",), False, [Take(spoken("Uno dos  tres.", 0.0123, 1.0), 88_200)]
    )

    # The second space of a pair counts as a word too, at the time of the one before.
    assert read(result) == [(0.04, 0.2, "Uno dos  tres.", 0, (0.0, 0.049, 0.049, 0.111))]
    assert result.duration_s == 0.94


def test_each_take_is_trimmed_and_followed_by_a_pause() -> None:
    takes = [Take(spoken("Uno."), 22_050), Take(spoken("Dos."), 44_100)]

    result = timings(("Uno.", "Dos."), False, takes)

    assert read(result) == [(0.0, 0.3, "Uno.", 0, (0.0,)), (0.74, 1.04, "Dos.", 1, (0.0,))]
    assert result.duration_s == 1.78


def test_punctuation_before_the_first_word_is_left_out_of_the_phrase() -> None:
    result = timings(("...Ya.",), False, [Take(spoken("...Ya."), 44_100)])

    assert read(result) == [(0.04, 0.24, "Ya.", 0, (0.0,))]
    assert result.duration_s == 0.98


# The expected numbers of the next three come from running the function of the current system
# (`voz_eleven`) on the same made-up alignments and lengths of audio.
def test_several_takes_give_the_times_of_the_current_system() -> None:
    paragraphs = ("¿Qué pasaría?  Nada, — de nada.", "...¡Ya! — son las 3,5.", "Fin.")
    takes = [
        # Audio that goes on long after the voice, and two that end before the margin.
        Take(times(paragraphs[0], 0.0613, 0.1), 200_000),
        Take(times(paragraphs[1], 0.0487, 0.0), 48_000),
        Take(times(paragraphs[2], 0.11, 0.25), 23_000),
    ]

    result = timings(paragraphs, False, takes)

    assert read(result) == [
        (0.04, 0.714, "¿Qué pasaría?", 0, (0.0, 0.245)),
        (0.898, 1.143, "Nada,", 0, (0.0,)),
        (1.266, 1.818, "— de nada.", 0, (0.0, 0.123, 0.306)),
        (2.298, 2.395, "¡Ya!", 1, (0.0,)),
        (2.492, 3.028, "— son las 3,", 1, (0.0, 0.097, 0.292, 0.487)),
        (3.077, 3.126, "5.", 1, (0.0,)),
        (3.551, 3.881, "Fin.", 2, (0.0,)),
    ]
    assert result.duration_s == 4.44


def test_a_single_take_gives_the_times_of_the_current_system() -> None:
    paragraphs = ("¿Sí? ...Vale: «ya».", "Uno —, dos.  Tres.")
    take = Take(times(" ".join(paragraphs), 0.0731, 0.02), 140_000)

    result = timings(paragraphs, True, [take])

    assert read(result) == [
        (0.04, 0.186, "¿Sí?", 0, (0.0,)),
        # In one text, the dots after a cut are a phrase of their own.
        (0.332, 0.332, "...", 0, (0.0,)),
        (0.552, 0.844, "Vale:", 0, (0.0,)),
        (1.063, 1.21, "«ya».", 0, (0.0,)),
        (1.429, 1.648, "Uno —,", 1, (0.0, 0.292)),
        (1.941, 2.16, "dos.", 1, (0.0,)),
        (2.379, 2.672, "Tres.", 1, (0.0,)),
    ]
    assert result.duration_s == 3.41


def test_what_sounds_before_the_cut_starts_at_zero() -> None:
    """The current system gives -0.36 and -0.16: the only difference, and nothing shows there."""
    result = timings(("— . Uno.",), False, [Take(times("— . Uno.", 0.1, 0.0), 44_100)])

    assert read(result) == [(0.0, 0.0, "— .", 0, (0.0, 0.2)), (0.04, 0.34, "Uno.", 0, (0.0,))]
    assert result.duration_s == 1.08


@pytest.mark.parametrize(
    "take",
    [
        Take(Alignment((), (), ()), 44_100),
        Take(spoken("Otro."), 44_100),
        Take(Alignment(tuple("Uno."), (0.0, 0.1), (0.1, 0.2)), 44_100),
        Take(Alignment(("Un", "o", "."), (0.0, 0.1, 0.2), (0.1, 0.2, 0.3)), 44_100),
        Take(Alignment(tuple("Uno."), (0.3, 0.1, 0.2, 0.3), (0.4, 0.4, 0.4, 0.4)), 44_100),
        Take(spoken("Uno."), -1),
        Take(spoken("Uno."), True),
        Take(spoken("Uno."), 1.5),  # type: ignore[arg-type]
    ],
)
def test_times_that_are_not_those_of_the_text_are_refused(take: Take) -> None:
    with pytest.raises(ValueError):
        timings(("Uno.",), False, [take])


def test_a_text_without_a_letter_or_a_number_has_no_times() -> None:
    with pytest.raises(ValueError):
        timings(("— .",), False, [Take(spoken("— ."), 44_100)])


def test_there_is_one_take_per_text() -> None:
    for paragraphs, single, takes in (
        (("Uno.", "Dos."), False, [Take(spoken("Uno."), 44_100)]),
        (("Uno.",), True, []),
        ((), False, []),
        ((), True, [Take(spoken("x"), 44_100)]),
    ):
        with pytest.raises(ValueError):
            timings(paragraphs, single, takes)


@pytest.mark.parametrize("seed", range(200))
def test_phrases_never_go_back_or_overlap(seed: int) -> None:
    pick = random.Random(seed)
    words = ("a", "¿qué?", "3,5", "luna...", "¡ya!", "—", "sí:", "ñandú")
    paragraphs = tuple(
        " ".join(pick.choices(words, k=pick.randint(1, 8))) + " fin."
        for _ in range(pick.randint(1, 4))
    )
    single = pick.random() < 0.5
    takes = []
    for text in (" ".join(paragraphs),) if single else paragraphs:
        at = 0.0
        starts, ends = [], []
        for _ in text:
            at += pick.choice((0, 0.0004, 0.05))
            starts.append(at)
            at += pick.choice((0, 0.0005, 0.08))
            ends.append(at)
        # The audio of a voice lasts at least as long as its letters.
        samples = int((at + pick.choice((0.001, 0.02, 0.5))) * 44_100)
        takes.append(Take(Alignment(tuple(text), tuple(starts), tuple(ends)), samples))

    result = timings(paragraphs, single, takes)

    for phrase in result.phrases:
        assert phrase.start_s <= phrase.end_s <= result.duration_s
        assert phrase.word_offsets_s[0] == 0
        assert list(phrase.word_offsets_s) == sorted(phrase.word_offsets_s)
    assert all(a.end_s <= b.start_s for a, b in pairwise(result.phrases))
    assert [p.index for p in result.phrases] == list(range(len(result.phrases)))
    # Nothing that is said is lost.
    said = "".join("".join(p.text.split()) for p in result.phrases)
    assert said == "".join("".join(paragraphs).split())


def test_the_same_voice_gives_the_same_bytes_and_they_meet_the_schema() -> None:
    result = timings(("Sí.",), False, [Take(spoken("Sí."), 13_230)])

    content = timings_bytes(result)

    assert content == timings_bytes(replace(result))
    assert content == (
        b'{\n  "duration_s": 0.92,\n  "phrase_split": "v1",\n  "phrases": [\n    {\n'
        b'      "end_s": 0.2,\n      "index": 0,\n      "paragraph": 0,\n      "start_s": 0.0,\n'
        b'      "text": "S\xc3\xad.",\n      "word_offsets_s": [\n        0.0\n      ]\n'
        b'    }\n  ],\n  "schema_version": 1\n}\n'
    )
    jsonschema.validate(json.loads(content), load("timings.schema.json"))


def test_the_track_is_cut_and_spaced_as_the_times_say() -> None:
    """`x[int(c0*r):int(c1*r)]` and `int(r*.32)` samples of silence after every take."""
    # Each sample is its own number, so a cut one sample off is seen.
    sounds = [array("f", range(start, start + 22_050)).tobytes() for start in (0, 100_000)]
    takes = [
        Take(spoken("Uno.", 0.05, 0.1), 22_050),
        Take(spoken("Dos.", 0.2, 0.01), 22_050),
    ]

    track = array("f", voice_track(("Uno.", "Dos."), False, takes, sounds))

    silence = [0.0] * 14_112
    # «Uno.»: from 0.1 - 0.04 to 0.25 + 0.12; «Dos.»: from 0 to the end of its audio.
    first = [*range(int(0.06 * 44_100), int((0.25 + 0.12) * 44_100))]
    cut_to = min(22_050 / 44_100, takes[1].alignment.ends_s[2] + 0.12)
    second = [*range(100_000, 100_000 + int(cut_to * 44_100))]
    assert list(track) == [*first, *silence, *second, *silence]
    result = timings(("Uno.", "Dos."), False, takes)
    assert result.duration_s == round(len(track) / 44_100 + 0.3, 2)


def test_the_audio_has_to_be_as_long_as_said() -> None:
    with pytest.raises(ValueError):
        voice_track(("Uno.",), False, [Take(spoken("Uno."), 10)], [bytes(36)])
