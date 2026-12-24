"""`mcc voice review` (E04-REQ-04): listen to the take that is there and say what fails.

It reads the voice of a video and writes only `voice/review.json`. Nothing is paid.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from mcc.shared.api import (
    MANIFEST_INVALID,
    REVIEW_UNAVAILABLE,
    SCRIPT_INVALID,
    TAKE_NOT_FOUND,
    CommandError,
    CommandResult,
)
from mcc.voice.application.ports import AudioEngine, TakeFolder, TakeReviewer
from mcc.voice.application.scripts import ScriptSource
from mcc.voice.domain.review import (
    REVIEW_RATE,
    Finding,
    Review,
    review,
    seed_of,
    unwritable,
    words,
)
from mcc.voice.domain.timings import TAIL_S, Phrase, Timings

TIMINGS_NAME = "timings.json"
REVIEW_NAME = "review.json"
# Rounding of the duration to hundredths, and of the resampling.
_SAME_LENGTH_S = 0.02


def audio_name(take: int) -> str:
    return f"take-{take:02d}.wav"


@dataclass(frozen=True)
class Reviewers:
    """One take heard: what both `voice take` and `voice review` do with it."""

    audio: AudioEngine
    reviewer: TakeReviewer

    def review(
        self, take: int, seed: int | None, phrases: tuple[Phrase, ...], wav: bytes
    ) -> Review:
        heard = self.audio.listen(wav)
        model = self.reviewer.require()
        deaf = True

        def hear(cut: bytes) -> str:
            nonlocal deaf
            said = self.reviewer.hear(cut)
            deaf = deaf and not words(said)
            return said

        findings = review(phrases, heard, hear)
        # A recogniser that writes nothing would fail every take, and each one is paid.
        if deaf:
            raise CommandError(
                REVIEW_UNAVAILABLE,
                f"No se puede revisar la voz: el reconocedor no ha oído nada en ningún corte "
                f"de la toma {take}.",
                "Compruébalo con `mcc doctor --profile studio` y escucha el audio.",
            )
        return Review(take, seed, findings, model.name, model.sha256)


@dataclass(frozen=True)
class ReviewTake:
    source: ScriptSource
    # The folder of a video of a project; the last value says whether it will be written.
    locate: Callable[[str, str, bool], str]
    lock: Callable[[str, str], AbstractContextManager[None]]
    reviewers: Reviewers
    folder: TakeFolder
    read_timings: Callable[[str, bytes], Timings]
    read_review: Callable[[str, bytes], Review]
    review_bytes: Callable[[Review], bytes]

    def review(self, project_id: str, video_id: str, *, dry_run: bool) -> CommandResult:
        folder = self.locate(project_id, video_id, not dry_run)
        self.reviewers.audio.require()
        self.reviewers.reviewer.require()
        if dry_run:
            return self._review(video_id, folder, dry_run)
        with self.lock(project_id, f"video/{video_id}"):
            return self._review(video_id, folder, dry_run)

    def _review(self, video_id: str, folder: str, dry_run: bool) -> CommandResult:
        base = f"{folder.rstrip('/')}/voice"
        stored = self.folder.read(folder, REVIEW_NAME)
        last = None if stored is None else self.read_review(f"{base}/{REVIEW_NAME}", stored)
        take = 1 if last is None else last.take
        written = self.folder.read(folder, TIMINGS_NAME)
        wav = self.folder.read(folder, audio_name(take))
        if written is None or wav is None:
            raise CommandError(
                TAKE_NOT_FOUND,
                "El vídeo todavía no tiene una toma de voz que revisar.",
                "Genera la voz con `mcc voice take --execute`.",
                details={"path": base},
            )
        times = self.read_timings(f"{base}/{TIMINGS_NAME}", written)
        # A take made before the script refused them: it would never pass.
        for phrase in times.phrases:
            if unwritable(phrase.text):
                raise CommandError(
                    SCRIPT_INVALID,
                    f"La frase «{phrase.text}» tiene cifras o letras que el revisor de voz no "
                    "puede escribir; escríbelas con letras, como se dicen.",
                    "Corrige el guion y rehaz la voz con `mcc voice take --execute`.",
                    details={"path": f"{base}/{TIMINGS_NAME}", "phrase": phrase.index},
                )
        seconds = len(self.reviewers.audio.listen(wav)) / 4 / REVIEW_RATE
        if abs(seconds + TAIL_S - times.duration_s) > _SAME_LENGTH_S:
            raise CommandError(
                MANIFEST_INVALID,
                f"«{base}/{audio_name(take)}» no es el audio de esos tiempos.",
                "Rehaz la voz con `mcc voice take --execute`; lo pagado está en la caché.",
                details={"path": f"{base}/{audio_name(take)}"},
            )
        # The seed it was made with, even if the script has changed since.
        seed = last.seed if last is not None else seed_of(self.source.read(folder).seed, take)
        result = self.reviewers.review(take, seed, times.phrases, wav)
        changed = False
        if not dry_run:
            changed = self.folder.write(folder, {REVIEW_NAME: self.review_bytes(result)})
        data: dict[str, Any] = {
            "changed": changed,
            "video_id": video_id,
            "take": result.take,
            "seed": result.seed,
            "verdict": result.verdict,
            "findings": [finding_data(finding) for finding in result.findings],
            "reviewer": result.reviewer,
            "model_sha256": result.model_sha256,
            "path": None if dry_run else f"{base}/{REVIEW_NAME}",
        }
        return CommandResult(data=data, text=_text(result))


def finding_data(finding: Finding) -> dict[str, Any]:
    return {
        "phrase": finding.phrase,
        "text": finding.text,
        "kind": finding.kind,
        "at_s": finding.at_s,
        "heard": list(finding.heard),
        "word": finding.word,
    }


def said(finding: Finding) -> str:
    """One finding for people: the phrase, the second and what was heard."""
    where = f"segundo {finding.at_s:.2f}, «{finding.text}»"
    heard = " / ".join(f"«{text}»" for text in dict.fromkeys(finding.heard))
    if finding.word is None:
        return f"{where}: se oye {heard}"
    return f"{where}: «{finding.word}» dura demasiado; se oye {heard}"


def _text(result: Review) -> str:
    if not result.findings:
        return f"La toma {result.take} está limpia."
    lines = [said(finding) for finding in result.findings]
    return "\n".join([f"La toma {result.take} hay que revisarla:", *lines])
