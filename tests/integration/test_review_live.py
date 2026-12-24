"""Story 4.5: the real model on audio made here at no cost. Out of CI (`pytest -m live`).

It needs the extra `review`, the model in `MCC_CACHE_DIR` and `MCC_LIVE_VOICE`: the path of
a stored voice of the cache (a `.json` answer of the provider), which is only read.
"""

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from mcc.media.api import audio_tool
from mcc.voice.adapters.outbound.sherpa import (
    VOCABULARY_FILE,
    SherpaReviewer,
    model_folder,
)
from mcc.voice.domain.cache import read_entry
from mcc.voice.domain.review import MISMATCH, MODEL_ALPHABET, review
from mcc.voice.domain.script import PHRASE
from mcc.voice.domain.timings import Take, Timings, timings, voice_track
from mcc.workspace.api import cache_folder

pytestmark = pytest.mark.live


def test_the_recorded_alphabet_is_that_of_the_installed_model() -> None:
    # Checks the files against their fingerprints first.
    SherpaReviewer(cache_folder).require()
    tokens = (model_folder(cache_folder()) / VOCABULARY_FILE).read_text(encoding="utf-8")
    pieces = [line.rsplit(" ", 1)[0] for line in tokens.splitlines()]
    written = {char for piece in pieces if not piece.startswith("<") for char in piece}

    assert written - {"▁"} == set(MODEL_ALPHABET)


def test_a_repetition_is_named_by_the_real_model() -> None:
    entry = Path(os.environ["MCC_LIVE_VOICE"])
    document = json.loads(entry.read_bytes())
    text = "".join(document["alignment"]["characters"])
    voice = read_entry(entry.read_bytes(), text)
    audio, reviewer = audio_tool(), SherpaReviewer(cache_folder)
    samples = audio.decode(voice.audio)
    take = Take(voice.alignment, len(samples) // 4)
    times: Timings = timings((text,), False, [take])
    track = voice_track((text,), False, [take], [samples])
    heard = audio.listen(audio.wav(audio.level(track).samples))
    reviewer.require()

    clean = review(times.phrases, heard, reviewer.hear)
    # 0.8 s from inside the longest phrase, said twice: at an edge, the second opinion would
    # accept it, since the words of the phrase are still there together.
    index = max(range(len(times.phrases)), key=lambda i: len(times.phrases[i].text))
    start = int((times.phrases[index].start_s + 1) * 16_000) * 4
    again = heard[start : start + 12_800 * 4]
    doubled = heard[:start] + again + heard[start:]
    moved = [
        phrase
        if i < index
        else replace(phrase, start_s=phrase.start_s + 0.8 * (i > index), end_s=phrase.end_s + 0.8)
        for i, phrase in enumerate(times.phrases)
    ]
    found = review(moved, doubled, reviewer.hear)

    print(f"texto: {text}\nfrases: {len(PHRASE.findall(text))}")
    for name, findings in (("original", clean), ("repetido", found)):
        print(f"-- {name}: {len(findings)} hallazgos")
        for finding in findings:
            print(f"{finding.kind} {finding.at_s} «{finding.text}» oído: {finding.heard[0]!r}")
    assert index in [f.phrase for f in found if f.kind == MISMATCH]
    assert index not in [f.phrase for f in clean if f.kind == MISMATCH]
