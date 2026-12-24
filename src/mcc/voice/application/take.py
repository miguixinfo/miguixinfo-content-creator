"""`mcc voice take` (E04-REQ-02 and 12): the voice of a video, paying only for what is new.

With `--execute` the order is: the script, the tools, every stored voice (a broken one stops
here), room to store, and then one paid call per missing text, each stored before anything
else. Only when all of them are there are the audio and the times written.

Two orders of one machine take turns for the same video and for the same text, so a text
is paid once.

A failure after paying says what this run spent. A voice that was paid and could not be
stored is said as such, and a copy of the answer is left in `voice/` if it can be.
"""

import hashlib
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from mcc.integrations.api import estimate_credits
from mcc.media.api import SAMPLE_RATE, AudioError
from mcc.shared.api import (
    INTERNAL_ERROR,
    VOICE_CACHE_INVALID,
    CommandError,
    CommandResult,
    WarningInfo,
)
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
# Before the name of a paid answer that could not be stored in the cache.
RECOVERY_PREFIX = "unstored"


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


@dataclass
class _Run:
    """What this run has paid so far, whatever happens next."""

    spent: Decimal = Decimal(0)
    paid: bool = False
    warnings: list[WarningInfo] = field(default_factory=list)
    # The entry and the answer of a paid voice that the cache did not take.
    unstored: tuple[str, Speech] | None = None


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
        try:
            for name, request in texts.items():
                if (found := cache.read(name, request.text)) is not None:
                    voices[name] = self._decoded(name, found, paid=False)
        except CommandError as error:
            raise _nothing_paid(error) from error
        plan = _plan(asked, set(voices))
        missing = {name: request for name, request in texts.items() if name not in voices}
        run = _Run()
        try:
            if missing:
                cache.require_writable()
                self.folder.require_writable(folder)
            for name, request in missing.items():
                with self.lock(order.project_id, f"voice-cache/{name}"):
                    found = cache.read(name, request.text)
                    bought = found is None
                    if found is None:
                        self._pay(order, cache, name, request, run)
                        found = _read_back(cache, name, request.text)
                voices[name] = self._decoded(name, found, paid=bought)
            return self._deliver(order, folder, script, asked, voices, plan, run)
        except Exception as error:
            if not run.paid and not isinstance(error, CommandError):
                raise
            # What was done before the failure is said: it stays.
            raise self._failed(order, folder, plan, run, error) from error

    def _pay(
        self, order: TakeOrder, cache: VoiceCache, name: str, request: SpeechRequest, run: _Run
    ) -> None:
        def keep(speech: Speech) -> None:
            run.paid = True
            # Without a cost in the answer, what was reserved counts.
            cost = speech.cost
            run.spent += Decimal(estimate_credits(request.text)) if cost is None else cost
            try:
                cache.write(name, request.text, speech.body)
            except Exception:
                run.unstored = (name, speech)
                raise

        request_id = f"{order.request_id}-{cache_key(request)}"
        spoken = self.speak(
            SpeechOrder(order.project_id, order.video_id, request_id, request), keep
        )
        run.warnings += spoken.warnings

    def _failed(
        self,
        order: TakeOrder,
        folder: str,
        plan: dict[str, Any],
        run: _Run,
        error: Exception,
    ) -> CommandError:
        """The error of a run that stops half way, with what it paid and was warned of."""
        if isinstance(error, CommandError):
            if not run.paid:
                error = _nothing_paid(error)
        else:
            logging.getLogger("mcc").error("Error interno", exc_info=error)
            error = CommandError(
                INTERNAL_ERROR, "Error interno.", "Revisa el registro antes de repetir."
            )
        message, hint, retryable = error.message, error.hint, error.retryable
        details = dict(error.details)
        if run.unstored is not None:
            name, speech = run.unstored
            path = self._save_aside(order, folder, name, speech)
            if path is None:
                copy = "No se ha podido dejar una copia de la respuesta."
            else:
                details["recovery_path"] = path
                copy = (
                    f"Hay una copia de la respuesta en «{path}»: si la pones como "
                    f"`shared/voice-cache/{name}` no se vuelve a pagar."
                )
            message = f"{message} La voz «{name}» está pagada y no guardada."
            hint = f"Pagada y no guardada; repetirla la vuelve a pagar. {copy} {hint}"
            retryable = False
        elif run.paid:
            hint = f"{hint} En esta orden ya se han gastado {_number(run.spent)} créditos."
        if warnings := _once(run.warnings):
            hint = " ".join([hint, *(warning.message for warning in warnings)])
            codes = [*details.get("warnings", []), *(warning.code for warning in warnings)]
            details["warnings"] = list(dict.fromkeys(codes))
        return CommandError(
            error.code,
            message,
            hint,
            retryable=retryable,
            details=details,
            data={"changed": run.paid, "plan": plan, "spent_credits": _number(run.spent)},
        )

    def _save_aside(self, order: TakeOrder, folder: str, name: str, speech: Speech) -> str | None:
        """Last resort for a paid answer: a file of its own in `voice/` of the video."""
        copy = f"{RECOVERY_PREFIX}-{order.request_id}-{name}"
        try:
            self.folder.write(folder, {copy: speech.body})
        except (CommandError, OSError):
            return None
        return f"{folder.rstrip('/')}/voice/{copy}"

    def _decoded(self, name: str, found: CachedVoice, *, paid: bool) -> _Voice:
        try:
            samples = self.audio.decode(found.audio)
        except AudioError as error:
            raise _unusable(name, str(error), paid=paid) from error
        # A cut MP3 still decodes, and its times would run into the next take.
        if len(samples) / 4 / SAMPLE_RATE < found.alignment.ends_s[-1]:
            raise _unusable(name, "el audio es más corto que sus tiempos", paid=paid)
        return _Voice(found, samples)

    def _deliver(
        self,
        order: TakeOrder,
        folder: str,
        script: Script,
        asked: list[tuple[str, SpeechRequest]],
        voices: dict[str, _Voice],
        plan: dict[str, Any],
        run: _Run,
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
        changed = self.folder.write(folder, {AUDIO_NAME: wav, TIMINGS_NAME: written}) or run.paid
        if not levelled.on_target:
            found = levelled.loudness.integrated_lufs
            said = "no se puede medir" if found is None else f"queda en {found} LUFS"
            run.warnings.append(
                WarningInfo(LOUDNESS_OFF_TARGET, f"El volumen de la voz {said}; escúchala.")
            )
        base = f"{folder.rstrip('/')}/voice"
        data = _data(order, script, plan, changed=changed, spent=run.spent)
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
            f"{_number(run.spent)} créditos gastados ahora."
        )
        return CommandResult(data=data, text=text, warnings=_once(run.warnings), executed=True)


def _once(warnings: list[WarningInfo]) -> tuple[WarningInfo, ...]:
    """A warning of every paid call is said once."""
    return tuple({(w.code, w.message): w for w in warnings}.values())


def _nothing_paid(error: CommandError) -> CommandError:
    """Only for a run that has received no voice: then a stored one costs nothing to refuse."""
    if error.code != VOICE_CACHE_INVALID:
        return error
    return CommandError(
        error.code,
        error.message,
        f"No se ha pagado ni cambiado nada. {error.hint}",
        retryable=error.retryable,
        details=error.details,
    )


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
    done = "Se ha pagado y guardado tal como llegó: no se vuelve a pedir. " if paid else ""
    return CommandError(
        VOICE_CACHE_INVALID,
        f"La voz guardada «{name}» no sirve: {reason}",
        f"{done}Revisa el archivo de `shared/voice-cache/` antes de apartarlo a mano.",
        details={"entry": name},
    )


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)
