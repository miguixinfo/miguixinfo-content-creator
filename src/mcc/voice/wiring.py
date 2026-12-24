"""Builds the voice adapters. Only `cli` calls this; no command asks for a voice yet."""

import httpx
import typer

from mcc.integrations.api import release_grant, reserve_budget, resolve_credential, settle_grant
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.voice.adapters.inbound.commands import script_app
from mcc.voice.adapters.outbound.cache_files import FileVoiceCache
from mcc.voice.adapters.outbound.elevenlabs import ElevenLabs
from mcc.voice.adapters.outbound.script_file import ScriptFile, script_schema
from mcc.voice.adapters.outbound.timings_file import timings_schema
from mcc.voice.application.ports import VoiceCache
from mcc.voice.application.scripts import Scripts
from mcc.voice.application.speak import Speaker, SpeechOrder, Spoken
from mcc.workspace.api import shared_folder, video_folder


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


def voice_cache(project_id: str, *, writes: bool) -> VoiceCache:
    """The cache of the store, shared by its projects (AD-16, AD-29)."""
    return FileVoiceCache(shared_folder(project_id, "voice-cache", writes=writes))


def _scripts() -> Scripts:
    return Scripts(ScriptFile(), video_folder)


def script_commands() -> typer.Typer:
    def validate(project_id: str, video_id: str) -> CommandResult:
        return _scripts().validate(project_id, video_id)

    return script_app(validate)


def script_is_valid(folder: str) -> bool:
    return _scripts().is_valid(folder)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (script_schema(), timings_schema())
