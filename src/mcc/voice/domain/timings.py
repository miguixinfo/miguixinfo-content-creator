"""When each phrase and word sounds (E04-REQ-02.6): a pure function of script and voice."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from mcc.voice.domain.cache import in_order
from mcc.voice.domain.script import PHRASE, single_take_text
from mcc.voice.domain.speech import Alignment

# What stays on screen after the voice ends, as the current system does.
TAIL_S: Final = 0.3


@dataclass(frozen=True)
class Take:
    """The voice of one request. `audio_s` is the measured length of its audio; without it,
    its last character is taken as the end."""

    alignment: Alignment
    audio_s: float | None = None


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


def timings(paragraphs: tuple[str, ...], single_take: bool, takes: Sequence[Take]) -> Timings:
    """The takes are one per paragraph, one after another, or one for them all."""
    texts = (single_take_text(paragraphs),) if single_take else paragraphs
    if not paragraphs or len(takes) != len(texts):
        raise ValueError("there is not one voice for each text")
    phrases: list[Phrase] = []
    offset = 0.0
    paragraph = 0
    for text, take in zip(texts, takes, strict=True):
        alignment = take.alignment
        _require(text, take)
        at = 0
        # In a single take, the paragraphs that share it; otherwise just this one.
        for piece in paragraphs if single_take else (text,):
            for found in PHRASE.finditer(piece):
                phrases.append(
                    _phrase(
                        alignment, offset, at, found.group(), len(phrases), paragraph, found.start()
                    )
                )
            paragraph += 1
            at += len(piece) + 1
        offset += max(take.audio_s or 0.0, alignment.ends_s[-1])
    return Timings(round(offset + TAIL_S, 2), tuple(phrases))


def _require(text: str, take: Take) -> None:
    alignment = take.alignment
    if not (
        text
        and len(alignment.characters) == len(alignment.starts_s) == len(alignment.ends_s)
        and all(len(char) == 1 for char in alignment.characters)
        and "".join(alignment.characters) == text
        and in_order(alignment)
    ):
        raise ValueError("the times are not those of the text")
    audio_s = take.audio_s
    if audio_s is not None and not 0 <= audio_s < float("inf"):
        raise ValueError("the length of the audio is not a time")


def _phrase(
    alignment: Alignment,
    offset: float,
    paragraph_at: int,
    found: str,
    index: int,
    paragraph: int,
    found_at: int,
) -> Phrase:
    text = found.strip()
    first = paragraph_at + found_at + len(found) - len(found.lstrip())
    start = alignment.starts_s[first]
    end = alignment.ends_s[first + len(text) - 1]
    words = [first] + [
        first + place
        for place in range(1, len(text))
        if text[place - 1].isspace() and not text[place].isspace()
    ]
    return Phrase(
        index,
        round(offset + start, 3),
        round(offset + end, 3),
        text,
        paragraph,
        tuple(round(alignment.starts_s[word] - start, 3) for word in words),
    )
