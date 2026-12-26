"""Builds the voice adapters. Only `cli` calls this."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Final

import httpx
import typer

from mcc.integrations.api import (
    release_grant,
    reserve_budget,
    resolve_credential,
    settle_grant,
    spend_balance,
)
from mcc.media.api import audio_tool
from mcc.shared.api import CommandResult, HealthCheck, InstallHint, SchemaDocument
from mcc.voice.adapters.inbound.commands import script_app, voice_app
from mcc.voice.adapters.outbound.cache_files import FileVoiceCache
from mcc.voice.adapters.outbound.elevenlabs import ElevenLabs
from mcc.voice.adapters.outbound.review_file import read_review, review_bytes, review_schema
from mcc.voice.adapters.outbound.script_file import ScriptFile, parse_sheet, script_schema
from mcc.voice.adapters.outbound.sherpa import SherpaReviewer, review_model_probe
from mcc.voice.adapters.outbound.take_files import VoiceFolder
from mcc.voice.adapters.outbound.timings_file import read_timings, timings_bytes, timings_schema
from mcc.voice.application.health import ReviewModelCheck
from mcc.voice.application.ports import TakeReviewer, VoiceCache
from mcc.voice.application.review import Reviewers, ReviewTake
from mcc.voice.application.scripts import Scripts
from mcc.voice.application.speak import Speaker, SpeechOrder, Spoken
from mcc.voice.application.take import TakeOrder, TakeVoice, VideoState
from mcc.voice.domain.review import Review
from mcc.voice.domain.script import ScriptSheet
from mcc.voice.domain.speech import PROVIDER, UNIT, Speech
from mcc.voice.domain.timings import Timings
from mcc.workspace.api import (
    cache_folder,
    shared_folder,
    store_lock,
    video_folder,
    video_sheet,
)

# Longer than the deadline of one call to the provider, and than a video of several.
_TEXT_WAIT_S: Final = 360.0
_VIDEO_WAIT_S: Final = 900.0


def _transport() -> httpx.BaseTransport | None:
    """The default one of `httpx`; tests put a fake server here."""
    return None


def _reviewer() -> TakeReviewer:
    """sherpa-onnx with the model in `MCC_CACHE_DIR`; tests put a fake recogniser here."""
    return SherpaReviewer(cache_folder)


def health_checks() -> tuple[HealthCheck, ...]:
    """Profile `studio`: the model that listens to the takes."""
    install = InstallHint("scripts/bootstrap.sh", "scripts/bootstrap.sh")
    return (ReviewModelCheck(install, lambda: review_model_probe(cache_folder)),)


def speak(order: SpeechOrder, keep: Callable[[Speech], None] | None = None) -> Spoken:
    return Speaker(
        resolve_credential,
        reserve_budget,
        ElevenLabs(_transport()),
        settle_grant,
        release_grant,
    ).speak(order, keep)


def script_sheet(path: str, content: bytes) -> ScriptSheet:
    return parse_sheet(path, content)


def voice_timings(path: str, content: bytes) -> Timings:
    return read_timings(path, content)


def voice_review(path: str, content: bytes) -> Review:
    return read_review(path, content)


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
    def locate(project: str, video: str, writes: bool) -> str:
        return video_folder(project, video, writes=writes)

    def state(project: str, video: str) -> VideoState:
        sheet = video_sheet(project, video)
        return VideoState(sheet.status, sheet.closed, sheet.legacy_source is not None)

    def reviewers() -> Reviewers:
        return Reviewers(audio_tool(), _reviewer())

    def take(
        project_id: str, video_id: str, request_id: str, execute: bool, max_takes: int | None
    ) -> CommandResult:
        def cache(project: str, writes: bool) -> VoiceCache:
            return voice_cache(project, writes=writes)

        use_case = TakeVoice(
            ScriptFile(),
            locate,
            state,
            cache,
            speak,
            _lock,
            audio_tool(),
            VoiceFolder(),
            timings_bytes,
            reviewers(),
            review_bytes,
            lambda project: spend_balance(project, PROVIDER, UNIT),
        )
        return use_case.take(TakeOrder(project_id, video_id, request_id, execute, max_takes))

    def review(project_id: str, video_id: str, dry_run: bool) -> CommandResult:
        use_case = ReviewTake(
            ScriptFile(),
            locate,
            _lock,
            reviewers(),
            VoiceFolder(),
            read_timings,
            read_review,
            review_bytes,
        )
        return use_case.review(project_id, video_id, dry_run=dry_run)

    return voice_app(take, review)


def script_is_valid(folder: str) -> bool:
    return _scripts().is_valid(folder)


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (script_schema(), timings_schema(), review_schema())
