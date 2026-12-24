"""Story 4.5, step 1: the comparison of a take with its phrases.

The expected values of `LEGACY` are what `revisar_voz.py` gave for these same synthetic
inputs, with a recogniser that answers the listed texts in turn and records how many samples
it was given each time.
"""

from array import array

import pytest

from mcc.voice.domain.review import (
    MISMATCH,
    MODEL_ALPHABET,
    SLOW_WORD,
    Finding,
    review,
    seed_of,
    sound,
    unwritable,
    words,
)
from mcc.voice.domain.timings import Phrase


def audio(*blocks: tuple[float, float]) -> bytes:
    """Square waves at 16,000 Hz: each block is its seconds and its amplitude."""
    samples = array("f")
    for seconds, amplitude in blocks:
        samples.extend(amplitude if i % 2 else -amplitude for i in range(round(seconds * 16_000)))
    return samples.tobytes()


def phrase(start: float, end: float, text: str, *offsets: float, number: int = 0) -> Phrase:
    return Phrase(number, start, end, text, 0, offsets)


def run(
    phrases: list[Phrase], sound_: bytes, *answers: str
) -> tuple[list[tuple[str, float, str | None]], list[int], tuple[Finding, ...]]:
    lengths: list[int] = []

    def hear(cut: bytes) -> str:
        lengths.append(len(cut) // 4)
        return answers[(len(lengths) - 1) % len(answers)]

    findings = review(phrases, sound_, hear)
    return [(f.kind, f.at_s, f.word) for f in findings], lengths, findings


ONE = [phrase(0.5, 1.3, "Uno, dos.", 0, 0.4)]
STEADY = audio((2, 0.5))
CUTS = [26200, 27800, 31000, 25240]
CONTEXTS = [43000, 43000, 43000]
THREE = [
    phrase(0.3, 0.9, "Uno.", 0),
    phrase(0.91, 1.6, "Dos.", 0, number=1),
    phrase(3.0, 3.5, "Tres.", 0, number=2),
]
THREE_CUTS = [
    *(21400, 22201, 23801, 20921, 41400, 57400, 75000),
    *(23640, 24440, 26040, 23160, 52600, 68600, 75000),
    *(21399, 23000, 26200, 20440, 43000, 59000, 75000),
]
LEGACY = {
    "first": (ONE, STEADY, ["uno dos"], [], CUTS[:1]),
    "nothing": (ONE, STEADY, [""], [(MISMATCH, 0.5, None)], CUTS + CONTEXTS),
    "context": (ONE, STEADY, ["x", "x", "x", "x", "y uno dos z"], [], [*CUTS, 43000]),
    "context3": (ONE, STEADY, ["x"] * 6 + ["uno dos"], [], CUTS + CONTEXTS),
    "fourth": (ONE, STEADY, ["x", "x", "x", "uno dos"], [], CUTS),
    "neighbours": (
        THREE,
        audio((4, 0.5)),
        ["x"],
        [
            (MISMATCH, 0.3, None),
            (SLOW_WORD, 0.3, "Uno."),
            (MISMATCH, 0.91, None),
            (SLOW_WORD, 0.91, "Dos."),
            (MISMATCH, 3.0, None),
        ],
        THREE_CUTS,
    ),
    "under": ([phrase(0, 0.41, "dos", 0)], audio((1, 0.5)), ["dos"], [], [19160]),
    "over": (
        [phrase(0, 0.42, "dos", 0)],
        audio((1, 0.5)),
        ["dos"],
        [(SLOW_WORD, 0.0, "dos")],
        [19320],
    ),
    "paused": (
        [phrase(0, 1.0, "dos", 0)],
        audio((0.3, 0.5), (0.6, 0.0149), (0.1, 0.5)),
        ["dos"],
        [],
        [27000],
    ),
    "loud pause": (
        [phrase(0, 1.0, "dos", 0)],
        audio((0.3, 0.5), (0.6, 0.0151), (0.1, 0.5)),
        ["dos"],
        [(SLOW_WORD, 0.0, "dos")],
        [27000],
    ),
}


@pytest.mark.parametrize("case", LEGACY)
def test_it_flags_and_cuts_as_the_current_reviewer(case: str) -> None:
    phrases, samples, answers, expected, cuts = LEGACY[case]

    found, lengths, _ = run(phrases, samples, *answers)

    assert (found, lengths) == (expected, cuts)


def test_a_repeated_syllable_an_added_word_and_a_stretched_word_are_three_findings() -> None:
    """E04-REQ-04 and 04.1."""
    phrases = [
        phrase(0.2, 0.9, "No te ha tocado.", 0, 0.15, 0.3, 0.45),
        phrase(1.0, 1.6, "Ya está aquí.", 0, 0.2, 0.4, number=1),
        phrase(1.7, 3.0, "Hola a todos.", 0, 0.9, 1.0, number=2),
    ]
    answers = {
        0: "no te ha po te ha tocado",
        1: "ya está pues aquí",
        2: "hola a todos",
    }
    current = [0]

    def hear(cut: bytes) -> str:
        return answers[current[0]]

    def of(number: int) -> tuple[Finding, ...]:
        current[0] = number
        return review(phrases[number : number + 1], audio((4, 0.5)), hear)

    repeated, added, stretched = of(0), of(1), of(2)

    assert [(f.kind, f.at_s, f.text) for f in repeated] == [(MISMATCH, 0.2, "No te ha tocado.")]
    assert set(repeated[0].heard) == {"no te ha po te ha tocado"} and len(repeated[0].heard) == 4
    assert [(f.kind, f.heard[0]) for f in added] == [(MISMATCH, "ya está pues aquí")]
    assert [(f.kind, f.word, f.at_s, f.heard) for f in stretched] == [
        (SLOW_WORD, "Hola", 1.7, ("hola a todos",))
    ]


@pytest.mark.parametrize(
    ("written", "heard"),
    [
        ("Husos.", "usos"),
        ("Eso son.", "esos son"),
        ("¿Año, canción?", "ano cancion"),
        ("Chico.", "chico"),
        ("Llama.", "lama"),
    ],
)
def test_what_sounds_the_same_is_clean(written: str, heard: str) -> None:
    """E04-REQ-04.3."""
    assert run([phrase(0.5, 0.9, written, 0)], STEADY, heard)[0][:1] in (
        [],
        [(SLOW_WORD, 0.5, written)],
    )
    assert sound(words(written)) == sound(words(heard))


@pytest.mark.parametrize(("written", "heard"), [("Chico.", "cico"), ("1969.", "mil"), ("Sí.", "")])
def test_what_sounds_different_is_not(written: str, heard: str) -> None:
    found = run([phrase(0.5, 0.9, written, 0)], STEADY, heard)[0]

    assert found[0][0] == MISMATCH


@pytest.mark.parametrize("written", ["Ω.", "h."])
def test_nothing_heard_never_stands_for_a_phrase_with_something_to_say(written: str) -> None:
    found = run([phrase(0.5, 0.9, written, 0)], STEADY, "")[0]

    assert found[0][0] == MISMATCH


def test_the_seed_of_each_take() -> None:
    assert [seed_of(None, take) for take in (1, 2, 3)] == [None, 1, 2]
    assert [seed_of(7, take) for take in (1, 2, 3)] == [7, 8, 9]
    assert [seed_of(0, take) for take in (1, 2)] == [0, 1]
    assert seed_of(2**32 - 1, 2) == 0


def test_a_word_added_at_an_edge_passes_by_its_context_as_in_the_current_reviewer() -> None:
    """E04-REQ-04.2: the second opinion only asks for the words of the phrase, together."""
    assert run([phrase(0.5, 0.9, "Vale.", 0)], STEADY, "vale pues")[0][:1] != [
        (MISMATCH, 0.5, None)
    ]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Mil novecientos cincuenta y seis.", ""),
        ("¿Qué pasó, Iñaki? ¡Pingüino, à bientôt, garçon!", ""),
        ("En 1956.", "1956"),
        ("El 1º, m² y ½.", "1º²½"),
        ("Straße.", "ß"),
    ],
)
def test_what_the_reviewer_cannot_write_is_found(text: str, found: str) -> None:
    assert unwritable(text) == found


def test_the_alphabet_of_the_model_has_no_digits() -> None:
    assert not any(char.isdigit() for char in MODEL_ALPHABET)
