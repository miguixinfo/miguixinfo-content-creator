"""The studio in git (AD-17, AD-26) and the pure rules of a composition."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.studio.domain.composition import Cue, fingerprint, page, phrases_literal
from mcc.voice.domain.speech import Alignment
from mcc.voice.domain.timings import Take, phrase_texts, timings

ROOT = Path(__file__).resolve().parents[2]
STUDIO = ROOT / "studio"
# The engine and the pieces are the very files of the current system (story 4.6): a change
# that can be seen is engine `v2`, and a change of these hashes has to say why.
FROZEN = {
    "engine/v1/motor.js": "d67656a78341c1aec66ab3344b4315ebcfdabda7c5cffb80b5993c85e3051683",
    "pieces/loteria.js": "e76b9ea965cac1d24b9ad9269563018695428f6336774d82731426523a702cc6",
    "pieces/noche.js": "4119aeeab228af70d89c3b5539e5c61086ebe061d02a0cb80b300aa217dc95fd",
}


@pytest.mark.parametrize("name", FROZEN)
def test_the_engine_and_the_pieces_are_those_of_today(name: str) -> None:
    assert hashlib.sha256((STUDIO / name).read_bytes()).hexdigest() == FROZEN[name]


def test_there_are_no_other_engines_or_pieces_unchecked() -> None:
    found = {
        path.relative_to(STUDIO).as_posix()
        for folder in ("engine", "pieces")
        for path in (STUDIO / folder).rglob("*")
        if path.is_file()
    }

    assert found == set(FROZEN)


def test_git_keeps_the_studio_byte_for_byte() -> None:
    assert "studio/** -text" in (ROOT / ".gitattributes").read_text("utf-8").splitlines()


@pytest.mark.parametrize("name", [*FROZEN, "templates/v1.html"])
def test_the_studio_loads_nothing_from_the_network(name: str) -> None:
    text = (STUDIO / name).read_text("utf-8")

    assert re.search(r"https?:|//[a-z]+\.[a-z]|\bfetch\(|XMLHttpRequest|@import", text) is None


def test_the_versions_are_exact_and_locked() -> None:
    package = json.loads((STUDIO / "package.json").read_text("utf-8"))
    lock = json.loads((STUDIO / "package-lock.json").read_text("utf-8"))
    pinned = {
        "@fontsource-variable/bricolage-grotesque": "5.3.2",
        "gsap": "3.15.0",
        "hyperframes": "0.10.59",
    }

    assert package["dependencies"] == pinned
    assert lock["packages"][""]["dependencies"] == pinned
    assert {name: lock["packages"][f"node_modules/{name}"]["version"] for name in pinned} == pinned
    assert all(
        entry["resolved"].startswith("https://registry.npmjs.org/") and entry["integrity"]
        for path, entry in lock["packages"].items()
        if path
    )


def test_the_factory_declares_the_studio() -> None:
    contract = yaml.safe_load((ROOT / "factory.yml").read_text("utf-8"))

    assert contract["components"]["studio"] == {"paths": ["studio/"], "make_targets": ["check"]}


def today(aspect: str, t: dict[str, Any], engine: str, scenes: str) -> str:
    """The page as `montar.sh` writes it (AD-28)."""
    width, height, resolution = (
        (1920, 1080, "landscape") if aspect == "16:9" else (1080, 1920, "portrait")
    )
    end = t["fin"]
    return f"""<!doctype html>
<html lang="es" data-resolution="{resolution}"><head><meta charset="UTF-8"/><meta name="viewport" content="width={width}, height={height}"/><script src="assets/gsap.min.js"></script>
<style>@font-face{{font-family:Bri;src:url(assets/f.woff2) format("woff2");font-weight:200 800}}*{{margin:0;padding:0;box-sizing:border-box}}html,body{{width:{width}px;height:{height}px;overflow:hidden;background:#0d0a14}}#root{{position:relative;width:{width}px;height:{height}px;font-family:Bri}}#c{{position:absolute;inset:0}}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{end}" data-width="{width}" data-height="{height}"><canvas id="c" width="{width}" height="{height}"></canvas>
<audio id="voz" src="assets/voz.wav" data-start="0" data-duration="{end - 0.3:.2f}" data-track-index="1" data-volume="1"></audio></div>
<script>window.ANCHO={width};window.ALTO={height};const T={json.dumps(t["frases"], ensure_ascii=False)},FIN={end};
{engine}
{scenes}</script></body></html>"""  # noqa: E501


@pytest.mark.parametrize("aspect", ["9:16", "16:9"])
@pytest.mark.parametrize("duration", [28.4, 28.0, 7.05])
def test_the_page_is_the_one_of_today(aspect: str, duration: float) -> None:
    cues = [
        Cue(0.0, 1.5, "¿Sí, “Venus”?", 0, (0.0, 0.512)),
        Cue(1.82, 3.004, "No.", 1, (0.0,)),
    ]
    phrases = [[c.start_s, c.end_s, c.text, c.paragraph, list(c.word_offsets_s)] for c in cues]
    engine = (STUDIO / "engine/v1/motor.js").read_bytes()
    piece = (STUDIO / "pieces/noche.js").read_bytes()
    scenes = b"montar([]);\n"

    made = page(
        (STUDIO / "templates/v1.html").read_bytes(),
        aspect=aspect,
        duration_s=duration,
        cues=cues,
        engine=engine,
        pieces=[piece],
        scenes=scenes,
    )

    expected = today(
        aspect, {"frases": phrases, "fin": duration}, engine.decode(), (piece + scenes).decode()
    )
    assert made == expected.encode("utf-8")


def test_no_tag_of_the_text_reaches_the_page() -> None:
    literal = phrases_literal([Cue(0.0, 1.0, "</script><!-- a<b", 0, (0.0, 0.5))])

    assert "<" not in literal
    assert json.loads(literal)[0][2] == "</script><!-- a<b"


def test_the_fingerprint_is_one_canonical_document() -> None:
    inputs = {"b": "2", "a": "1"}
    canonical = (
        '{"aspect":"9:16","engine":"v1","fps":30,"inputs":{"a":"1","b":"2"},'
        '"pieces":["x","y"],"version":1}'
    )

    mark = fingerprint("v1", ["x", "y"], "9:16", 30, inputs)

    assert mark == hashlib.sha256(canonical.encode()).hexdigest()
    assert mark == fingerprint("v1", ["x", "y"], "9:16", 30, {"a": "1", "b": "2"})
    others = [
        fingerprint("v2", ["x", "y"], "9:16", 30, inputs),
        fingerprint("v1", ["y", "x"], "9:16", 30, inputs),
        fingerprint("v1", ["x", "y"], "16:9", 30, inputs),
        fingerprint("v1", ["x", "y"], "9:16", 25, inputs),
        fingerprint("v1", ["x", "y"], "9:16", 30, inputs | {"a": "3"}),
        fingerprint("v1", ["x", "y"], "9:16", 30, {"a": "1"}),
    ]
    assert len({mark, *others}) == 7


@pytest.mark.parametrize("single_take", [False, True])
def test_the_phrases_of_a_script_are_those_of_its_times(single_take: bool) -> None:
    """Composing compares the times with the phrases of the script, so both cut alike, also
    the signs that become a phrase of their own in a single take."""
    paragraphs = ("...Uno, dos.", "...Tres  cuatro: cinco.", "Seis.")
    texts = (" ".join(paragraphs),) if single_take else paragraphs
    takes = [
        Take(
            Alignment(
                tuple(text),
                tuple(i / 20 for i in range(len(text))),
                tuple((i + 1) / 20 for i in range(len(text))),
            ),
            len(text) * 2205,
        )
        for text in texts
    ]

    cut = phrase_texts(paragraphs, single_take)

    made = timings(paragraphs, single_take, takes)
    assert cut == tuple((phrase.text, phrase.paragraph) for phrase in made.phrases)
    assert ("...", 1) in cut or not single_take
