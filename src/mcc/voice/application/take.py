"""`mcc voice take` (E04-REQ-02, 05 and 12): the voice of a video, paying only for what is new.

With `--execute` the order is: the tools and the reviewer (nothing is paid that cannot be
listened to), the script, every stored voice of every take that may be needed (a broken one
stops here), and then take by take: room to store, one paid call per missing text, each stored
before anything else, the audio, and its review. The first clean take is the voice. A take
that does not pass is kept and another is asked for with the next seed, at most `MAX_TAKES`
in all (E04-REQ-05); since each is in the cache, repeating the order pays nothing.

Two orders of one machine take turns for the same video and for the same text, so a text
is paid once.

A failure after paying says what this run spent. A voice that was paid and could not be
stored is said as such, and a copy of the answer is left in `voice/` if it can be.
"""

import hashlib
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from mcc.integrations.api import estimate_credits
from mcc.media.api import SAMPLE_RATE, AudioError, Levelled
from mcc.shared.api import (
    INTERNAL_ERROR,
    INVALID_TRANSITION,
    REVIEW_UNAVAILABLE,
    TAKE_REJECTED,
    VOICE_CACHE_INVALID,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.voice.application.ports import AudioEngine, TakeFolder, VoiceCache
from mcc.voice.application.review import (
    REVIEW_NAME,
    TIMINGS_NAME,
    Reviewers,
    audio_name,
    finding_data,
    said,
)
from mcc.voice.application.scripts import ScriptSource
from mcc.voice.application.speak import SpeechOrder, Spoken
from mcc.voice.domain.cache import CachedVoice, cache_key, entry_name
from mcc.voice.domain.review import CLEAN, MAX_TAKES, Review, seed_of
from mcc.voice.domain.script import VOICE_IDS, Script, speech_requests
from mcc.voice.domain.speech import Speech, SpeechRequest
from mcc.voice.domain.timings import Take, Timings, timings, voice_track

LOUDNESS_OFF_TARGET = "LOUDNESS_OFF_TARGET"
LEDGER_UNREADABLE = "LEDGER_UNREADABLE"
# Before the name of a paid answer that could not be stored in the cache.
RECOVERY_PREFIX = "unstored"


@dataclass(frozen=True)
class TakeOrder:
    project_id: str
    video_id: str
    # The one of this run: each paid call is asked for under it and its text.
    request_id: str
    execute: bool
    # What `--max-takes` said; None is the default, which depends on the video.
    max_takes: int | None = None


@dataclass(frozen=True)
class VideoState:
    """What the video says of whether, and how much, may be bought for it."""

    status: str
    # No status follows this one.
    closed: bool
    # Brought from the other system, where its owner already accepted its voice.
    imported: bool


# A video brought in buys no retake unless it is asked for.
IMPORTED_TAKES = 1


@dataclass(frozen=True)
class _Made:
    """A take put together: its audio, its times and what the review said of it."""

    wav: bytes
    times: Timings
    written: bytes
    levelled: Levelled
    review: Review


@dataclass(frozen=True)
class _Voice:
    cached: CachedVoice
    samples: bytes


@dataclass
class _Run:
    """What this run has paid so far, whatever happens next."""

    spent: Decimal = Decimal(0)
    paid: bool = False
    # Whether an audio written is not the one that was there, and the times and review that
    # were there before this run and the ones it left.
    new_audio: bool = False
    before: dict[str, bytes | None] = field(default_factory=dict)
    after: dict[str, bytes] = field(default_factory=dict)
    takes: list[_Made] = field(default_factory=list)
    warnings: list[WarningInfo] = field(default_factory=list)
    # The entry and the answer of a paid voice that the cache did not take.
    unstored: tuple[str, Speech] | None = None

    @property
    def changed(self) -> bool:
        """Whether something of the video or paid is not as before: a rejected order that is
        repeated writes each take again and leaves the same."""
        return (
            self.paid
            or self.new_audio
            or any(self.before[name] != content for name, content in self.after.items())
        )


@dataclass(frozen=True)
class TakeVoice:
    source: ScriptSource
    # The folder of a video of a project; the last value says whether it will be written.
    locate: Callable[[str, str, bool], str]
    state: Callable[[str, str], VideoState]
    cache: Callable[[str, bool], VoiceCache]
    # One paid call, which hands the answer to be stored before closing its cost.
    speak: Callable[[SpeechOrder, Callable[[Speech], None]], Spoken]
    # One turn of this machine under a name, asked in the name of a project.
    lock: Callable[[str, str], AbstractContextManager[None]]
    audio: AudioEngine
    folder: TakeFolder
    timings_bytes: Callable[[Timings], bytes]
    reviewers: Reviewers
    review_bytes: Callable[[Review], bytes]
    # What is left to spend on the voice in a project, None if unknown; writes nothing.
    balance: Callable[[str], dict[str, Any] | None]

    def take(self, order: TakeOrder) -> CommandResult:
        folder = self.locate(order.project_id, order.video_id, order.execute)
        # Before anything else: a closed video is planned and bought nothing.
        self._limit(order)
        if not order.execute:
            return self._plan_only(order, folder)
        self.audio.require()
        # Before anything is paid (E04-REQ-04.5).
        self.reviewers.reviewer.require()
        with self.lock(order.project_id, f"video/{order.video_id}"):
            return self._execute(order, folder)

    def _limit(self, order: TakeOrder) -> tuple[int, str | None]:
        """How many takes may be needed and, if the video lowered it, why."""
        state = self.state(order.project_id, order.video_id)
        if state.closed:
            raise CommandError(
                INVALID_TRANSITION,
                f"El vídeo «{order.video_id}» está en `{state.status}` y no admite voz: no se "
                "pide ni se paga nada.",
                "Crea otro vídeo con ese guion.",
                details={"from": state.status, "allowed": []},
            )
        if order.max_takes is not None:
            return order.max_takes, None
        if state.imported:
            return IMPORTED_TAKES, "imported_video"
        return MAX_TAKES, None

    def _plan_only(self, order: TakeOrder, folder: str) -> CommandResult:
        max_takes, reason = self._limit(order)
        script = self.source.read(folder)
        takes = _takes(script, max_takes)
        cache = self.cache(order.project_id, False)
        stored = {
            name for asked in takes for name, r in asked if cache.read(name, r.text) is not None
        }
        plan = _plan(takes, stored)
        plan["budget"], warnings = self._balance(order)
        why = ""
        if reason is not None:
            plan["max_takes_reason"] = reason
            why = (
                " Es un vídeo importado, con la voz ya aceptada: se cuenta una toma; para pagar "
                "más, `--max-takes`."
            )
        data = _data(order, script, plan, changed=False, spent=Decimal(0))
        text = (
            f"Primera toma: {plan['cached']} guardados y {plan['missing']} por pedir. Peor caso, "
            f"si hacen falta {max_takes} tomas: {plan['estimated_credits']} créditos como "
            f"mucho. Para hacerlo, `--execute`.{why}"
        )
        return CommandResult(data=data, text=text, warnings=warnings)

    def _balance(self, order: TakeOrder) -> tuple[dict[str, Any] | None, tuple[WarningInfo, ...]]:
        """None, with a warning, if it cannot be read: a plan, or a voice already stored, does
        not fail for it."""
        code = "ledger_unreadable"
        try:
            balance = self.balance(order.project_id)
        except CommandError as error:
            balance, code = None, error.code
        if balance is not None:
            return balance, ()
        message = (
            f"No se puede leer el libro de gasto ({code}): el saldo no se conoce. Míralo con "
            "`mcc budget status`."
        )
        return None, (WarningInfo(LEDGER_UNREADABLE, message),)

    def _execute(self, order: TakeOrder, folder: str) -> CommandResult:
        # Again with the turn: it may have been closed while waiting for it.
        max_takes, reason = self._limit(order)
        script = self.source.read(folder)
        takes = _takes(script, max_takes)
        cache = self.cache(order.project_id, True)
        # One entry per text and seed: a repeated paragraph is one voice.
        texts = {name: request for asked in takes for name, request in asked}
        voices: dict[str, _Voice] = {}
        # Every stored voice first: a broken one stops the order before anything is paid.
        try:
            for name, request in texts.items():
                if (found := cache.read(name, request.text)) is not None:
                    voices[name] = self._decoded(name, found, paid=False)
        except CommandError as error:
            raise _nothing_paid(error) from error
        plan = _plan(takes, set(voices))
        # As it was before this order asked for anything.
        plan["budget"], warnings = self._balance(order)
        if reason is not None:
            plan["max_takes_reason"] = reason
        run = _Run(warnings=list(warnings))
        try:
            for number, asked in enumerate(takes, start=1):
                missing = {name: request for name, request in asked if name not in voices}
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
                seed = seed_of(script.seed, number)
                made = self._assembled(script, number, seed, asked, voices)
                self._keep(folder, made, run)
                if made.review.verdict == CLEAN:
                    return self._deliver(order, folder, script, plan, run)
            raise _rejected(run.takes, max_takes)
        except Exception as error:
            if not run.paid and not run.takes and not isinstance(error, CommandError):
                raise
            # What was done before the failure is said: it stays.
            raise self._failed(order, folder, plan, run, error) from error

    def _keep(self, folder: str, made: _Made, run: _Run) -> None:
        """A take that was heard is left with its times and review, which name it, so that
        what is in `voice/` agrees at every moment."""
        audio = audio_name(made.review.take)
        record = {TIMINGS_NAME: made.written, REVIEW_NAME: self.review_bytes(made.review)}
        if not run.takes:
            run.before = {name: self._there(folder, name) for name in record}
        run.new_audio |= self._there(folder, audio) != made.wav
        # The review last.
        self.folder.write(folder, {audio: made.wav} | record)
        run.after = record
        run.takes.append(made)

    def _there(self, folder: str, name: str) -> bytes | None:
        try:
            return self.folder.read(folder, name)
        except CommandError:
            # Writing over it says why it cannot be.
            return None

    def _assembled(
        self,
        script: Script,
        number: int,
        seed: int | None,
        asked: list[tuple[str, SpeechRequest]],
        voices: dict[str, _Voice],
    ) -> _Made:
        takes = [
            Take(voices[name].cached.alignment, len(voices[name].samples) // 4) for name, _ in asked
        ]
        times = timings(script.paragraphs, script.single_take, takes)
        track = voice_track(
            script.paragraphs, script.single_take, takes, [voices[n].samples for n, _ in asked]
        )
        levelled = self.audio.level(track)
        wav = self.audio.wav(levelled.samples)
        review = self.reviewers.review(number, seed, times.phrases, wav)
        return _Made(wav, times, self.timings_bytes(times), levelled, review)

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
        elif run.paid and error.code == REVIEW_UNAVAILABLE:
            message = (
                f"{message} No se pide otra toma; en esta orden se han gastado "
                f"{_number(run.spent)} créditos, y lo pagado queda en la caché."
            )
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
            data={
                "changed": run.changed,
                "plan": plan,
                "spent_credits": _number(run.spent),
                "takes": [_summary(made.review) for made in run.takes],
            },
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
        plan: dict[str, Any],
        run: _Run,
    ) -> CommandResult:
        made = run.takes[-1]
        levelled, times, number = made.levelled, made.times, made.review.take
        if not levelled.on_target:
            found = levelled.loudness.integrated_lufs
            what = "no se puede medir" if found is None else f"queda en {found} LUFS"
            run.warnings.append(
                WarningInfo(LOUDNESS_OFF_TARGET, f"El volumen de la voz {what}; escúchala.")
            )
        base = f"{folder.rstrip('/')}/voice"
        data = _data(order, script, plan, changed=run.changed, spent=run.spent)
        data["audio"] = {
            "path": f"{base}/{audio_name(number)}",
            "sha256": hashlib.sha256(made.wav).hexdigest(),
            "duration_s": round(len(levelled.samples) / 4 / SAMPLE_RATE, 3),
            "lufs": levelled.loudness.integrated_lufs,
            "true_peak_db": levelled.loudness.true_peak_db,
        }
        data["timings"] = {
            "path": f"{base}/{TIMINGS_NAME}",
            "sha256": hashlib.sha256(made.written).hexdigest(),
            "duration_s": times.duration_s,
            "phrases": len(times.phrases),
        }
        data["takes"] = [_summary(taken.review) for taken in run.takes]
        data["review"] = {
            "path": f"{base}/{REVIEW_NAME}",
            "take": number,
            "seed": made.review.seed,
            "verdict": made.review.verdict,
            "reviewer": made.review.reviewer,
            "model_sha256": made.review.model_sha256,
        }
        text = (
            f"Voz lista en «{base}», toma {number}: {times.duration_s} s y {len(times.phrases)} "
            f"frases; {_number(run.spent)} créditos gastados ahora."
        )
        return CommandResult(data=data, text=text, warnings=_once(run.warnings), executed=True)


def _summary(review: Review) -> dict[str, Any]:
    return {
        "take": review.take,
        "seed": review.seed,
        "verdict": review.verdict,
        "findings": [finding_data(finding) for finding in review.findings],
    }


def _rejected(takes: list[_Made], max_takes: int) -> CommandError:
    """After the last take allowed: what fails, for the phrase to be changed (E04-REQ-05)."""
    findings = takes[-1].review.findings
    count = "La toma no pasa" if len(takes) == 1 else f"Ninguna de las {len(takes)} tomas pasa"
    more = "" if max_takes >= MAX_TAKES else f" o permite más tomas (hasta {MAX_TAKES})"
    return CommandError(
        TAKE_REJECTED,
        f"{count} la revisión. En la última fallan: {'; '.join(map(said, findings))}.",
        f"Cambia esas frases o la `seed` del guion{more}. Las tomas pagadas están guardadas: "
        "repetir la orden tal cual no gasta y da lo mismo.",
        details={"phrases": [finding_data(finding) for finding in findings]},
    )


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


def _takes(script: Script, max_takes: int) -> list[list[tuple[str, SpeechRequest]]]:
    """What each take that may be needed asks for: the whole voice with its seed."""
    takes = []
    for number in range(1, max_takes + 1):
        seeded = replace(script, seed=seed_of(script.seed, number))
        requests = speech_requests(seeded, VOICE_IDS[script.voice])
        takes.append([(entry_name(script.voice, request), request) for request in requests])
    return takes


def _plan(takes: list[list[tuple[str, SpeechRequest]]], stored: set[str]) -> dict[str, Any]:
    """What is stored and what would be paid; a repeated text counts once.

    `takes` lists the first one; the estimate is of the worst case, with all of them.
    """
    first: list[dict[str, Any]] = []
    counted: set[str] = set()
    total = missing = 0
    for number, asked in enumerate(takes):
        for index, (name, request) in enumerate(asked):
            credits = 0
            if name not in stored and name not in counted:
                credits = estimate_credits(request.text)
                counted.add(name)
                missing += number == 0
                total += credits
            if number == 0:
                first.append(
                    {
                        "index": index,
                        "characters": len(request.text),
                        "cached": name in stored,
                        "credits": credits,
                    }
                )
    return {
        "takes": first,
        "cached": sum(take["cached"] for take in first),
        "missing": missing,
        "max_takes": len(takes),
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
        "takes": [],
        "review": None,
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
