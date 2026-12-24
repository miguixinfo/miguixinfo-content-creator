"""E04-REQ-02.6: the second of every phrase and word, from the script and its voice.

The expected numbers are worked out by hand, not with the code under test.
"""

import json
import random
from dataclasses import replace
from itertools import pairwise

import jsonschema
import pytest

from mcc.voice.adapters.outbound.timings_file import timings_bytes
from mcc.voice.domain.speech import Alignment
from mcc.voice.domain.timings import Take, timings
from tests.support.contracts import load


def spoken(text: str, step: float = 0.1, first: float = 0.0) -> Alignment:
    """One character each `step` seconds, one right after another."""
    starts = tuple(first + i * step for i in range(len(text)))
    return Alignment(tuple(text), starts, (*starts[1:], first + len(text) * step))


PARAGRAPHS = ("¿Qué? Sí, ya...", "Fin.")


def test_a_single_take_cuts_phrases_and_words() -> None:
    result = timings(PARAGRAPHS, True, [Take(spoken("¿Qué? Sí, ya... Fin."))])

    assert [
        (p.index, p.start_s, p.end_s, p.text, p.paragraph, p.word_offsets_s) for p in result.phrases
    ] == [
        (0, 0.0, 0.5, "¿Qué?", 0, (0.0,)),
        (1, 0.6, 0.9, "Sí,", 0, (0.0,)),
        (2, 1.0, 1.5, "ya...", 0, (0.0,)),
        (3, 1.6, 2.0, "Fin.", 1, (0.0,)),
    ]
    # 20 characters of 0.1 s, plus 0.3.
    assert result.duration_s == 2.3


def test_words_count_from_the_start_of_their_phrase() -> None:
    result = timings(("Uno dos  tres.",), False, [Take(spoken("Uno dos  tres.", 0.0123, 1.0))])

    (phrase,) = result.phrases
    assert (phrase.start_s, phrase.end_s) == (1.0, 1.172)
    assert phrase.word_offsets_s == (0.0, 0.049, 0.111)
    assert result.duration_s == 1.47


def test_each_paragraph_starts_when_the_audio_before_it_ends() -> None:
    takes = [Take(spoken("Uno."), audio_s=0.55), Take(spoken("Dos."))]

    result = timings(("Uno.", "Dos."), False, takes)

    assert [(p.start_s, p.end_s, p.paragraph) for p in result.phrases] == [
        (0.0, 0.4, 0),
        (0.55, 0.95, 1),
    ]
    assert result.duration_s == 1.25


def test_punctuation_before_the_first_word_is_left_out_of_the_phrase() -> None:
    (phrase,) = timings(("...Ya.",), False, [Take(spoken("...Ya."))]).phrases

    assert (phrase.text, phrase.start_s) == ("Ya.", 0.3)


@pytest.mark.parametrize(
    "take",
    [
        Take(Alignment((), (), ())),
        Take(spoken("Otro.")),
        Take(Alignment(tuple("Uno."), (0.0, 0.1), (0.1, 0.2))),
        Take(Alignment(("Un", "o", "."), (0.0, 0.1, 0.2), (0.1, 0.2, 0.3))),
        Take(Alignment(tuple("Uno."), (0.3, 0.1, 0.2, 0.3), (0.4, 0.4, 0.4, 0.4))),
        Take(spoken("Uno."), audio_s=float("nan")),
        Take(spoken("Uno."), audio_s=float("inf")),
        Take(spoken("Uno."), audio_s=-1),
    ],
)
def test_times_that_are_not_those_of_the_text_are_refused(take: Take) -> None:
    with pytest.raises(ValueError):
        timings(("Uno.",), False, [take])


def test_there_is_one_take_per_text() -> None:
    for paragraphs, single, takes in (
        (("Uno.", "Dos."), False, [Take(spoken("Uno."))]),
        (("Uno.",), True, []),
        ((), False, []),
        ((), True, [Take(spoken("x"))]),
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
        audio_s = pick.choice((None, at + 0.02, at / 2))
        takes.append(Take(Alignment(tuple(text), tuple(starts), tuple(ends)), audio_s))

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
    result = timings(("Sí.",), False, [Take(spoken("Sí."))])

    content = timings_bytes(result)

    assert content == timings_bytes(replace(result))
    assert content == (
        b'{\n  "duration_s": 0.6,\n  "phrase_split": "v1",\n  "phrases": [\n    {\n'
        b'      "end_s": 0.3,\n      "index": 0,\n      "paragraph": 0,\n      "start_s": 0.0,\n'
        b'      "text": "S\xc3\xad.",\n      "word_offsets_s": [\n        0.0\n      ]\n'
        b'    }\n  ],\n  "schema_version": 1\n}\n'
    )
    jsonschema.validate(json.loads(content), load("timings.schema.json"))
