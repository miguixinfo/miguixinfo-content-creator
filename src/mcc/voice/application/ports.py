"""What asking for a voice needs from a provider."""

from decimal import Decimal
from typing import Protocol

from mcc.integrations.api import BudgetGrant, Credential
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


class VoiceCache(Protocol):
    def read(self, name: str, text: str) -> CachedVoice | None:
        """None if there is no entry; `VOICE_CACHE_INVALID` if it cannot be trusted."""
        ...

    def write(self, name: str, text: str, body: bytes) -> bool:
        """Adds the answer of the provider; False if the entry was there already."""
        ...
