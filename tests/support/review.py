"""A fake recogniser. It tells the takes apart by the pitch of their tone, so it keeps no
state: what it hears depends only on the audio it is given."""

from array import array
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise

from mcc.voice.application.ports import ReviewModel

MODEL = ReviewModel("fake-recogniser", "ab" * 32)
# The tone of the voice of each take: the first one, the second and the third.
PITCHES = (220, 440, 880)


def pitch(samples: bytes) -> int:
    """Which of `PITCHES` a cut at 16,000 Hz is, whatever its silence."""
    values = [value for value in array("f", samples) if abs(value) > 1e-3]
    signs = [value > 0 for value in values]
    changes = sum(a != b for a, b in pairwise(signs))
    hertz = changes / 2 / (len(values) / 16_000)
    return min(PITCHES, key=lambda known: abs(known - hertz))


@dataclass
class FakeReviewer:
    """`says` what is heard of a take, numbered from 1."""

    says: Callable[[int], str]
    heard: list[int] = field(default_factory=list)

    def require(self) -> ReviewModel:
        return MODEL

    def hear(self, samples: bytes) -> str:
        take = PITCHES.index(pitch(samples)) + 1
        self.heard.append(take)
        return self.says(take)
