"""AD-16 and E04-REQ-02.1, 02.2, 02.4: the key of the voice cache and what is trusted in it."""

import base64
import hashlib
import json
import multiprocessing
import os
import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError
from mcc.voice.adapters.outbound import cache_files
from mcc.voice.adapters.outbound.cache_files import FileVoiceCache
from mcc.voice.domain.cache import BrokenEntry, cache_key, entry_name, read_entry
from mcc.voice.domain.script import Script, speech_requests
from mcc.voice.domain.speech import SpeechRequest
from tests.support.elevenlabs import AUDIO, body

QUESTION = "¿Qué pasaría si la Luna cayera?"
SETTINGS: dict[str, bool | int | float] = {
    "stability": 0.6,
    "similarity_boost": 0.5,
    "style": 0,
    "use_speaker_boost": True,
    "speed": 1.05,
}
PLAIN = SpeechRequest("Hola, mundo.", "VOZ_DE_PRUEBA", "eleven_multilingual_v2")
FULL = SpeechRequest(QUESTION, "VOZ_DE_PRUEBA", "eleven_multilingual_v2", SETTINGS, 2)


@pytest.mark.parametrize(
    ("request_", "key"),
    [
        (PLAIN, "d79808495a13e81b"),
        (FULL, "a873b4c0f6fd9a3d"),
        (replace(FULL, voice_settings=SETTINGS | {"style": 0.0}), "dfac762925fd7086"),
    ],
)
def test_the_three_fixed_keys(request_: SpeechRequest, key: str) -> None:
    assert cache_key(request_) == key
    assert entry_name("tony", request_) == f"tony-{key}.json"


def test_the_key_is_the_formula_of_the_current_system() -> None:
    written = (
        '["VOZ_DE_PRUEBA", {"model_id": "eleven_multilingual_v2", '
        '"text": "\\u00bfQu\\u00e9?", "voice_settings": {"a": true, "b": 1}}]'
    )
    request = replace(PLAIN, text="¿Qué?", voice_settings={"b": 1, "a": True})

    assert cache_key(request) == hashlib.sha256(written.encode()).hexdigest()[:16]


def test_order_and_neighbours_do_not_change_the_key_and_everything_else_does() -> None:
    backwards = dict(reversed(SETTINGS.items()))
    assert cache_key(replace(FULL, voice_settings=backwards)) == cache_key(FULL)
    neighbours = replace(FULL, previous_text="Antes.", next_text="Después.")
    assert cache_key(neighbours) == cache_key(FULL)
    others = [
        FULL,
        replace(FULL, text=QUESTION + " "),
        replace(FULL, voice_id="OTRA"),
        replace(FULL, model_id="eleven_v3"),
        replace(FULL, seed=None),
        replace(FULL, seed=0),
        replace(FULL, voice_settings=None),
        replace(FULL, voice_settings={}),
        replace(FULL, voice_settings=SETTINGS | {"style": False}),
        replace(FULL, voice_settings=SETTINGS | {"style": 0.0}),
        replace(FULL, voice_settings=SETTINGS | {"use_speaker_boost": 1}),
    ]
    assert len({cache_key(request) for request in others}) == len(others)


def script(**changes: Any) -> Script:
    base = Script(("Uno.", "Dos, tres."), "tony", "eleven_multilingual_v2", None, None, None, False)
    return replace(base, **changes)


def test_one_request_per_paragraph_or_one_for_a_single_take() -> None:
    assert [r.text for r in speech_requests(script(), "v")] == ["Uno.", "Dos, tres."]
    assert [r.text for r in speech_requests(script(single_take=True), "v")] == ["Uno. Dos, tres."]


def test_the_speed_goes_among_the_settings_as_written() -> None:
    def settings(**changes: Any) -> object:
        return speech_requests(script(**changes), "v")[0].voice_settings

    assert settings() is None
    assert settings(speed=1) == {"speed": 1} and type(settings(speed=1)["speed"]) is int  # type: ignore[index]
    assert settings(settings={"style": 0}, speed=1.1) == {"style": 0, "speed": 1.1}
    assert speech_requests(script(seed=0), "v")[0].seed == 0


def entry(text: str = "Hola.", **times: object) -> bytes:
    document = body(text)
    document["alignment"] |= times
    return json.dumps(document).encode()


def test_a_whole_answer_gives_back_its_audio_and_times() -> None:
    voice = read_entry(entry(), "Hola.")

    assert voice.audio == AUDIO
    assert "".join(voice.alignment.characters) == "Hola."
    assert voice.alignment.ends_s[-1] == 0.25


STARTS = [0, 0.05, 0.1, 0.15, 0.2]


@pytest.mark.parametrize(
    "content",
    [
        entry()[:-20],
        b"",
        b"[]",
        b"null",
        b"\xff",
        b"[" * 100_000,
        entry("Adiós."),
        json.dumps(body("Hola.") | {"audio_base64": ""}).encode(),
        json.dumps(body("Hola.") | {"audio_base64": "no es base64"}).encode(),
        json.dumps({"audio_base64": base64.b64encode(AUDIO).decode()}).encode(),
        json.dumps(body("Hola.") | {"alignment": None}).encode(),
        entry(characters=["H", "o", "l", "a."]),
        entry(characters=["Ho", "l", "a", ".", ""]),
        entry(characters="Hola."),
        entry(character_start_times_seconds=STARTS[:-1]),
        entry(character_start_times_seconds=[0, 0.05, 0.01, 0.15, 0.2]),
        entry(character_start_times_seconds=[-1, 0.05, 0.1, 0.15, 0.2]),
        entry(character_start_times_seconds=[0, 0.01, 0.1, 0.15, 0.2]),
        entry(character_start_times_seconds=[0, "0.05", 0.1, 0.15, 0.2]),
        entry(character_start_times_seconds=[False, 0.05, 0.1, 0.15, 0.2]),
        entry(character_end_times_seconds=[0.05, 0.1, 0.15, 0.2, float("nan")]),
        entry(character_end_times_seconds=[0.05, 0.1, 0.15, 0.2, float("inf")]),
        entry(character_end_times_seconds=[0.05, 0.1, 0.15, 0.2, 10**400]),
    ],
)
def test_an_entry_that_is_not_whole_is_not_trusted(content: bytes) -> None:
    with pytest.raises(BrokenEntry):
        read_entry(content, "Hola.")


NAME = "tony-0123456789abcdef.json"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path.resolve() / "shared" / "voice-cache"


def test_what_is_written_is_kept_as_it_arrived_and_never_replaced(folder: Path) -> None:
    cache = FileVoiceCache(str(folder))
    assert cache.read(NAME, "Hola.") is None
    assert not folder.exists()

    assert cache.write(NAME, "Hola.", entry()) is True
    kept = (folder / NAME).read_bytes()
    assert kept == entry()
    assert cache.write(NAME, "Hola.", entry()) is False
    assert cache.write(NAME, "Hola.", json.dumps(body("Hola.", b"other")).encode()) is False
    assert (folder / NAME).read_bytes() == kept
    assert [path.name for path in folder.iterdir()] == [NAME]
    voice = cache.read(NAME, "Hola.")
    assert voice is not None and voice.audio == AUDIO


def test_what_was_paid_is_stored_even_if_it_cannot_be_read_back(folder: Path) -> None:
    cache = FileVoiceCache(str(folder))

    assert cache.write(NAME, "Hola.", b"odd but paid") is True

    assert (folder / NAME).read_bytes() == b"odd but paid"
    # And from then on it stops whoever would pay it again.
    for use in (
        lambda: cache.read(NAME, "Hola."),
        lambda: cache.write(NAME, "Hola.", entry()),
    ):
        with pytest.raises(CommandError) as refused:
            use()
        assert refused.value.code == "VOICE_CACHE_INVALID"
    assert (folder / NAME).read_bytes() == b"odd but paid"


@pytest.mark.parametrize("damage", ["cut", "other text", "link", "dangling", "folder", "huge"])
def test_a_damaged_entry_stops_the_order_and_stays(
    folder: Path, damage: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder.mkdir(parents=True)
    path = folder / NAME
    if damage == "cut":
        path.write_bytes(entry()[:30])
    elif damage == "other text":
        path.write_bytes(entry("Adiós."))
    elif damage == "link":
        elsewhere = folder / "good.json"
        elsewhere.write_bytes(entry())
        path.symlink_to(elsewhere)
    elif damage == "dangling":
        path.symlink_to(folder / "nothing")
    elif damage == "folder":
        path.mkdir()
    else:
        monkeypatch.setattr(cache_files, "MAX_ENTRY_BYTES", len(entry()) - 1)
        path.write_bytes(entry())
    before = os.lstat(path)

    with pytest.raises(CommandError) as refused:
        FileVoiceCache(str(folder)).read(NAME, "Hola.")

    assert refused.value.code == "VOICE_CACHE_INVALID"
    assert refused.value.details == {"path": str(path)}
    assert os.lstat(path).st_mtime_ns == before.st_mtime_ns


def test_a_cache_folder_that_is_a_link_or_a_file_is_not_used(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    (root / "other").mkdir()
    (root / "other" / NAME).write_bytes(entry())
    (root / "link").symlink_to(root / "other")
    (root / "file").write_bytes(b"")

    for folder in (root / "link", root / "file"):
        with pytest.raises(CommandError) as refused:
            FileVoiceCache(str(folder)).read(NAME, "Hola.")
        assert refused.value.code == "VOICE_CACHE_INVALID"
    with pytest.raises(CommandError) as refused:
        FileVoiceCache(str(root / "link")).write(NAME, "Hola.", entry())
    assert refused.value.code == "VOICE_CACHE_INVALID"


def test_a_folder_that_cannot_be_written_is_reported(tmp_path: Path) -> None:
    (tmp_path / "file").write_bytes(b"")

    with pytest.raises(CommandError) as refused:
        FileVoiceCache(str(tmp_path.resolve() / "file" / "cache")).write(NAME, "Hola.", entry())

    assert refused.value.code == "CONTENT_ROOT_NOT_WRITABLE"


def test_without_hard_links_the_voice_is_still_kept_and_nothing_replaced(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def link(source: object, target: object) -> None:
        raise PermissionError("no hard links here")

    monkeypatch.setattr(os, "link", link)
    cache = FileVoiceCache(str(folder))

    assert cache.write(NAME, "Hola.", entry()) is True
    assert cache.write(NAME, "Hola.", json.dumps(body("Hola.", b"other")).encode()) is False
    assert (folder / NAME).read_bytes() == entry()
    assert [path.name for path in folder.iterdir()] == [NAME]


@contextmanager
def within(seconds: int) -> Iterator[None]:
    """Fails instead of hanging."""

    def late(*_: object) -> None:
        raise AssertionError("it is still waiting")

    previous = signal.signal(signal.SIGALRM, late)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def test_a_pipe_in_the_place_of_an_entry_does_not_block(folder: Path) -> None:
    folder.mkdir(parents=True)
    os.mkfifo(folder / NAME)

    with within(5), pytest.raises(CommandError) as refused:
        FileVoiceCache(str(folder)).read(NAME, "Hola.")

    assert refused.value.code == "VOICE_CACHE_INVALID"


@pytest.mark.parametrize("missing", ["voice-cache", "below/voice-cache"])
def test_nothing_is_created_through_a_link(tmp_path: Path, missing: str) -> None:
    root = tmp_path.resolve()
    (root / "outside").mkdir()
    (root / "shared").symlink_to(root / "outside")

    with pytest.raises(CommandError) as refused:
        FileVoiceCache(str(root / "shared" / missing)).write(NAME, "Hola.", entry())

    assert refused.value.code == "VOICE_CACHE_INVALID"
    assert list((root / "outside").iterdir()) == []


def _write_at_once(folder: str, number: int, start: Any, results: Any) -> None:
    def link(source: object, target: object) -> None:
        raise PermissionError("no hard links here")

    exists = os.path.lexists

    def slow(path: Any) -> bool:
        # Widens the gap between looking and putting the file in place.
        found = exists(path)
        time.sleep(0.05)
        return found

    # Only this process: it is a fork of the tests.
    patched = pytest.MonkeyPatch()
    patched.setattr(os, "link", link)
    patched.setattr(os.path, "lexists", slow)
    body_ = json.dumps(body("Hola.", f"writer {number}".encode())).encode()
    start.wait()
    results.put((number, FileVoiceCache(folder).write(NAME, "Hola.", body_)))


def test_without_hard_links_only_one_of_several_processes_writes(folder: Path) -> None:
    context = multiprocessing.get_context("fork")
    start, results = context.Barrier(6), context.Queue()
    processes = [
        context.Process(target=_write_at_once, args=(str(folder), number, start, results))
        for number in range(6)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=30)

    outcomes = dict(results.get(timeout=5) for _ in processes)

    (winner,) = [number for number, wrote in outcomes.items() if wrote]
    voice = read_entry((folder / NAME).read_bytes(), "Hola.")
    assert voice.audio == f"writer {winner}".encode()
    assert [path.name for path in folder.iterdir()] == [NAME]
