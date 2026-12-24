"""Story 4.5: the takes of `mcc voice take` and `mcc voice review`, with a fake provider and a
fake recogniser. Nothing is downloaded and no test reaches ElevenLabs.
"""

import json
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from mcc.shared.api import REVIEW_UNAVAILABLE, CommandError
from mcc.voice import wiring
from mcc.voice.adapters.outbound import sherpa
from mcc.workspace.api import cache_folder
from tests.integration import test_script as scripts
from tests.integration import test_voice_take as takes
from tests.support.audio import tone
from tests.support.contracts import load
from tests.support.elevenlabs import Fake
from tests.support.review import MODEL, PITCHES, FakeReviewer

Machine = takes.Machine
machine = takes.machine
clock = takes.clock
tree = takes.tree
serve = takes.serve
isolated = takes.isolated
Serve = takes.Serve
Clock = takes.Clock

TEXT = "Hola a todos."
BAD = "hola a pues todos"


def by_seed(base: int = 0) -> Callable[[httpx.Request], httpx.Response]:
    """The provider: each take sounds at its own pitch."""

    def answer(request: httpx.Request) -> httpx.Response:
        seed = json.loads(request.content).get("seed")
        number = 0 if seed is None else seed - base
        return takes.voice_of(takes.spoken(request), tone(hertz=PITCHES[number]))

    return answer


def listen(monkeypatch: pytest.MonkeyPatch, *said: str) -> FakeReviewer:
    """What is heard of the first, second and third take."""
    fake = FakeReviewer(lambda take: said[take - 1])
    monkeypatch.setattr(wiring, "_reviewer", lambda: fake)
    return fake


def seeds(fake: Fake) -> list[int | None]:
    return [json.loads(request.content).get("seed") for request in fake.requests]


def report(folder: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((folder / "voice" / "review.json").read_bytes())
    jsonschema.validate(document, load("take-review.schema.json"))
    return document


def files(folder: Path) -> list[str]:
    return sorted(path.name for path in (folder / "voice").iterdir())


def review(video_id: str, *extra: str, project: str = "uno") -> tuple[str, ...]:
    return ("voice", "review", video_id, "--project", project, *extra)


def ready(m: Machine, daily: float = 1000, **voice: Any) -> tuple[str, Path]:
    video_id, folder = takes.new(m, [TEXT], **voice)
    takes.budget(m, daily)
    return video_id, folder


# The take loop.


def test_the_first_clean_take_is_the_voice(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E04-REQ-05.1: a bad take and then a clean one."""
    fake = serve(by_seed())
    listen(monkeypatch, BAD, TEXT, BAD)
    video_id, folder = ready(machine)

    data = machine.ok(*takes.take(video_id, "--execute"))["data"]

    assert seeds(fake) == [None, 1]
    assert data["audio"]["path"] == str(folder / "voice" / "take-02.wav")
    assert [(t["take"], t["seed"], t["verdict"]) for t in data["takes"]] == [
        (1, None, "review"),
        (2, 1, "clean"),
    ]
    assert data["review"]["take"] == 2 and data["spent_credits"] == 14
    assert files(folder) == ["review.json", "take-01.wav", "take-02.wav", "timings.json"]
    assert report(folder) == {
        "schema_version": 1,
        "take": 2,
        "seed": 1,
        "verdict": "clean",
        "findings": [],
        "reviewer": MODEL.name,
        "model_sha256": MODEL.sha256,
    }


def test_after_three_takes_it_stops_and_says_what_fails_and_repeating_it_is_free(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E04-REQ-05, 05.3 and 05.4; INV-5.10."""
    fake = serve(by_seed(7))
    heard = listen(monkeypatch, BAD, BAD, BAD)
    video_id, folder = ready(machine, seed=7)
    script = (folder / "script.json").read_bytes()

    def answer(request: httpx.Request) -> httpx.Response:
        seed = json.loads(request.content)["seed"]
        return takes.voice_of(TEXT, tone(hertz=PITCHES[seed - 7]))

    fake.answer = answer

    first = takes.failed(machine, 3, "TAKE_REJECTED", *takes.take(video_id, "--execute"))

    assert seeds(fake) == [7, 8, 9]
    [failing] = first["error"]["details"]["phrases"]
    assert (failing["text"], failing["kind"], failing["heard"][0]) == (TEXT, "mismatch", BAD)
    assert TEXT in first["error"]["message"] and BAD in first["error"]["message"]
    assert first["error"]["retryable"] is False
    assert (first["data"]["spent_credits"], first["data"]["changed"]) == (21, True)
    assert [kind for kind, _ in takes.reservations(machine)].count("reserved") == 3
    assert len(list(takes.cached(machine).iterdir())) == 3
    assert files(folder) == [
        "review.json",
        "take-01.wav",
        "take-02.wav",
        "take-03.wav",
        "timings.json",
    ]
    assert (report(folder)["take"], report(folder)["verdict"]) == (3, "review")
    assert (folder / "script.json").read_bytes() == script
    before = tree(machine.store)
    fake.requests.clear()
    heard.heard.clear()

    again = takes.failed(machine, 3, "TAKE_REJECTED", *takes.take(video_id, "--execute"))

    assert fake.requests == [] and tree(machine.store) == before
    assert set(heard.heard) == {1, 2, 3}
    assert (again["data"]["spent_credits"], again["data"]["changed"]) == (0, False)
    assert again["error"]["details"]["phrases"] == first["error"]["details"]["phrases"]


def test_a_budget_for_two_takes_keeps_both_and_stops(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INV-5.11."""
    fake = serve(by_seed())
    listen(monkeypatch, BAD, BAD, BAD)
    # Each take reserves 13 and costs 7.
    video_id, folder = ready(machine, daily=21)

    document = takes.failed(machine, 6, "BUDGET_REQUIRED", *takes.take(video_id, "--execute"))

    assert len(fake.requests) == 2
    assert [a for k, a in takes.reservations(machine) if k == "reserved"] == [13, 13]
    assert (document["data"]["spent_credits"], document["data"]["changed"]) == (14, True)
    assert [t["take"] for t in document["data"]["takes"]] == [1, 2]
    assert files(folder) == ["review.json", "take-01.wav", "take-02.wav", "timings.json"]
    assert report(folder)["take"] == 2
    assert len(list(takes.cached(machine).iterdir())) == 2


def test_a_lost_answer_is_counted_and_not_asked_again(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if "seed" in json.loads(request.content):
            raise httpx.ReadTimeout("late", request=request)
        return takes.voice_of(TEXT, tone())

    fake = serve(answer)
    listen(monkeypatch, BAD, BAD, BAD)
    video_id, folder = ready(machine)

    takes.failed(machine, 8, "PROVIDER_UNAVAILABLE", *takes.take(video_id, "--execute"))

    assert seeds(fake) == [None, 1]
    assert takes.reservations(machine)[-1] == ("settled", 13)
    assert report(folder)["take"] == 1


@pytest.mark.parametrize("flags", [("--max-takes", "4"), ("--max-takes", "0")])
def test_the_cap_of_takes_cannot_be_raised(
    machine: Machine, serve: Serve, flags: tuple[str, ...]
) -> None:
    """E04-REQ-05.2."""
    fake = serve()
    video_id, _ = ready(machine)
    before = tree(machine.store)

    for extra in ((), ("--execute",)):
        takes.failed(machine, 2, "USAGE_ERROR", *takes.take(video_id, *flags, *extra))

    assert fake.requests == [] and tree(machine.store) == before


def test_fewer_takes_can_be_asked_for(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = serve(by_seed())
    listen(monkeypatch, BAD)
    video_id, _ = ready(machine)

    document = takes.failed(
        machine, 3, "TAKE_REJECTED", *takes.take(video_id, "--execute", "--max-takes", "1")
    )

    assert len(fake.requests) == 1
    assert "hasta 3" in document["error"]["hint"]


@pytest.mark.parametrize(("flags", "takes_"), [((), 3), (("--max-takes", "2"), 2)])
def test_the_estimate_is_the_worst_case(
    machine: Machine, serve: Serve, flags: tuple[str, ...], takes_: int
) -> None:
    fake = serve()
    video_id, _ = ready(machine)

    plan = machine.ok(*takes.take(video_id, *flags))["data"]["plan"]

    assert (plan["max_takes"], plan["estimated_credits"]) == (takes_, 13 * takes_)
    assert fake.requests == []


# The reviewer is not there.


def model_in_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A model of two small files, pinned, and a `sherpa_onnx` that loads it."""
    monkeypatch.setenv("MCC_CACHE_DIR", str(tmp_path / "cache"))
    folder = sherpa.model_folder(cache_folder())
    folder.mkdir(parents=True)
    pins = {}
    for name in (sherpa.MODEL_FILE, sherpa.VOCABULARY_FILE):
        (folder / name).write_bytes(b"model " + name.encode())
        pins[name] = sherpa.sha256_of(folder / name)
    monkeypatch.setattr(wiring, "_reviewer", lambda: sherpa.SherpaReviewer(cache_folder, pins))
    monkeypatch.setitem(sys.modules, "sherpa_onnx", types.SimpleNamespace())
    return folder


@pytest.mark.parametrize("broken", ["no extra", "no model", "one byte", "cannot load"])
@pytest.mark.parametrize("stored", [False, True], ids=["to-pay", "cached"])
def test_without_the_reviewer_it_exits_7_before_anything_is_paid(
    machine: Machine,
    serve: Serve,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    broken: str,
    stored: bool,
) -> None:
    """E04-REQ-04.5."""
    fake = serve()
    folder = model_in_cache(monkeypatch, tmp_path)
    if broken == "no extra":
        monkeypatch.setitem(sys.modules, "sherpa_onnx", None)
    elif broken == "no model":
        (folder / sherpa.MODEL_FILE).unlink()
    elif broken == "one byte":
        (folder / sherpa.MODEL_FILE).write_bytes(b"model model.onnX")
    video_id, video = ready(machine)
    if stored:
        takes.keep(machine, TEXT)
    before = tree(machine.store)

    takes.failed(machine, 7, "REVIEW_UNAVAILABLE", *takes.take(video_id, "--execute"))

    assert fake.requests == [] and tree(machine.store) == before
    assert not (machine.folder("uno") / "spend").exists()
    assert not (video / "voice").exists()


def test_a_reviewer_that_fails_after_a_take_buys_no_other(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Failing(FakeReviewer):
        def hear(self, samples: bytes) -> str:
            raise CommandError(REVIEW_UNAVAILABLE, "Falla.", "Mira el modelo.")

    fake = serve()
    monkeypatch.setattr(wiring, "_reviewer", lambda: Failing(lambda take: ""))
    video_id, folder = ready(machine)

    document = takes.failed(machine, 7, "REVIEW_UNAVAILABLE", *takes.take(video_id, "--execute"))

    assert len(fake.requests) == 1
    assert document["data"]["spent_credits"] == 7 and document["data"]["takes"] == []
    assert len(list(takes.cached(machine).iterdir())) == 1
    assert list((folder / "voice").iterdir()) == []


# `mcc voice review`.


def test_review_names_the_repeated_phrase_and_writes_only_its_report(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = serve()
    video_id, folder = ready(machine)
    listen(monkeypatch, TEXT)
    machine.ok(*takes.take(video_id, "--execute"))
    listen(monkeypatch, BAD)
    before = tree(machine.store)

    dry = machine.ok(*review(video_id, "--dry-run"))["data"]

    assert tree(machine.store) == before
    assert (dry["verdict"], dry["changed"], dry["path"]) == ("review", False, None)

    data = machine.ok(*review(video_id))["data"]

    [finding] = data["findings"]
    assert (finding["phrase"], finding["text"], finding["kind"], finding["heard"][0]) == (
        0,
        TEXT,
        "mismatch",
        BAD,
    )
    assert data["changed"] is True and report(folder)["findings"] == data["findings"]
    after = tree(machine.store)
    assert after != before and len(fake.requests) == 1
    (folder / "voice" / "review.json").unlink()
    listen(monkeypatch, TEXT)
    machine.ok(*review(video_id))
    again = tree(machine.store)
    assert again == before
    assert machine.ok(*review(video_id))["data"]["changed"] is False


def test_review_reads_the_take_the_report_names_with_the_seed_it_had(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(by_seed())
    listen(monkeypatch, BAD, TEXT)
    video_id, folder = ready(machine)
    machine.ok(*takes.take(video_id, "--execute"))
    scripts.write(folder / "script.json", scripts.script(paragraphs=["Otro texto."]))
    heard = listen(monkeypatch, BAD, TEXT)

    data = machine.ok(*review(video_id))["data"]

    assert (data["take"], data["seed"], data["verdict"]) == (2, 1, "clean")
    assert set(heard.heard) == {2}


def test_review_without_a_take_or_with_what_is_not_its_audio(
    machine: Machine, serve: Serve
) -> None:
    serve()
    video_id, folder = ready(machine)

    takes.failed(machine, 4, "TAKE_NOT_FOUND", *review(video_id))
    machine.ok(*takes.take(video_id, "--execute"))
    voice = folder / "voice"
    (voice / "take-01.wav").write_bytes(_wav(1.0))
    takes.failed(machine, 3, "MANIFEST_INVALID", *review(video_id))
    (voice / "review.json").write_text("{}", encoding="utf-8")
    takes.failed(machine, 3, "MANIFEST_INVALID", *review(video_id))
    (voice / "review.json").unlink()
    (voice / "timings.json").write_text("{}", encoding="utf-8")
    takes.failed(machine, 3, "MANIFEST_INVALID", *review(video_id))


def _wav(seconds: float) -> bytes:
    return tone(seconds, form="wav")


def test_review_writes_through_no_link(machine: Machine, serve: Serve, tmp_path: Path) -> None:
    serve()
    video_id, folder = ready(machine)
    machine.ok(*takes.take(video_id, "--execute"))
    original = tmp_path / "original"
    original.write_bytes(b"keep me")
    target = folder / "voice" / "review.json"
    target.unlink()
    target.symlink_to(original)

    takes.failed(machine, 3, "MANIFEST_INVALID", *review(video_id))

    assert original.read_bytes() == b"keep me"


def test_review_stays_in_its_project(machine: Machine, serve: Serve) -> None:
    """INV-13."""
    serve()
    video_id, _ = ready(machine)
    other, path = scripts.new(machine, scripts.script(paragraphs=[TEXT]), project_id="dos")
    takes.budget(machine, project="dos")
    machine.ok(*takes.take(video_id, "--execute"))
    machine.ok(*takes.take(other, "--execute", project="dos"))
    (path.parent / "voice" / "review.json").unlink()
    uno = tree(machine.folder("uno"))
    before = tree(machine.store)

    takes.failed(machine, 4, "VIDEO_NOT_FOUND", *review(video_id, project="dos"))
    assert tree(machine.store) == before
    machine.ok(*review(other, project="dos"))

    assert tree(machine.folder("uno")) == uno
    assert (path.parent / "voice" / "review.json").is_file()


def test_an_archived_project_is_only_reviewed_dry(machine: Machine, serve: Serve) -> None:
    serve()
    video_id, _ = ready(machine)
    machine.ok(*takes.take(video_id, "--execute"))
    machine.ok("project", "archive", "uno")
    before = tree(machine.store)

    takes.failed(machine, 5, "INVALID_TRANSITION", *review(video_id))
    machine.ok(*review(video_id, "--dry-run"))

    assert tree(machine.store) == before


# What the reviewer cannot write.


@pytest.mark.parametrize("flags", [(), ("--execute",)], ids=["plan", "execute"])
def test_a_figure_in_the_script_is_refused_before_anything_is_paid(
    machine: Machine, serve: Serve, flags: tuple[str, ...]
) -> None:
    fake = serve()
    video_id, _ = takes.new(machine, [TEXT, "Fue en 1956."])
    takes.budget(machine)
    before = tree(machine.store)

    for order in (takes.take(video_id, *flags), scripts.validate(video_id)):
        error = takes.failed(machine, 3, "SCRIPT_INVALID", *order)["error"]
        assert "«Fue en 1956.»" in error["message"] and "con letras" in error["message"]
        assert error["details"]["field"] == "/paragraphs/1"

    assert fake.requests == [] and tree(machine.store) == before
    assert not (machine.folder("uno") / "spend").exists()


@pytest.mark.parametrize("flags", [(), ("--dry-run",)])
def test_review_refuses_a_take_whose_phrases_have_figures(
    machine: Machine, serve: Serve, flags: tuple[str, ...]
) -> None:
    serve()
    video_id, folder = ready(machine)
    machine.ok(*takes.take(video_id, "--execute"))
    times = folder / "voice" / "timings.json"
    times.write_text(times.read_text(encoding="utf-8").replace(TEXT, "Hola 1956."), "utf-8")
    before = tree(machine.store)

    error = takes.failed(machine, 3, "SCRIPT_INVALID", *review(video_id, *flags))["error"]

    assert "«Hola 1956.»" in error["message"] and tree(machine.store) == before


# A reviewer that hears nothing.


@pytest.mark.parametrize("nothing", ["", " . "])
def test_a_take_of_which_nothing_is_heard_stops_the_loop(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch, nothing: str
) -> None:
    fake = serve()
    heard = listen(monkeypatch, nothing, nothing, nothing)
    video_id, folder = ready(machine)

    document = takes.failed(machine, 7, "REVIEW_UNAVAILABLE", *takes.take(video_id, "--execute"))

    assert len(fake.requests) == 1 and set(heard.heard) == {1}
    assert "7 créditos" in document["error"]["message"]
    assert (document["data"]["spent_credits"], document["data"]["takes"]) == (7, [])
    assert len(list(takes.cached(machine).iterdir())) == 1
    assert list((folder / "voice").iterdir()) == []

    again = takes.failed(machine, 7, "REVIEW_UNAVAILABLE", *takes.take(video_id, "--execute"))

    assert len(fake.requests) == 1 and again["data"]["spent_credits"] == 0


def test_review_of_which_nothing_is_heard_writes_nothing(
    machine: Machine, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve()
    video_id, _ = ready(machine)
    machine.ok(*takes.take(video_id, "--execute"))
    listen(monkeypatch, "")
    before = tree(machine.store)

    takes.failed(machine, 7, "REVIEW_UNAVAILABLE", *review(video_id))

    assert tree(machine.store) == before
