"""What the files of the old studio are and what each becomes. Pure: nothing is read here.

Nothing is made up and nothing is corrected: a script keeps its words, and the scenes of a
video are copied byte for byte (AD-28). Only the names of the fields change, so that the key
of every voice already paid stays the same (AD-16).
"""

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

# How the old studio is named in the store, whatever folder `--from` points at.
ORIGIN: Final = "estudio"
VIDEOS: Final = "videos"
ASSETS: Final = "assets"
CACHE: Final = "cache-voz"
FOLDERS: Final = (VIDEOS, ASSETS, CACHE)
FONT: Final = "assets/f.woff2"
ENGINE: Final = "motor.js"
# The pieces that the old studio joined in front of a body, by their name in `studio/pieces/`.
PIECES: Final = {"_loteria.js": "loteria", "_noche.js": "noche"}
# Two scripts are not titled like the video they belong to. It goes after the cutover.
TITLES: Final = {
    "¿No te ha tocado el Gordo? Era casi imposible": "¿No te ha tocado el Gordo?",
    "¿Hay números con más suerte en el Gordo?": "Los números con más suerte",
}
# What `voz.py` uses when a script names no model; it is part of the key.
MODEL: Final = "eleven_multilingual_v2"
_SLUG_LENGTH: Final = 64

SCRIPT: Final = "script"
BODY: Final = "body"
SCENES: Final = "scenes"
VOICE: Final = "voice"
PIECE: Final = "piece"
MOTOR: Final = "motor"
TYPEFACE: Final = "typeface"
LEFT: Final = "left"

_NAME: Final = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_VIDEO_FILE: Final = re.compile(rf"videos/({_NAME})(\.body\.js|\.js|\.json)", re.ASCII)
_VOICE_FILE: Final = re.compile(r"cache-voz/((?:fernando|tony)-[0-9a-f]{16}\.json)", re.ASCII)
# What stays where it is: its reason and what does its job now.
_LEFT: Final[dict[str, tuple[str, str | None]]] = {
    "LEEME.md": ("notes", None),
    "assets/gsap.min.js": ("from_npm", "studio/package.json"),
    "hyperframes.json": ("replaced", "studio/templates/v1.html"),
    "meta.json": ("replaced", "studio/templates/v1.html"),
    "package.json": ("replaced", "studio/package.json"),
    "videos/1-index.html": ("before_engine", None),
}
_SCRIPTS: Final = (".py", ".sh", ".mjs")
# Fields of a legacy script that have a place in the new one.
_KNOWN: Final = frozenset(
    {
        "titulo",
        "parrafos",
        "capitulos",
        "voz",
        "modelo",
        "ajustes",
        "velocidad_eleven",
        "semilla",
        "toma_unica",
    }
)


@dataclass(frozen=True)
class Kind:
    """What a file is. `name` is the video, the piece or the voice file it is about."""

    kind: str
    name: str = ""
    reason: str = ""
    replaced_by: str | None = None


def kind_of(path: str) -> Kind:
    """`path` is relative to the studio. Anything not known here is left out and named."""
    if path == FONT:
        return Kind(TYPEFACE)
    if path == ENGINE:
        return Kind(MOTOR, replaced_by="studio/engine/v1/motor.js")
    if path in _LEFT:
        reason, replaced_by = _LEFT[path]
        return Kind(LEFT, reason=reason, replaced_by=replaced_by)
    folder, _, file = path.rpartition("/")
    if folder == VIDEOS and file in PIECES:
        return Kind(PIECE, PIECES[file], replaced_by=f"studio/pieces/{PIECES[file]}.js")
    if found := _VIDEO_FILE.fullmatch(path):
        name, ending = found.groups()
        return Kind({".body.js": BODY, ".js": SCENES, ".json": SCRIPT}[ending], name)
    if found := _VOICE_FILE.fullmatch(path):
        return Kind(VOICE, found[1])
    if not folder and file.endswith(_SCRIPTS):
        return Kind(LEFT, reason="replaced_by_mcc", replaced_by="mcc")
    return Kind(LEFT, reason="unknown_file")


class Invalid(ValueError):
    """A script that cannot be converted; the message is a reason, never its content."""


@dataclass(frozen=True)
class Converted:
    title: str
    # Without `pieces`, which the scenes decide.
    document: Mapping[str, Any]
    aspect: str
    length_class: str
    # Fields of the legacy script that have no place in the new one, and why.
    dropped: tuple[tuple[str, str], ...]


def convert(content: bytes) -> Converted:
    """`videos/N.json` as a `script.json`. What is missing stays missing."""
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_once)
    except (ValueError, RecursionError) as error:
        raise Invalid("invalid_json") from error
    if not isinstance(data, dict):
        raise Invalid("invalid_script")
    try:
        # Half of a surrogate pair is valid JSON and cannot be written anywhere.
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except (UnicodeEncodeError, RecursionError) as error:
        raise Invalid("invalid_script") from error
    title, chapters = data.get("titulo"), data.get("capitulos")
    paragraphs = data.get("parrafos")
    if chapters is not None:
        # One list in order: the scenes go by the number of the phrase.
        if paragraphs is not None or not isinstance(chapters, list):
            raise Invalid("invalid_script")
        paragraphs = []
        for chapter in chapters:
            if not isinstance(chapter, dict) or not isinstance(chapter.get("parrafos"), list):
                raise Invalid("invalid_script")
            paragraphs += chapter["parrafos"]
    if not isinstance(title, str) or not title.strip():
        raise Invalid("invalid_script")
    if not isinstance(paragraphs, list) or not paragraphs:
        raise Invalid("invalid_script")
    if not all(isinstance(paragraph, str) for paragraph in paragraphs):
        raise Invalid("invalid_script")
    aspect = "9:16" if chapters is None else "16:9"
    document: dict[str, Any] = {"schema_version": 1, "title": title, "paragraphs": paragraphs}
    if "voz" in data:
        document["voice"] = _voice(data)
    document["aspect"] = aspect
    dropped = [(name, "unknown_field") for name in data if name not in _KNOWN]
    dropped = [(name, "only_for_voice_c" if name == "velocidad" else why) for name, why in dropped]
    if "voz" not in data:
        # Without a voice they say nothing.
        dropped += [(name, "no_voice") for name in data if name in _KNOWN - _WITHOUT_VOICE]
    if chapters is not None and any(set(chapter) - {"parrafos"} for chapter in chapters):
        dropped.append(("capitulos[].titulo", "chapters_are_joined"))
    return Converted(
        title, document, aspect, "short" if chapters is None else "largo", tuple(dropped)
    )


_WITHOUT_VOICE: Final = frozenset({"titulo", "parrafos", "capitulos"})


def _voice(data: Mapping[str, Any]) -> dict[str, Any]:
    name = data["voz"]
    voice: dict[str, Any] = {
        "provider": "elevenlabs",
        # `voz.py` takes the name in any case.
        "voice_ref": name.lower() if isinstance(name, str) else name,
        "model": data.get("modelo", MODEL),
    }
    settings = data.get("ajustes")
    speed = data.get("velocidad_eleven")
    if isinstance(settings, dict):
        settings = dict(settings)
        # `voz.py` adds the speed to the settings; the field of the script wins.
        if "speed" in settings:
            said = settings.pop("speed")
            speed = said if speed is None else speed
    # Empty settings are not sent, so they are not written.
    if settings is not None and settings != {}:
        voice["settings"] = settings
    if speed is not None:
        voice["speed"] = speed
    if data.get("semilla") is not None:
        voice["seed"] = data["semilla"]
    if data.get("toma_unica"):
        voice["single_take"] = True
    return voice


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise Invalid("invalid_json")
    return found


def script_bytes(document: Mapping[str, Any]) -> bytes:
    # Numbers are written as they were read: `1.0` and `1` are different keys.
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


_DEFINITION: Final = re.compile(r"^function\s+([A-Za-z_$][\w$]*)", re.MULTILINE)
_OWN: Final = r"(?:function\s+{0}\b|\b(?:const|let|var)\s+{0}\s*=)"


def pieces_of(body: str, pieces: Mapping[str, str]) -> tuple[str, ...]:
    """The pieces whose functions a body calls and does not define itself.

    `pieces` is the code of each one. A name that two pieces define tells nothing.
    """
    defined = {name: set(_DEFINITION.findall(code)) for name, code in pieces.items()}
    used = []
    for piece, names in sorted(defined.items()):
        others = set().union(*(found for other, found in defined.items() if other != piece))
        if any(
            re.search(rf"(?<![\w$.]){re.escape(name)}\(", body)
            and not re.search(_OWN.format(re.escape(name)), body)
            for name in names - others
        ):
            used.append(piece)
    return tuple(used)


def title_key(title: str) -> str:
    """Without case, accents or signs."""
    plain = "".join(
        char
        for char in unicodedata.normalize("NFD", title.casefold())
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def card_title(title: str) -> str:
    """The key of the video a script belongs to."""
    fixed = {title_key(script): title_key(video) for script, video in TITLES.items()}
    key = title_key(title)
    return fixed.get(key, key)


def slug(title: str, number: str) -> str:
    """Of the video of a script without one: two scripts may share their title."""
    words = title_key(title).replace(" ", "-")
    room = _SLUG_LENGTH - len(number) - 1
    words = words[:room].strip("-") if room > 0 else ""
    return f"{words}-{number}" if words else f"guion-{number}"[:_SLUG_LENGTH]


def script_order(names: Sequence[str]) -> list[str]:
    """2 before 10; names that are not numbers go last."""
    return sorted(names, key=lambda n: (0, int(n), "") if n.isdigit() else (1, 0, n))
