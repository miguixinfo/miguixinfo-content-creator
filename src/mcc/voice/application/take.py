"""`mcc voice take` (E04-REQ-02 and 12): the voice of a video, paying only for what is new.

With `--execute` the order is: the script, the tools, every stored voice (a broken one stops
here), room to store, and then one paid call per missing text, each stored before anything
else. Only when all of them are there are the audio and the times written.

Two orders of one machine take turns for the same video and for the same text, so a text
is paid once.
"""

import hashlib
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from mcc.integrations.api import estimate_credits
from mcc.media.api import SAMPLE_RATE, AudioError
from mcc.shared.api import VOICE_CACHE_INVALID, CommandError, CommandResult, WarningInfo
from mcc.voice.application.ports import AudioEngine, TakeFolder, VoiceCache
from mcc.voice.application.scripts import ScriptSource
from mcc.voice.application.speak import SpeechOrder, Spoken
from mcc.voice.domain.cache import CachedVoice, cache_key, entry_name
from mcc.voice.domain.script import VOICE_IDS, Script, speech_requests
from mcc.voice.domain.speech import Speech, SpeechRequest
from mcc.voice.domain.timings import Take, Timings, timings, voice_track

LOUDNESS_OFF_TARGET = "LOUDNESS_OFF_TARGET"
# Story 5 adds the takes with other seeds; until then there is one.
AUDIO_NAME = "take-01.wav"
TIMINGS_NAME = "timings.json"


@dataclass(frozen=True)
class TakeOrder:
    project_id: str
    video_id: str
    # The one of this run: each paid call is asked for under it and its text.
    request_id: str
    execute: bool


@dataclass(frozen=True)
class _Voice:
    cached: CachedVoice
    samples: bytes


@dataclass(frozen=True)
class TakeVoice:
    source: ScriptSource
    # The folder of a video of a project; the last value says whether it will be written.
    locate: Callable[[str, str, bool], str]
    cache: Callable[[str, bool], VoiceCache]
    # One paid call, which hands the answer to be stored before closing its cost.
    speak: Callable[[SpeechOrder, Callable[[Speech], None]], Spoken]
    # One turn of this machine under a name, asked in the name of a project.
    lock: Callable[[str, str], AbstractContextManager[None]]
    audio: AudioEngine
    folder: TakeFolder
    timings_bytes: Callable[[Timings], bytes]

    def take(self, order: TakeOrder) -> CommandResult:
        folder = self.locate(order.project_id, order.video_id, order.execute)
        if not order.execute:
            return self._plan_only(order, folder)
        self.audio.require()
        with self.lock(order.project_id, f"video/{order.video_id}"):
            return self._execute(order, folder)

    def _plan_only(self, order: TakeOrder, folder: str) -> CommandResult:
        script = self.source.read(folder)
        asked = _asked(script)
        cache = self.cache(order.project_id, False)
        stored = {name for name, r in asked if cache.read(name, r.text) is not None}
        plan = _plan(asked, stored)
        data = _data(order, script, plan, changed=False, spent=Decimal(0))
        text = (
            f"{plan['cached']} guardados y {plan['missing']} por pedir: "
            f"{plan['estimated_credits']} créditos como mucho. Para hacerlo, `--execute`."
        )
        return CommandResult(data=data, text=text)

    def _execute(self, order: TakeOrder, folder: str) -> CommandResult:
        script = self.source.read(folder)
        asked = _asked(script)
        cache = self.cache(order.project_id, True)
        # One entry per text: a repeated paragraph is one voice.
        texts = dict(asked)
        voices: dict[str, _Voice] = {}
        # Every stored voice first: a broken one stops the order before anything is paid.
        for name, request in texts.items():
            if (found := cache.read(name, request.text)) is not None:
                voices[name] = self._decoded(name, found, paid=False)
        plan = _plan(asked, set(voices))
        missing = {name: request for name, request in texts.items() if name not in voices}
        spent = Decimal(0)
        paid = False
        warnings: list[WarningInfo] = []
        try:
            if missing:
                cache.require_writable()
                self.folder.require_writable(folder)
            for name, request in missing.items():
                with self.lock(order.project_id, f"voice-cache/{name}"):
                    found = cache.read(name, request.text)
                    spoken = None
                    if found is None:
                        spoken = self._pay(order, cache, name, request)
                        paid = True
                        cost = spoken.speech.cost
                        spent += spoken.reserved if cost is None else cost
                        warnings += spoken.warnings
                        found = _read_back(cache, name, request.text)
                voices[name] = self._decoded(name, found, paid=spoken is not None)
            return self._deliver(order, folder, script, asked, voices, plan, spent, warnings, paid)
        except CommandError as error:
            # What was done before the failure is said: it stays.
            raise CommandError(
                error.code,
                error.message,
                error.hint,
                retryable=error.retryable,
                details=error.details,
                data={"changed": paid, "plan": plan, "spent_credits": _number(spent)},
            ) from error

    def _pay(
        self, order: TakeOrder, cache: VoiceCache, name: str, request: SpeechRequest
    ) -> Spoken:
        def keep(speech: Speech) -> None:
            cache.write(name, request.text, speech.body)

        request_id = f"{order.request_id}-{cache_key(request)}"
        return self.speak(SpeechOrder(order.project_id, order.video_id, request_id, request), keep)

    def _decoded(self, name: str, found: CachedVoice, *, paid: bool) -> _Voice:
        try:
            return _Voice(found, self.audio.decode(found.audio))
        except AudioError as error:
            raise _unusable(name, str(error), paid=paid) from error

    def _deliver(
        self,
        order: TakeOrder,
        folder: str,
        script: Script,
        asked: list[tuple[str, SpeechRequest]],
        voices: dict[str, _Voice],
        plan: dict[str, Any],
        spent: Decimal,
        warnings: list[WarningInfo],
        paid: bool,
    ) -> CommandResult:
        takes = [
            Take(voices[name].cached.alignment, len(voices[name].samples) // 4) for name, _ in asked
        ]
        times = timings(script.paragraphs, script.single_take, takes)
        track = voice_track(
            script.paragraphs, script.single_take, takes, [voices[n].samples for n, _ in asked]
        )
        levelled = self.audio.level(track)
        wav = self.audio.wav(levelled.samples)
        written = self.timings_bytes(times)
        changed = self.folder.write(folder, {AUDIO_NAME: wav, TIMINGS_NAME: written}) or paid
        if not levelled.on_target:
            found = levelled.loudness.integrated_lufs
            said = "no se puede medir" if found is None else f"queda en {found} LUFS"
            warnings.append(
                WarningInfo(LOUDNESS_OFF_TARGET, f"El volumen de la voz {said}; escúchala.")
            )
        base = f"{folder.rstrip('/')}/voice"
        data = _data(order, script, plan, changed=changed, spent=spent)
        data["audio"] = {
            "path": f"{base}/{AUDIO_NAME}",
            "sha256": hashlib.sha256(wav).hexdigest(),
            "duration_s": round(len(levelled.samples) / 4 / SAMPLE_RATE, 3),
            "lufs": levelled.loudness.integrated_lufs,
            "true_peak_db": levelled.loudness.true_peak_db,
        }
        data["timings"] = {
            "path": f"{base}/{TIMINGS_NAME}",
            "sha256": hashlib.sha256(written).hexdigest(),
            "duration_s": times.duration_s,
            "phrases": len(times.phrases),
        }
        text = (
            f"Voz lista en «{base}»: {times.duration_s} s y {len(times.phrases)} frases; "
            f"{_number(spent)} créditos gastados ahora."
        )
        # A warning of every paid call is said once.
        once = tuple({(w.code, w.message): w for w in warnings}.values())
        return CommandResult(data=data, text=text, warnings=once, executed=True)


def _asked(script: Script) -> list[tuple[str, SpeechRequest]]:
    requests = speech_requests(script, VOICE_IDS[script.voice])
    return [(entry_name(script.voice, request), request) for request in requests]


def _plan(asked: list[tuple[str, SpeechRequest]], stored: set[str]) -> dict[str, Any]:
    """What is stored and what would be paid; a repeated text counts once."""
    takes: list[dict[str, Any]] = []
    counted: set[str] = set()
    total = missing = 0
    for index, (name, request) in enumerate(asked):
        credits = 0
        if name not in stored and name not in counted:
            credits = estimate_credits(request.text)
            counted.add(name)
            missing += 1
            total += credits
        takes.append(
            {
                "index": index,
                "characters": len(request.text),
                "cached": name in stored,
                "credits": credits,
            }
        )
    return {
        "takes": takes,
        "cached": sum(take["cached"] for take in takes),
        "missing": missing,
        "estimated_credits": total,
    }


def _data(
    order: TakeOrder,
    script: Script,
    plan: dict[str, Any],
    *,
    changed: bool,
    spent: Decimal,
) -> dict[str, Any]:
    return {
        "changed": changed,
        "video_id": order.video_id,
        "voice": script.voice,
        "single_take": script.single_take,
        "plan": plan,
        "spent_credits": _number(spent),
        "audio": None,
        "timings": None,
    }


def _read_back(cache: VoiceCache, name: str, text: str) -> CachedVoice:
    """What was just stored, under the rules of the cache."""
    try:
        found = cache.read(name, text)
    except CommandError as error:
        raise _unusable(name, error.message, paid=True) from error
    if found is None:
        raise _unusable(name, "no está en la caché", paid=True)
    return found


def _unusable(name: str, reason: str, *, paid: bool) -> CommandError:
    done = (
        "Se ha pagado y guardado tal como llegó: no se vuelve a pedir."
        if paid
        else "No se ha pagado ni cambiado nada."
    )
    return CommandError(
        VOICE_CACHE_INVALID,
        f"La voz guardada «{name}» no sirve: {reason}",
        f"{done} Revisa el archivo de `shared/voice-cache/` antes de apartarlo a mano.",
        details={"entry": name},
    )


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)
