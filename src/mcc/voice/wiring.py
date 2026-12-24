"""Builds the voice adapters. Only `cli` calls this, and no command does yet."""

import httpx

from mcc.integrations.api import release_grant, reserve_budget, resolve_credential, settle_grant
from mcc.voice.adapters.outbound.elevenlabs import ElevenLabs
from mcc.voice.application.speak import Speaker, SpeechOrder, Spoken


def _transport() -> httpx.BaseTransport | None:
    """The default one of `httpx`; tests put a fake server here."""
    return None


def speak(order: SpeechOrder) -> Spoken:
    return Speaker(
        resolve_credential,
        reserve_budget,
        ElevenLabs(_transport()),
        settle_grant,
        release_grant,
    ).speak(order)
