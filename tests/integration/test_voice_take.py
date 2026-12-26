"""Story 4.4, steps 4 and 5: `mcc voice take`, from the script to the audio and its times.

The provider is a fake in memory, and the audio is a tone made with ffmpeg. No test reaches
ElevenLabs.
"""

import base64
import errno
import hashlib
import io
import json
import multiprocessing
import shutil
import tempfile
import time
import wave
from collections.abc import Callable, Mapping
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import keyring
import pytest

from mcc.cli.api import create_app, execute
from mcc.shared.api import CommandError
from mcc.voice import wiring
from mcc.voice.adapters.outbound import cache_files, take_files
from mcc.voice.domain.cache import entry_name
from mcc.voice.domain.script import VOICE_IDS
from mcc.voice.domain.speech import SpeechRequest
from tests.integration import test_budget as budgets
from tests.integration import test_script as scripts
from tests.integration import test_video as videos_of
from tests.support.audio import tone
from tests.support.contracts import load
from tests.support.elevenlabs import Fake, body, refuse_the_network
from tests.support.review import FakeReviewer

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
tree = budgets.tree
Clock = budgets.Clock

# In two pieces, so that no scanner takes it for a real one.
VALUE = "sk_" + "4b7d9f1a3c5e8024" * 2
MODEL = "eleven_multilingual_v2"
PARAGRAPHS = ["Uno, dos y tres.", "¿Qué pasaría? Nada.", "Fin de la historia."]


# A recogniser that hears every text of these tests: each take passes its review.
EVERYTHING = " ".join(
    [*PARAGRAPHS, "Hola a todos.", "Uno.", "Dos.", "Tres.", "Cuatro.", "Cinco.", "Sí, claro."]
)


@pytest.fixture(autouse=True)
def isolated(machine: Machine, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    refuse_the_network(monkeypatch)
    monkeypatch.setattr(wiring, "_reviewer", lambda: FakeReviewer(lambda take: EVERYTHING))
    monkeypatch.setattr(keyring, "get_password", lambda service, name: None)
    monkeypatch.delenv("MCC_SECRET_ELEVENLABS", raising=False)
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")


Serve = Callable[..., Fake]


def voice_of(text: str, audio: bytes | None = None, cost: str = "7") -> httpx.Response:
    answer = body(text, tone() if audio is None else audio)
    return httpx.Response(200, json=answer, headers={"character-cost": cost})


def spoken(request: httpx.Request) -> str:
    text: str = json.loads(request.content)["text"]
    return text


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Serve:
    def start(answer: Callable[[httpx.Request], httpx.Response] | None = None) -> Fake:
        tone()
        fake = Fake(answer or (lambda request: voice_of(spoken(request))))
        monkeypatch.setattr(wiring, "_transport", fake.transport)
        return fake

    return start


def new(m: Machine, paragraphs: list[str] | None = None, **voice: Any) -> tuple[str, Path]:
    """A video of `uno` with its script, and the folder of the video."""
    content = scripts.script(paragraphs=paragraphs or PARAGRAPHS, voice=scripts.VOICE | voice)
    video_id, path = scripts.new(m, content)
    return video_id, path.parent


def budget(m: Machine, daily: float = 1000, project: str = "uno") -> None:
    budgets.budget(m, daily, project=project)


def take(video_id: str, *extra: str, project: str = "uno") -> tuple[str, ...]:
    return ("voice", "take", video_id, "--project", project, *extra)


def cached(m: Machine) -> Path:
    return m.store / "shared" / "voice-cache"


def name_of(text: str, voice: str = "tony") -> str:
    return entry_name(voice, SpeechRequest(text, VOICE_IDS[voice], MODEL))


def keep(m: Machine, text: str, content: bytes | None = None) -> Path:
    path = cached(m) / name_of(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(body(text, tone())).encode() if content is None else content)
    return path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reservations(m: Machine, project: str = "uno") -> list[tuple[str, float]]:
    return [(line["kind"], line["amount"]) for line in budgets.lines(m.folder(project))]


def failed(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    found, document = m.run(*args)
    assert (found, document["error"]["code"]) == (exit_code, code), document
    return document


# The plan.


@pytest.mark.parametrize("flags", [(), ("--dry-run",)])
def test_without_execute_it_says_the_cost_and_writes_nothing(
    machine: Machine, serve: Serve, flags: tuple[str, ...]
) -> None:
    """E04-REQ-02.3."""
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    keep(machine, PARAGRAPHS[1])
    before = tree(machine.store)

    document = machine.ok(*take(video_id, *flags))

    assert tree(machine.store) == before
    assert fake.requests == []
    assert document["meta"]["executed"] is False
    data = document["data"]
    assert data["changed"] is False and data["spent_credits"] == 0
    assert (data["audio"], data["timings"]) == (None, None)
    # The balance has its own test.
    del data["plan"]["budget"]
    assert data["plan"] == {
        "takes": [
            {"index": 0, "characters": 16, "cached": False, "credits": 16},
            {"index": 1, "characters": 19, "cached": True, "credits": 0},
            {"index": 2, "characters": 19, "cached": False, "credits": 19},
        ],
        "cached": 1,
        "missing": 2,
        "max_takes": 3,
        # The worst case: the first take and two more with every paragraph.
        "estimated_credits": 35 + 2 * 54,
    }


def test_execute_is_required_even_when_everything_is_stored(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, folder = new(machine)
    for text in PARAGRAPHS:
        keep(machine, text)
    before = tree(machine.store)

    data = machine.ok(*take(video_id))["data"]

    # Only the first take is stored: the others are the worst case.
    assert data["plan"]["estimated_credits"] == 2 * 54
    assert tree(machine.store) == before and fake.requests == []
    assert not (folder / "voice").exists()


def test_execute_and_dry_run_together_are_wrong_usage(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    before = tree(machine.store)

    failed(machine, 2, "USAGE_ERROR", *take(video_id, "--execute", "--dry-run"))

    assert tree(machine.store) == before and fake.requests == []


# Paying only for what is missing.


def test_what_is_missing_is_paid_stored_and_turned_into_audio_and_times(
    machine: Machine, serve: Serve
) -> None:
    seen: list[list[str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(sorted(p.name for p in cached(machine).glob("*.json")))
        return voice_of(spoken(request))

    fake = serve(answer)
    video_id, folder = new(machine)
    budget(machine)

    document = machine.ok(*take(video_id, "--execute"))

    # Each one was on disk before the next was asked for.
    assert seen == [[], [name_of(PARAGRAPHS[0])], sorted(map(name_of, PARAGRAPHS[:2]))]
    sent = [json.loads(request.content) for request in fake.requests]
    assert [s["text"] for s in sent] == PARAGRAPHS
    assert [(s.get("previous_text"), s.get("next_text")) for s in sent] == [
        (None, PARAGRAPHS[1]),
        (PARAGRAPHS[0], PARAGRAPHS[2]),
        (PARAGRAPHS[1], None),
    ]
    assert all(VOICE_IDS["tony"] in request.url.path for request in fake.requests)
    assert reservations(machine) == [
        (kind, amount)
        for characters in (16, 19, 19)
        for kind, amount in (("reserved", characters), ("used", characters), ("settled", 7))
    ]
    data = document["data"]
    assert document["meta"]["executed"] is True
    assert (data["changed"], data["spent_credits"]) == (True, 21)
    assert [w["code"] for w in document["warnings"]] == ["CREDENTIAL_PROXY"]
    written = json.loads((folder / "voice" / "timings.json").read_text(encoding="utf-8"))
    jsonschema.validate(written, load("timings.schema.json"))
    assert [p["paragraph"] for p in written["phrases"]] == [0, 0, 1, 1, 2]
    audio = folder / "voice" / "take-01.wav"
    with wave.open(io.BytesIO(audio.read_bytes())) as file:
        assert (file.getnchannels(), file.getframerate()) == (1, 44_100)
        seconds = file.getnframes() / 44_100
    assert written["duration_s"] == round(seconds + 0.3, 2) == data["timings"]["duration_s"]
    assert data["audio"]["sha256"] == sha(audio)
    assert data["audio"]["path"] == str(audio)
    assert data["audio"]["lufs"] == pytest.approx(-14, abs=0.3)
    assert data["timings"]["sha256"] == sha(folder / "voice" / "timings.json")
    assert data["timings"]["phrases"] == 5
    assert sorted(p.name for p in (folder / "voice").iterdir()) == [
        "review.json",
        "take-01.wav",
        "timings.json",
    ]


def test_a_second_run_changes_nothing(machine: Machine, serve: Serve) -> None:
    """E04-REQ-02.7."""
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    machine.ok(*take(video_id, "--execute"))
    before = tree(machine.store)

    again, third = (machine.ok(*take(video_id, "--execute")) for _ in range(2))

    assert tree(machine.store) == before and len(fake.requests) == 3
    assert again["data"]["changed"] is False and again["data"]["spent_credits"] == 0
    assert (again["data"], again["warnings"]) == (third["data"], third["warnings"])


def test_a_stored_voice_asks_for_no_grant_and_no_credential(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E04-REQ-02 and INV-5.9: no cap, no key."""
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "keychain")
    fake = serve()
    video_id, folder = new(machine)
    for text in PARAGRAPHS:
        keep(machine, text)
    before = tree(cached(machine))

    data = machine.ok(*take(video_id, "--execute"))["data"]

    assert fake.requests == [] and data["spent_credits"] == 0
    assert data["plan"]["cached"] == 3 and data["changed"] is True
    assert (folder / "voice" / "take-01.wav").is_file()
    assert tree(cached(machine)) == before
    assert not (machine.folder("uno") / "spend").exists()


def test_a_single_take_is_one_request_and_a_repeated_paragraph_is_paid_once(
    machine: Machine, serve: Serve
) -> None:
    fake = serve()
    video_id, folder = new(machine, ["Sí, claro.", "Sí, claro."])
    budget(machine)

    data = machine.ok(*take(video_id, "--execute"))["data"]

    assert len(fake.requests) == 1 and data["spent_credits"] == 7
    assert [t["credits"] for t in data["plan"]["takes"]] == [10, 0]
    assert data["timings"]["phrases"] == 4

    script = scripts.script(
        paragraphs=["Sí, claro.", "Sí, claro."],
        voice=scripts.VOICE | {"single_take": True},
    )
    scripts.write(folder / "script.json", script)
    data = machine.ok(*take(video_id, "--execute"))["data"]

    assert [spoken(r) for r in fake.requests[1:]] == ["Sí, claro. Sí, claro."]
    assert data["single_take"] is True and data["changed"] is True


# The gate.


def test_without_a_cap_nothing_is_sent(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, folder = new(machine)

    document = failed(machine, 6, "BUDGET_REQUIRED", *take(video_id, "--execute"))

    assert fake.requests == []
    assert document["data"]["changed"] is False and document["data"]["spent_credits"] == 0
    assert not (folder / "voice" / "timings.json").exists()


def test_a_cap_that_runs_out_keeps_what_was_paid(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, folder = new(machine)
    budget(machine, daily=20)

    document = failed(machine, 6, "BUDGET_REQUIRED", *take(video_id, "--execute"))

    assert [spoken(r) for r in fake.requests] == PARAGRAPHS[:1]
    assert document["data"]["changed"] is True and document["data"]["spent_credits"] == 7
    assert [p.name for p in cached(machine).iterdir()] == [name_of(PARAGRAPHS[0])]
    assert list((folder / "voice").iterdir()) == []

    budget(machine)
    data = machine.ok(*take(video_id, "--execute"))["data"]

    assert [spoken(r) for r in fake.requests[1:]] == PARAGRAPHS[1:]
    assert data["spent_credits"] == 14


def test_a_paused_project_pays_nothing(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    machine.ok("project", "pause", "uno")

    failed(machine, 6, "SPENDING_BLOCKED", *take(video_id, "--execute"))

    assert fake.requests == []


def test_an_archived_project_takes_no_voice(machine: Machine, serve: Serve) -> None:
    fake = serve()
    video_id, _ = new(machine)
    for text in PARAGRAPHS:
        keep(machine, text)
    machine.ok("project", "archive", "uno")
    before = tree(machine.store)

    failed(machine, 5, "INVALID_TRANSITION", *take(video_id, "--execute"))

    assert tree(machine.store) == before and fake.requests == []


# The provider fails.


def test_what_was_generated_is_kept_and_only_the_rest_is_asked_again(
    machine: Machine, serve: Serve
) -> None:
    """E04-REQ-12 and 12.1."""
    five = ["Uno.", "Dos.", "Tres.", "Cuatro.", "Cinco."]
    down = [True]

    def answer(request: httpx.Request) -> httpx.Response:
        if down and spoken(request) == "Tres.":
            return httpx.Response(503)
        return voice_of(spoken(request))

    fake = serve(answer)
    video_id, _ = new(machine, five)
    budget(machine)

    failed(machine, 8, "PROVIDER_UNAVAILABLE", *take(video_id, "--execute"))
    assert len(list(cached(machine).iterdir())) == 2
    down.clear()
    fake.requests.clear()
    machine.ok(*take(video_id, "--execute"))

    assert [spoken(r) for r in fake.requests] == five[2:]


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("late", request=request)


@pytest.mark.parametrize(
    ("answer", "code", "counted"),
    [
        (lambda request: httpx.Response(401), "AUTH_REJECTED", False),
        (lambda request: httpx.Response(503), "PROVIDER_UNAVAILABLE", True),
        (_timeout, "PROVIDER_UNAVAILABLE", True),
    ],
)
def test_a_failed_call_is_exit_8_and_not_to_be_repeated_by_itself(
    machine: Machine,
    serve: Serve,
    answer: Callable[[httpx.Request], httpx.Response],
    code: str,
    counted: bool,
) -> None:
    """E04-REQ-12.2: what may have been charged stays counted."""
    fake = serve(answer)
    video_id, folder = new(machine)
    budget(machine)

    document = failed(machine, 8, code, *take(video_id, "--execute"))

    assert document["error"]["retryable"] is False
    assert len(fake.requests) == 1
    assert reservations(machine)[-1][0] == ("settled" if counted else "released")
    assert not (folder / "voice" / "timings.json").exists()


# Nothing paid is lost.


def test_the_voice_is_stored_even_if_its_cost_cannot_be_closed(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("disk")

    monkeypatch.setattr(wiring, "settle_grant", broken)
    serve()
    video_id, _ = new(machine)
    budget(machine)

    failed(machine, 1, "INTERNAL_ERROR", *take(video_id, "--execute"))

    assert [p.name for p in cached(machine).iterdir()] == [name_of(PARAGRAPHS[0])]


def test_the_voices_are_stored_before_anything_is_written_for_the_video(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> bool:
        raise RuntimeError("disk")

    monkeypatch.setattr(take_files.VoiceFolder, "write", broken)
    serve()
    video_id, _ = new(machine)
    budget(machine)

    failed(machine, 1, "INTERNAL_ERROR", *take(video_id, "--execute"))

    assert len(list(cached(machine).iterdir())) == 3


def test_a_voice_that_cannot_be_stored_still_has_its_cost_closed(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*args: object) -> None:
        raise OSError("full")

    monkeypatch.setattr(cache_files, "_add", full)
    serve()
    video_id, _ = new(machine)
    budget(machine)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    assert [kind for kind, _ in reservations(machine)] == ["reserved", "used", "settled"]


@pytest.mark.parametrize("where", [cache_files, take_files])
def test_without_room_to_store_nothing_is_reserved_or_sent(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch, where: Any
) -> None:
    """E04-REQ-12.3. As a function, since these tests may run as root."""

    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    # `tempfile` is one module for the whole process: only the folder under test fails.
    refused = cached(machine) if where is cache_files else folder / "voice"
    real = tempfile.mkstemp

    def read_only(*args: Any, **kwargs: Any) -> tuple[int, str]:
        if kwargs.get("dir") == refused:
            raise PermissionError("read only")
        return real(*args, **kwargs)

    monkeypatch.setattr(where.tempfile, "mkstemp", read_only)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    assert fake.requests == [] and not (machine.folder("uno") / "spend").exists()


def test_a_voice_folder_that_is_a_link_is_not_written_through(
    machine: Machine, serve: Serve, tmp_path: Path
) -> None:
    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    outside = tmp_path / "outside"
    outside.mkdir()
    (folder / "voice").symlink_to(outside)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    assert fake.requests == [] and list(outside.iterdir()) == []


@pytest.mark.parametrize("target", ["take-01.wav", "timings.json"])
def test_a_linked_output_is_not_written_through(
    machine: Machine, serve: Serve, tmp_path: Path, target: str
) -> None:
    serve()
    video_id, folder = new(machine)
    for text in PARAGRAPHS:
        keep(machine, text)
    original = tmp_path / "original"
    original.write_bytes(b"keep me")
    (folder / "voice").mkdir()
    (folder / "voice" / target).symlink_to(original)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    assert original.read_bytes() == b"keep me"
    assert [p.name for p in (folder / "voice").iterdir()] == [target]


def test_without_ffmpeg_nothing_is_paid(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    monkeypatch.setenv("PATH", str(tmp_path))

    failed(machine, 7, "TOOL_MISSING", *take(video_id, "--execute"))

    assert fake.requests == [] and not (machine.folder("uno") / "spend").exists()


# A paid voice that cannot be stored.


def full_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(cache_files, "_add", full)


def paid_and_not_stored(document: dict[str, Any], spent: int) -> str:
    data, error = document["data"], document["error"]
    assert (data["changed"], data["spent_credits"]) == (True, spent), document
    assert error["retryable"] is False
    assert "pagada y no guardada" in error["hint"].lower()
    assert "repetirla la vuelve a pagar" in error["hint"]
    assert "No se ha pagado" not in json.dumps(document, ensure_ascii=False)
    hint: str = error["hint"]
    return hint


def test_a_paid_voice_on_a_full_disk_is_counted_and_a_copy_is_left_to_recover(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    with monkeypatch.context() as patch:
        full_disk(patch)
        document = failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    hint = paid_and_not_stored(document, 7)
    copy = Path(document["error"]["details"]["recovery_path"])
    assert copy.parent == folder / "voice" and str(copy) in hint
    stored = json.loads(copy.read_bytes())
    assert base64.b64decode(stored["audio_base64"]) == tone()

    copy.rename(cached(machine) / name_of(PARAGRAPHS[0]))
    machine.ok(*take(video_id, "--execute"))

    assert [spoken(r) for r in fake.requests] == PARAGRAPHS


def test_a_paid_voice_with_no_room_for_a_copy_says_so(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*args: object) -> bool:
        raise OSError(errno.ENOSPC, "No space left on device")

    full_disk(monkeypatch)
    monkeypatch.setattr(take_files.VoiceFolder, "write", full)
    serve()
    video_id, _ = new(machine)
    budget(machine)

    document = failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE", *take(video_id, "--execute"))

    hint = paid_and_not_stored(document, 7)
    assert "No se ha podido dejar una copia" in hint
    assert "recovery_path" not in document["error"]["details"]


def test_a_cache_that_becomes_a_link_during_the_call_is_not_said_to_be_free(
    machine: Machine, serve: Serve, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()

    def answer(request: httpx.Request) -> httpx.Response:
        shutil.rmtree(cached(machine))
        cached(machine).symlink_to(outside)
        return voice_of(spoken(request))

    serve(answer)
    video_id, _ = new(machine)
    budget(machine)

    document = failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))

    paid_and_not_stored(document, 7)
    assert list(outside.iterdir()) == []


def test_a_broken_voice_found_after_paying_another_is_not_said_to_be_free(
    machine: Machine, serve: Serve
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        keep(machine, PARAGRAPHS[1], b"{")
        return voice_of(spoken(request))

    serve(answer)
    video_id, _ = new(machine)
    budget(machine)

    document = failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))

    assert document["data"]["spent_credits"] == 7
    assert "No se ha pagado" not in document["error"]["hint"]
    assert "7 créditos" in document["error"]["hint"]


def test_an_answer_without_its_cost_counts_what_was_reserved(
    machine: Machine, serve: Serve
) -> None:
    serve(lambda request: httpx.Response(200, json=body(spoken(request), tone())))
    video_id, _ = new(machine, ["Hola a todos."])
    budget(machine)

    data = machine.ok(*take(video_id, "--execute"))["data"]

    assert data["spent_credits"] == len("Hola a todos.")


def test_the_warnings_of_what_was_paid_are_kept_when_a_later_call_fails(
    machine: Machine, serve: Serve
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if spoken(request) == PARAGRAPHS[0]:
            return voice_of(spoken(request), cost="90")
        return httpx.Response(503)

    serve(answer)
    video_id, _ = new(machine)
    budget(machine)

    document = failed(machine, 8, "PROVIDER_UNAVAILABLE", *take(video_id, "--execute"))

    assert "SPEND_OVERRUN" in document["error"]["details"]["warnings"]
    assert "74" in document["error"]["hint"]
    assert document["data"]["spent_credits"] == 90


# A stored voice that cannot be used.

CUT = b'{"audio_base64": "AA'
OTHER = json.dumps(body("Otro texto.", b"x")).encode()
NOISE = json.dumps(body(PARAGRAPHS[2], b"not really audio")).encode()


@pytest.mark.parametrize("content", [CUT, OTHER, NOISE], ids=["cut", "other-text", "noise"])
def test_a_damaged_voice_stops_before_anything_is_paid(
    machine: Machine, serve: Serve, content: bytes
) -> None:
    """E04-REQ-02.4: the last paragraph is the broken one; the others are missing."""
    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    path = keep(machine, PARAGRAPHS[2], content)

    failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))

    assert fake.requests == [] and path.read_bytes() == content
    assert not (machine.folder("uno") / "spend").exists()
    assert not (folder / "voice").exists()


def test_a_paid_answer_that_is_no_audio_is_kept_and_never_paid_again(
    machine: Machine, serve: Serve
) -> None:
    fake = serve(lambda request: voice_of(spoken(request), b"not really audio"))
    video_id, _ = new(machine)
    budget(machine)

    first = failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))
    failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))

    assert len(fake.requests) == 1 and first["data"]["spent_credits"] == 7
    assert "Se ha pagado" in first["error"]["hint"]


@pytest.mark.parametrize("stored", [True, False], ids=["stored", "just-paid"])
def test_an_audio_shorter_than_its_times_is_refused_and_left_as_it_is(
    machine: Machine, serve: Serve, stored: bool
) -> None:
    short = tone(0.5)
    fake = serve(lambda request: voice_of(spoken(request), short))
    video_id, folder = new(machine, [PARAGRAPHS[2]])
    budget(machine)
    if stored:
        keep(machine, PARAGRAPHS[2], json.dumps(body(PARAGRAPHS[2], short)).encode())

    document = failed(machine, 3, "VOICE_CACHE_INVALID", *take(video_id, "--execute"))

    assert len(fake.requests) == (0 if stored else 1)
    assert "más corto" in document["error"]["message"]
    kept = json.loads((cached(machine) / name_of(PARAGRAPHS[2])).read_bytes())
    assert base64.b64decode(kept["audio_base64"]) == short
    assert not (folder / "voice" / "take-01.wav").exists()


# The script.


@pytest.mark.parametrize(
    ("content", "field"),
    [
        ({"voice": None}, "/voice"),
        ({"voice": scripts.VOICE | {"voice_ref": "lucia"}}, "/voice/voice_ref"),
        ({"paragraphs": ["Sin punto final"]}, "/paragraphs/0"),
    ],
)
def test_a_script_that_is_not_valid_now_asks_for_nothing(
    machine: Machine, serve: Serve, content: dict[str, Any], field: str
) -> None:
    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    scripts.write(folder / "script.json", scripts.script(**content))

    for flags in ((), ("--execute",)):
        document = failed(machine, 3, "SCRIPT_INVALID", *take(video_id, *flags))
        assert document["error"]["details"]["field"] == field

    assert fake.requests == []


# Projects.


def test_the_cache_is_shared_and_everything_else_is_of_its_project(
    machine: Machine, serve: Serve
) -> None:
    """INV-13 and AD-16."""
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    other, path = scripts.new(machine, scripts.script(paragraphs=PARAGRAPHS), project_id="dos")
    machine.ok(*take(video_id, "--execute"))
    uno = tree(machine.folder("uno"))

    before = tree(machine.store)
    failed(machine, 4, "VIDEO_NOT_FOUND", *take(video_id, "--execute", project="dos"))
    assert tree(machine.store) == before

    data = machine.ok(*take(other, "--execute", project="dos"))["data"]

    assert len(fake.requests) == 3 and data["spent_credits"] == 0
    assert tree(machine.folder("uno")) == uno
    assert not (machine.folder("dos") / "spend").exists()
    assert (path.parent / "voice" / "take-01.wav").is_file()


def test_no_value_of_the_credential_is_written_or_said(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INV-2."""
    monkeypatch.setenv("MCC_SECRET_ELEVENLABS", VALUE)
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)

    document = machine.ok(*take(video_id, "--execute"))

    assert fake.requests[0].headers["xi-api-key"] == VALUE
    assert VALUE not in json.dumps(document)
    assert not any(
        VALUE.encode() in p.read_bytes() for p in machine.store.rglob("*") if p.is_file()
    )


# Two orders at once.


def _order(video_id: str, log: Path, codes: "Queue[int]") -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        with log.open("a", encoding="utf-8") as file:
            file.write(spoken(request) + "\n")
        # Long enough for the other one to ask too, if nothing held it back.
        time.sleep(0.5)
        return voice_of(spoken(request))

    wiring._transport = Fake(answer).transport
    codes.put(execute(create_app(), take(video_id, "--execute")))


@pytest.mark.parametrize("videos", [1, 2])
def test_two_orders_at_once_pay_each_text_once(
    machine: Machine, tmp_path: Path, videos: int
) -> None:
    """E04-REQ-02.5: of the same video, and of two videos with the same words."""
    first, _ = new(machine, ["Hola a todos."])
    budget(machine)
    second = first
    if videos == 2:
        second = videos_of.new_video(
            machine, "otro", "uno", "--learning-id", "a", "--variable", "hook"
        )
        machine.ok(*videos_of.move(second, "script", "uno"))
        folder = videos_of.manifest(machine, "otro", "uno").parent
        scripts.write(folder / "script.json", scripts.script(paragraphs=["Hola a todos."]))
    tone()
    log = tmp_path / "requests"
    context = multiprocessing.get_context("fork")
    codes: Queue[int] = context.Queue()
    orders = [context.Process(target=_order, args=(v, log, codes)) for v in (first, second)]

    for process in orders:
        process.start()
    found = [codes.get(timeout=60) for _ in orders]
    for process in orders:
        process.join(timeout=60)

    assert found == [0, 0]
    assert log.read_text(encoding="utf-8").splitlines() == ["Hola a todos."]


def _held_order(video_id: str, writing: Event, done: Event) -> None:
    """An order that stays writing its video, with no text of the cache held any more."""
    real = take_files.VoiceFolder.write

    def slow(self: take_files.VoiceFolder, folder: str, files: Mapping[str, bytes]) -> bool:
        writing.set()
        done.wait(timeout=60)
        return real(self, folder, files)

    take_files.VoiceFolder.write = slow  # type: ignore[method-assign]
    wiring._transport = Fake(lambda request: voice_of(spoken(request))).transport
    raise SystemExit(execute(create_app(), take(video_id, "--execute")))


def test_a_second_order_of_the_same_video_waits_its_turn(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = serve()
    video_id, _ = new(machine, ["Hola a todos."])
    budget(machine)
    context = multiprocessing.get_context("fork")
    writing, done = context.Event(), context.Event()
    first = context.Process(target=_held_order, args=(video_id, writing, done))
    first.start()
    try:
        assert writing.wait(timeout=60)
        monkeypatch.setattr(wiring, "_VIDEO_WAIT_S", 0.2)

        document = failed(machine, 5, "WRITE_LOCKED", *take(video_id, "--execute"))
    finally:
        done.set()
        first.join(timeout=60)

    assert document["data"] is None and first.exitcode == 0 and fake.requests == []


def test_the_voice_in_the_cache_is_the_answer_of_the_provider(
    machine: Machine, serve: Serve
) -> None:
    serve()
    video_id, _ = new(machine, ["Hola a todos."])
    budget(machine)

    machine.ok(*take(video_id, "--execute"))

    stored = json.loads((cached(machine) / name_of("Hola a todos.")).read_bytes())
    assert base64.b64decode(stored["audio_base64"]) == tone()


# Imported and closed videos.


def mark(folder: Path, **changes: Any) -> None:
    path = folder / "video.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | changes))


IMPORTED = {"source": "estudio/videos/10.json", "publication": "unknown"}
# A recogniser that hears something else: no take passes.
DEAF_TO_IT = "Otra cosa distinta del todo."


@pytest.mark.parametrize("flags", [(), ("--execute",)])
def test_an_archived_video_buys_no_voice(
    machine: Machine, serve: Serve, flags: tuple[str, ...]
) -> None:
    fake = serve()
    video_id, folder = new(machine)
    budget(machine)
    mark(folder, status="archived")

    failed(machine, 5, "INVALID_TRANSITION", *take(video_id, *flags))

    assert fake.requests == [] and not (machine.folder("uno") / "spend").exists()
    assert not (folder / "voice").exists()


def test_an_imported_video_buys_no_retake_unless_asked(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = serve()
    video_id, folder = new(machine, ["Hola a todos."])
    budget(machine)
    keep(machine, "Hola a todos.")
    mark(folder, legacy=IMPORTED)
    monkeypatch.setattr(wiring, "_reviewer", lambda: FakeReviewer(lambda take: DEAF_TO_IT))

    plan = machine.ok(*take(video_id))["data"]["plan"]
    refused = failed(machine, 3, "TAKE_REJECTED", *take(video_id, "--execute"))

    assert (plan["estimated_credits"], plan["max_takes"]) == (0, 1)
    assert refused["error"]["details"]["phrases"]
    assert fake.requests == [] and not (machine.folder("uno") / "spend").exists()
    assert len(refused["data"]["takes"]) == 1

    asked = machine.ok(*take(video_id, "--max-takes", "2"))["data"]["plan"]
    assert (asked["max_takes"], asked["estimated_credits"]) == (2, 13)
    assert "max_takes_reason" not in asked
    failed(machine, 3, "TAKE_REJECTED", *take(video_id, "--execute", "--max-takes", "2"))
    assert len(fake.requests) == 1


def test_the_plan_of_an_imported_video_says_why_it_counts_one_take(
    machine: Machine, serve: Serve
) -> None:
    serve()
    video_id, folder = new(machine, ["Hola a todos."])
    mark(folder, legacy=IMPORTED)

    document = machine.ok(*take(video_id))

    assert document["data"]["plan"]["max_takes_reason"] == "imported_video"


def test_the_plan_carries_what_is_left_to_spend(machine: Machine, serve: Serve) -> None:
    """Story 9.4, E09-REQ-05.2."""
    fake = serve()
    video_id, _ = new(machine)
    budget(machine)
    before = tree(machine.store)

    balance = machine.ok(*take(video_id))["data"]["plan"]["budget"]

    assert (balance["provider"], balance["unit"], balance["blocked"]) == (
        "elevenlabs",
        "credits",
        None,
    )
    assert (balance["day"]["remaining"], balance["month"]["remaining"]) == (1000, 15000)
    assert tree(machine.store) == before and fake.requests == []


def test_the_plan_with_a_ledger_in_doubt_says_the_balance_is_unknown(
    machine: Machine, serve: Serve
) -> None:
    serve()
    video_id, _ = new(machine)
    budget(machine)
    budgets.ledger_file(machine.folder("uno")).write_text("no\n", encoding="utf-8")

    document = machine.ok(*take(video_id))

    assert document["data"]["plan"]["budget"] is None
    assert [w["code"] for w in document["warnings"]] == ["LEDGER_UNREADABLE"]
    assert "ledger_unreadable" in document["warnings"][0]["message"]


@pytest.mark.parametrize("execute", [False, True])
def test_a_balance_that_cannot_be_read_does_not_fail_the_order(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch, execute: bool
) -> None:
    serve()
    video_id, _ = new(machine)
    budget(machine)

    def broken(*args: str) -> dict[str, Any]:
        raise CommandError("SPENDING_BLOCKED", "Sin reloj.", "Arréglalo.")

    monkeypatch.setattr(wiring, "spend_balance", broken)

    document = machine.ok(*take(video_id, *(["--execute"] if execute else [])))

    assert document["data"]["plan"]["budget"] is None
    codes = [w["code"] for w in document["warnings"]]
    assert "LEDGER_UNREADABLE" in codes
