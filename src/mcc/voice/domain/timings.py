"""When each phrase and word sounds (E04-REQ-02.6): a pure function of script and voice.

The rules are those of the current system (`voz_eleven`), to the last float operation:
another order of the same sums can round a time to another millisecond.
"""

from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import accumulate
from typing import Final

from mcc.voice.domain.cache import in_order
from mcc.voice.domain.script import PHRASE, single_take_text
from mcc.voice.domain.speech import Alignment

SAMPLE_RATE: Final = 44_100
_BYTES: Final = 4
# Kept of the audio before the first letter and after the last one.
_LEAD_S: Final = 0.04
_TRAIL_S: Final = 0.12
# The silence after every take, the last one too.
_PAUSE: Final = int(SAMPLE_RATE * 0.32)
# What stays on screen after that.
TAIL_S: Final = 0.3


@dataclass(frozen=True)
class Take:
    """The voice of one request. `samples` is the length of its decoded audio at 44,100 Hz."""

    alignment: Alignment
    samples: int


@dataclass(frozen=True)
class Phrase:
    index: int
    start_s: float
    end_s: float
    text: str
    paragraph: int
    # From the start of the phrase.
    word_offsets_s: tuple[float, ...]


@dataclass(frozen=True)
class Timings:
    duration_s: float
    phrases: tuple[Phrase, ...]


def phrase_texts(paragraphs: tuple[str, ...], single_take: bool) -> tuple[tuple[str, int], ...]:
    """Every phrase of a script and its paragraph, as `timings` cuts them: no voice needed."""
    texts = (single_take_text(paragraphs),) if single_take else paragraphs
    return tuple(
        (phrase, paragraph)
        for number, text in enumerate(texts)
        for phrase, _, paragraph in _cut(paragraphs, single_take, number, text)
    )


def _cut(
    paragraphs: tuple[str, ...], single_take: bool, number: int, text: str
) -> Iterator[tuple[str, int, int]]:
    """The phrases of the text of one take: each one, where it starts and its paragraph."""
    # Where the next paragraph starts in the text of a single take.
    next_paragraph = tuple(accumulate(len(paragraph) + 1 for paragraph in paragraphs))
    for found in PHRASE.finditer(text):
        phrase = found.group().strip()
        at = found.start() + found.group().index(phrase)
        yield phrase, at, bisect_right(next_paragraph, at) if single_take else number


def timings(paragraphs: tuple[str, ...], single_take: bool, takes: Sequence[Take]) -> Timings:
    """The takes are one per paragraph, one after another, or one for them all."""
    texts = (single_take_text(paragraphs),) if single_take else paragraphs
    if not paragraphs or len(takes) != len(texts):
        raise ValueError("there is not one voice for each text")
    phrases: list[Phrase] = []
    position = 0.0
    total = 0
    for number, (text, take) in enumerate(zip(texts, takes, strict=True)):
        _require(text, take)
        cut_from, first, last = _trim(text, take)
        length = last - first
        for phrase, at, paragraph in _cut(paragraphs, single_take, number, text):
            start, end, offsets = _phrase(take.alignment, text, phrase, at)
            phrases.append(
                Phrase(
                    len(phrases),
                    _time(position, start, cut_from),
                    _time(position, end, cut_from),
                    phrase,
                    paragraph,
                    offsets,
                )
            )
        position += length / SAMPLE_RATE + _PAUSE / SAMPLE_RATE
        total += length + _PAUSE
    return Timings(round(total / SAMPLE_RATE + TAIL_S, 2), tuple(phrases))


def voice_track(
    paragraphs: tuple[str, ...],
    single_take: bool,
    takes: Sequence[Take],
    sounds: Sequence[bytes],
) -> bytes:
    """The audio those times are of: each take trimmed, and a silence after it.

    `sounds` are the decoded samples of each take, 32-bit floats as bytes.
    """
    texts = (single_take_text(paragraphs),) if single_take else paragraphs
    pause = bytes(_PAUSE * _BYTES)
    track = bytearray()
    for text, take, sound in zip(texts, takes, sounds, strict=True):
        _require(text, take)
        if len(sound) != take.samples * _BYTES:
            raise ValueError("the audio is not as long as said")
        _, first, last = _trim(text, take)
        track += sound[first * _BYTES : last * _BYTES] + pause
    return bytes(track)


def _require(text: str, take: Take) -> None:
    alignment = take.alignment
    if not (
        any(char.isalnum() for char in text)
        and len(alignment.characters) == len(alignment.starts_s) == len(alignment.ends_s)
        and all(len(char) == 1 for char in alignment.characters)
        and "".join(alignment.characters) == text
        and in_order(alignment)
    ):
        raise ValueError("the times are not those of the text")
    if type(take.samples) is not int or take.samples < 0:
        raise ValueError("the length of the audio is not a number of samples")


def _trim(text: str, take: Take) -> tuple[float, int, int]:
    """The second the take is cut from, and the first and last sample that are left."""
    spoken = [place for place, char in enumerate(text) if char.isalnum()]
    cut_from = max(0, take.alignment.starts_s[spoken[0]] - _LEAD_S)
    cut_to = min(take.samples / SAMPLE_RATE, take.alignment.ends_s[spoken[-1]] + _TRAIL_S)
    first = min(int(cut_from * SAMPLE_RATE), take.samples)
    last = min(int(cut_to * SAMPLE_RATE), take.samples)
    return cut_from, first, max(first, last)


def _phrase(
    alignment: Alignment, text: str, phrase: str, at: int
) -> tuple[float, float, tuple[float, ...]]:
    """Start, end and word offsets, still in the time of the take."""
    words: list[float] = []
    end: float | None = None
    # Only a space separates words, and the second of two is a word too.
    for word in phrase.split(" "):
        spoken = [place for place in range(at, at + len(word)) if text[place].isalnum()]
        if spoken:
            end = alignment.ends_s[spoken[-1]]
            words.append(alignment.starts_s[spoken[0]])
        else:
            words.append(alignment.starts_s[at] if word else words[-1])
        at += len(word) + 1
    start = words[0]
    return start, end or words[-1], tuple(round(word - start, 3) for word in words)


def _time(position: float, at: float, cut_from: float) -> float:
    # A mark before the first letter falls in what was cut off: the current system gives it a
    # negative time, which shows the same as zero.
    return max(0.0, round(position + at - cut_from, 3))
