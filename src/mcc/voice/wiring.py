"""Builds the voice adapters. Only `cli` calls this."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Final

import httpx
import typer

from mcc.integrations.api import release_grant, reserve_budget, resolve_credential, settle_grant
from mcc.media.api import audio_tool
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.voice.adapters.inbound.commands import script_app, voice_app
from mcc.voice.adapters.outbound.cache_files import FileVoiceCache
from mcc.voice.adapters.outbound.elevenlabs import ElevenLabs
from mcc.voice.adapters.outbound.script_file import ScriptFile, script_schema
from mcc.voice.adapters.outbound.take_files import VoiceFolder
from mcc.voice.adapters.outbound.timings_file import timings_bytes, timings_schema
from mcc.voice.application.ports import VoiceCache
from mcc.voice.application.scripts import Scripts
from mcc.voice.application.speak import Speaker, SpeechOrder, Spoken
from mcc.voice.application.take import TakeOrder, TakeVoice
from mcc.voice.domain.speech import Speech
from mcc.workspace.api import shared_folder, store_lock, video_folder

# Longer than the deadline of one call to the provider, and than a video of several.
_TEXT_WAIT_S: Final = 360.0
_VIDEO_WAIT_S: Final = 900.0


def _transport() -> httpx.BaseTransport | None:
    """The default one of `httpx`; tests put a fake server here."""
    return None


def speak(order: SpeechOrder, keep: Callable[[Speech], None] | None = None) -> Spoken:
    return Speaker(
        resolve_credential,
        reserve_budget,
        ElevenLabs(_transport()),
        settle_grant,
        release_grant,
    ).speak(order, keep)


def voice_cache(project_id: str, *, writes: bool) -> VoiceCache:
    """The cache of the store, shared by its projects (AD-16, AD-29)."""
    return FileVoiceCache(shared_folder(project_id, "voice-cache", writes=writes))


def _scripts() -> Scripts:
    return Scripts(ScriptFile(), video_folder)


def script_commands() -> typer.Typer:
    def validate(project_id: str, video_id: str) -> CommandResult:
        return _scripts().validate(project_id, video_id)

    return script_app(validate)


def _lock(project_id: str, name: str) -> AbstractContextManager[None]:
    wait = _VIDEO_WAIT_S if name.startswith("video/") else _TEXT_WAIT_S
    return store_lock(project_id, name, timeout=wait)


def voice_commands() -> typer.Typer:
    def take(project_id: str, video_id: str, request_id: str, execute: bool) -> CommandResult:
        def locate(project: str, video: str, writes: bool) -> str:
            return video_folder(project, video, writes=writes)

        def cache(project: str, writes: bool) -> VoiceCache:
            return voice_cache(project, writes=writes)

        use_case = TakeVoice(
            ScriptFile(),
            locate,
            cache,
            speak,
            _lock,
            audio_tool(),
            VoiceFolder(),
            timings_bytes,
        )
        return use_case.take(TakeOrder(project_id, video_id, request_id, execute))

    return voice_app(take)


def script_is_valid(folder: str) -> bool:
    return _scripts().is_valid(folder)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (script_schema(), timings_schema())
