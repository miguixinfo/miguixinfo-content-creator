"""Listening to a take, phrase by phrase (E04-REQ-04): a pure function of the phrases, their
audio and what a recogniser says it hears.

The rules, margins and thresholds are those of the current reviewer (`revisar_voz.py`);
changing any of them is another pull request (AD-28). The recogniser is asked for cuts of the
audio, as it is there: each margin is another cut.
"""

import math
import re
import unicodedata
from array import array
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from mcc.voice.domain.timings import Phrase

REVIEW_RATE: Final = 16_000
# No text is paid for more than this many times in one order (E04-REQ-05).
MAX_TAKES: Final = 3
MISMATCH: Final = "mismatch"
SLOW_WORD: Final = "slow_word"
CLEAN: Final = "clean"
TO_REVIEW: Final = "review"
_BYTES: Final = 4
# Silence around every cut, in samples: the model invents something if it starts on the voice.
_LEAD: Final = 3_000
_TRAIL: Final = 8_000
# A phrase fails only if it fails with all of these margins, in seconds.
_MARGINS: Final = (0.05, 0.1, 0.2, 0.02)
# The second opinion: the phrase inside what surrounds it.
_CONTEXTS: Final = (1, 2, 4)
# A word is slow past this many seconds per character, plus the base.
_PER_CHARACTER: Final = 0.085
_BASE: Final = 0.16
# A window of 10 ms is silent below this part of the loudest sample of the take.
_WINDOW: Final = 160
_WINDOW_S: Final = 0.01
_QUIET: Final = 0.03
_SEED_RANGE: Final = 2**32
# Every character of the `tokens.txt` of the pinned model (its SHA-256 is in the sherpa
# adapter; a `live` test compares both). There are no digits.
MODEL_ALPHABET: Final = ",.?¿ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzÁÉÍÑÓÚÜáéíñóúü"

# What a cut of samples (32-bit floats at `REVIEW_RATE`) sounds like.
Hear = Callable[[bytes], str]


@dataclass(frozen=True)
class Finding:
    phrase: int
    text: str
    kind: str
    # Where the phrase starts, or the slow word.
    at_s: float
    # What was heard of the phrase, with each margin that was tried.
    heard: tuple[str, ...]
    word: str | None = None


@dataclass(frozen=True)
class Review:
    """The verdict on one take, and who gave it."""

    take: int
    seed: int | None
    findings: tuple[Finding, ...]
    reviewer: str
    model_sha256: str

    @property
    def verdict(self) -> str:
        return TO_REVIEW if self.findings else CLEAN


def seed_of(script_seed: int | None, take: int) -> int | None:
    """The first take uses the seed of the script, or none; each next one adds one."""
    if take == 1:
        return script_seed
    return ((script_seed or 0) + take - 1) % _SEED_RANGE


def words(text: str) -> list[str]:
    """Lower case, without accents or signs: `ñ` is `n`."""
    plain = "".join(
        char
        for char in unicodedata.normalize("NFD", text.lower())
        if unicodedata.category(char) != "Mn"
    )
    return re.sub(r"[^a-z0-9 ]", " ", plain).split()


# Its letters as they are compared.
_WRITABLE: Final = frozenset("".join(words(MODEL_ALPHABET)))


def unwritable(text: str) -> str:
    """The letters and figures of a phrase that the reviewer can never hear back: a phrase
    with any of them does not pass, whatever the voice says."""
    found = []
    for char in unicodedata.normalize("NFC", text):
        plain = "".join(words(char))
        if char.isalnum() and not (plain and _WRITABLE.issuperset(plain)):
            found.append(char)
    return "".join(found)


def sound(found: Sequence[str]) -> str:
    """The same to the ear: no `h`, no doubled letters, not even between words."""
    joined = "".join(found).replace("ch", "C").replace("h", "")
    return re.sub(r"(.)\1+", r"\1", joined)


def review(phrases: Sequence[Phrase], samples: bytes, hear: Hear) -> tuple[Finding, ...]:
    """What does not match and which words are too slow, in the order of the phrases."""
    values = array("f", samples)
    seconds = len(values) / REVIEW_RATE
    loudest = max(map(abs, values), default=0.0)

    def heard(start: float, end: float) -> str:
        cut = samples[int(start * REVIEW_RATE) * _BYTES : int(end * REVIEW_RATE) * _BYTES]
        return hear(bytes(_LEAD * _BYTES) + cut + bytes(_TRAIL * _BYTES))

    findings: list[Finding] = []
    for number, phrase in enumerate(phrases):
        start, end = phrase.start_s, phrase.end_s
        before = phrases[number - 1].end_s if number else 0
        after = phrases[number + 1].start_s if number + 1 < len(phrases) else seconds
        expected = words(phrase.text)
        # Nothing heard never stands for a phrase that has something to say, even if none of
        # it is left after normalising.
        speaks = any(char.isalnum() for char in phrase.text)
        said: list[str] = []
        for margin in _MARGINS:
            first = max(0, start - margin, min(before + 0.02, start))
            last = min(end + margin + 0.05, max(after - 0.02, end))
            said.append(heard(first, last))
            found = words(said[-1])
            if sound(found) == sound(expected) and (found or not speaks):
                break
        else:
            wanted = f" {' '.join(expected)} "
            for margin in _CONTEXTS:
                found = words(heard(max(0, start - margin), end + margin))
                if wanted in f" {' '.join(found)} " and (found or not speaks):
                    break
            else:
                findings.append(Finding(number, phrase.text, MISMATCH, start, tuple(said)))
        findings += _slow(number, phrase, values, loudest, tuple(said))
    return tuple(findings)


def _slow(
    number: int, phrase: Phrase, values: array[float], loudest: float, said: tuple[str, ...]
) -> list[Finding]:
    """Words much longer than their letters ask for: they tend to hide a repetition or a
    doubt. Silence inside the word is a pause, and is taken off."""
    offsets = phrase.word_offsets_s
    ends = (*offsets[1:], phrase.end_s - phrase.start_s)
    found = []
    # As many as there are of both: a phrase with two spaces has one more offset.
    for word, start, end in zip(phrase.text.split(), offsets, ends, strict=False):
        first = int((phrase.start_s + start) * REVIEW_RATE)
        cut = values[first : int((phrase.start_s + end) * REVIEW_RATE)]
        pause = _WINDOW_S * sum(
            _rms(cut[at : at + _WINDOW]) < _QUIET * loudest
            for at in range(0, max(1, len(cut) - _WINDOW), _WINDOW)
        )
        if end - start - pause > _PER_CHARACTER * len(word) + _BASE:
            at_s = round(phrase.start_s + start, 3)
            found.append(Finding(number, phrase.text, SLOW_WORD, at_s, said, word))
    return found


def _rms(window: array[float]) -> float:
    # A window with nothing in it is not silent.
    if not window:
        return math.inf
    return math.sqrt(math.fsum(value * value for value in window) / len(window))
