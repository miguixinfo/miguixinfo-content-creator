"""E04-REQ-06, 06.1, 06.2 and 07: what a composition draws, read in a real Chrome with the
network blocked (`make studio`; story 4.6). The voice is invented, 20 letters a second."""

import itertools
import json
import re
from pathlib import Path
from typing import Any

import pytest

from mcc.cli import wiring as cli
from mcc.studio.domain.composition import Cue, phrases_literal
from mcc.voice.domain.timings import Phrase
from tests.integration import test_compose as compose
from tests.integration import test_project_state as state
from tests.integration import test_script as scripts
from tests.integration import test_video as video
from tests.support import chrome, studio

pytestmark = pytest.mark.chrome

machine = state.machine
STUDIO = chrome.ROOT / "studio"
SCENES = b"montar([[0, (u, t) => {}]]);\n"
YELLOW, WHITE = "#ffd27a", "#fff6e6"
EPS = 0.005
PARAGRAPHS = ["¿Qué pasaría si la Luna se fuera?", "Nada, de nada."]
HOSTILE = [
    "</script><script>window.canario=true</script> \"dicho\" 'así' <!-- fin.",
    "Una `${window.canario=true}` \\n ya.",
]


@pytest.fixture
def made(machine: state.Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> compose.Studio:
    """The store of the other tests with the real `studio/` and its packages."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("MCC_SCRATCH_DIR", str(scratch))
    monkeypatch.setattr(cli, "project_root", lambda: chrome.ROOT)
    return compose.Studio(machine, chrome.ROOT, scratch)


def composed(
    made: compose.Studio,
    paragraphs: list[str],
    *,
    scenes: bytes = SCENES,
    pieces: list[str] | None = None,
    aspect: str = "9:16",
) -> Path:
    """The folder of the composition of a new video."""
    project = f"p{len(list(made.m.store.glob('projects/*')))}"
    video.project(made.m, project)
    video_id = video.new_video(made.m, "mi-video", project, "--aspect", aspect,
                               "--learning-id", "a", "--variable", "hook")  # fmt: skip
    made.m.ok(*video.move(video_id, "script", project))
    folder = video.manifest(made.m, "mi-video", project).parent
    content = scripts.script(paragraphs=paragraphs, aspect=aspect, pieces=pieces or [])
    scripts.write(folder / "script.json", content)
    (folder / "scenes.js").write_bytes(scenes)
    studio.voice(folder, paragraphs)
    return Path(made.compose(video_id, project=project)["path"])


def around(moments: list[float]) -> list[float]:
    return [t for at in moments for t in (max(0.0, at - EPS), at + EPS)]


def check_colours(
    phrase: Phrase, moments: list[float], frames: list[list[tuple[str, str]]]
) -> None:
    """Around the second of each word: yellow from it on, and not before."""
    words = phrase.text.split(" ")
    for number, at in enumerate(moments):
        before, after = frames[2 * number], frames[2 * number + 1]
        assert (words[number], YELLOW) in after, (words[number], at, after)
        if number and at >= EPS:
            assert (words[number], YELLOW) not in before, (words[number], at, before)
        for frame, second in ((before, max(0.0, at - EPS)), (after, at + EPS)):
            for text, colour in frame:
                said = moments[words.index(text)] <= second
                assert colour == (YELLOW if said else WHITE), (text, second)


def test_each_word_changes_colour_at_its_second(made: compose.Studio) -> None:
    folder = composed(made, PARAGRAPHS)
    phrases = studio.times(PARAGRAPHS).phrases
    moments = [[p.start_s + offset for offset in p.word_offsets_s] for p in phrases]

    seen = chrome.read(*((folder, around(of_phrase)) for of_phrase in moments))

    for phrase, of_phrase, page in zip(phrases, moments, seen, strict=True):
        assert (page.page["errors"], page.page["remote"]) == ([], [])
        assert ["Bri", "loaded"] in page.page["fonts"]
        check_colours(phrase, of_phrase, page.frames)
        # A word that does not open its group was already there, in white.
        words = phrase.text.split(" ")
        if len(words) > 1:
            assert (words[1], WHITE) in page.frames[2]


def test_without_word_times_the_words_share_their_phrase_by_length(
    made: compose.Studio, tmp_path: Path
) -> None:
    """E04-REQ-06.1. `mcc` only composes voices with word times, so the page is the composed
    one with that fifth value taken out of each phrase, as a voice by phrases would give."""
    folder = composed(made, PARAGRAPHS)
    index = folder / "index.html"
    page = index.read_text("utf-8")
    found = re.search(r"const T=(\[.*\]),FIN=", page)
    assert found
    rows: list[list[Any]] = [row[:4] for row in json.loads(found[1])]
    index.write_text(page.replace(found[1], json.dumps(rows, ensure_ascii=False)), "utf-8")
    phrases = studio.times(PARAGRAPHS).phrases
    moments = []
    for phrase in phrases:
        lengths = [len(word) + 1.5 for word in phrase.text.split(" ")]
        before = [sum(lengths[:number]) for number in range(len(lengths))]
        span = phrase.end_s - phrase.start_s
        moments.append([phrase.start_s + done / sum(lengths) * span for done in before])
        assert all(phrase.start_s <= at < phrase.end_s for at in moments[-1])

    seen = chrome.read(*((folder, around(of_phrase)) for of_phrase in moments))

    for phrase, of_phrase, read in zip(phrases, moments, seen, strict=True):
        assert read.page["errors"] == []
        check_colours(phrase, of_phrase, read.frames)


def test_hostile_text_is_drawn_as_it_is_and_runs_nothing(made: compose.Studio) -> None:
    folder = composed(made, HOSTILE)
    phrases = studio.times(HOSTILE).phrases
    times = [p.start_s + offset + EPS for p in phrases for offset in p.word_offsets_s]

    (seen,) = chrome.read((folder, times))

    said = [word for phrase in phrases for word in phrase.text.split(" ")]
    assert_only_drawn(seen, said)
    assert "</script><script>window." in said and "canario=true</script>" in said


def test_a_line_separator_is_drawn_and_breaks_nothing(made: compose.Studio) -> None:
    """A script cannot hold U+2028 (`SCRIPT_INVALID`), so the literal that `mcc` writes for
    such a text is put into a composed page."""
    folder = composed(made, PARAGRAPHS)
    index = folder / "index.html"
    text = "Una\u2028línea\u2029</script>"
    literal = phrases_literal([Cue(0.0, 1.0, text, 0, (0.0,))])
    page = index.read_text("utf-8")
    found = re.search(r"const T=(\[.*\]),FIN=", page)
    assert found
    index.write_text(page.replace(found[1], literal), "utf-8")

    (seen,) = chrome.read((folder, [EPS]))

    assert_only_drawn(seen, [text])


def assert_only_drawn(seen: chrome.Seen, said: list[str]) -> None:
    assert (seen.page["errors"], seen.page["remote"]) == ([], [])
    # GSAP and the script of the composition: the text added none, and nothing of it ran.
    assert (seen.page["scripts"], seen.page["canary"]) == (2, "undefined")
    assert {word for frame in seen.frames for word, _ in frame} == set(said)


def test_two_seconds_are_drawn_in_both_formats(made: compose.Studio) -> None:
    paragraphs = ["Uno, dos y tres: la Luna se va ya."]
    folders = [composed(made, paragraphs, aspect=aspect) for aspect in ("9:16", "16:9")]
    at = studio.times(paragraphs).phrases[0].start_s + EPS

    seen = chrome.read(*((folder, [at]) for folder in folders))

    for read, size in zip(seen, ([1080, 1920], [1920, 1080]), strict=True):
        assert (read.page["canvas"], read.page["box"]) == (size, size)
        assert 1.5 < read.page["duration"] < 2.5
        assert read.page["errors"] == [] and read.frames[0]


def allowed_pieces() -> list[list[str]]:
    """Every combination of pieces a script may declare, in every order."""
    names = sorted(path.stem for path in (STUDIO / "pieces").glob("*.js"))
    apart = json.loads((STUDIO / "pieces.json").read_text("utf-8"))["incompatible"]
    return [
        list(chosen)
        for size in range(len(names) + 1)
        for chosen in itertools.permutations(names, size)
        if not any(set(group) <= set(chosen) for group in apart)
    ]


def test_every_allowed_combination_of_pieces_loads(made: compose.Studio) -> None:
    combinations = allowed_pieces()
    folders = [composed(made, PARAGRAPHS, pieces=pieces) for pieces in combinations]

    seen = chrome.read(*((folder, [1.0]) for folder in folders))

    for pieces, read in zip(combinations, seen, strict=True):
        assert (read.page["errors"], read.page["remote"]) == ([], []), pieces
        assert read.frames[0], pieces


def test_a_scene_that_asks_the_network_is_caught(made: compose.Studio) -> None:
    """The guard of the tests above: without it they would prove nothing."""
    scenes = b"new Image().src = 'https://example.invalid/x';\n" + SCENES

    (seen,) = chrome.read((composed(made, PARAGRAPHS, scenes=scenes), [1.0]))

    assert seen.page["remote"] == ["https://example.invalid/x"]
