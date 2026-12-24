"""What asking for a voice needs from a provider."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from mcc.integrations.api import BudgetGrant, Credential
from mcc.media.api import Levelled
from mcc.shared.api import CommandError
from mcc.voice.domain.cache import CachedVoice
from mcc.voice.domain.speech import Speech, SpeechRequest


class SynthesisFailed(Exception):
    """A call with a granted cost that gave no voice, and what it may have cost."""

    def __init__(self, error: CommandError, *, charged: bool, cost: Decimal | None = None) -> None:
        super().__init__(str(error))
        self.error = error
        # Whether it may have been charged: False only if the provider did not get the
        # request or refused it.
        self.charged = charged
        # What the provider said it charged, if it did; with `charged`, it counts only if it is
        # more than what was reserved.
        self.cost = cost


class SpeechSynthesizer(Protocol):
    def synthesize(
        self,
        project_id: str,
        request: SpeechRequest,
        credential: Credential,
        grant: BudgetGrant,
    ) -> Speech:
        """One paid call, never repeated. There is no way to call without a grant.

        It spends the grant right before sending: a refusal of the gate propagates as it is
        and nothing is sent. After that, any failure is a `SynthesisFailed`.
        """
        ...


@dataclass(frozen=True)
class ReviewModel:
    name: str
    # The fingerprint of the model file.
    sha256: str


class TakeReviewer(Protocol):
    def require(self) -> ReviewModel:
        """Loads and tries the model; `REVIEW_UNAVAILABLE` if it cannot listen."""
        ...

    def hear(self, samples: bytes) -> str:
        """What a cut of audio says, hesitations included: 32-bit floats at 16,000 Hz."""
        ...


class AudioEngine(Protocol):
    """Decoding and levelling; samples are those of `mcc.media`."""

    def require(self) -> None:
        """Fails if it cannot work at all, tried on a signal of its own."""
        ...

    def decode(self, content: bytes) -> bytes: ...

    def level(self, samples: bytes) -> Levelled: ...

    def wav(self, samples: bytes) -> bytes: ...

    def listen(self, wav: bytes) -> bytes:
        """The samples of a WAV at 16,000 Hz, for a reviewer."""
        ...


class TakeFolder(Protocol):
    """Where the voice of a video is written: `voice/` of its folder."""

    def require_writable(self, folder: str) -> None: ...

    def write(self, folder: str, files: Mapping[str, bytes]) -> bool:
        """Puts those files there; False if all of them were already so."""
        ...

    def read(self, folder: str, name: str) -> bytes | None:
        """A file of `voice/`, or None if it is not there."""
        ...


class VoiceCache(Protocol):
    def require_writable(self) -> None:
        """Fails before anything is paid if a voice could not be stored."""
        ...

    def read(self, name: str, text: str) -> CachedVoice | None:
        """None if there is no entry; `VOICE_CACHE_INVALID` if it cannot be trusted."""
        ...

    def write(self, name: str, text: str, body: bytes) -> bool:
        """Adds the answer of the provider; False if the entry was there already."""
        ...
