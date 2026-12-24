"""What the knowledge files of the legacy folder say and where each goes (E03-REQ-01, 02).

Pure: nothing is read here. The body of a card is never touched.
"""

import re
from dataclasses import dataclass
from typing import Final

from mcc.shared.domain.secrets import looks_secret

ROOT: Final = "cerebro"
# Where the legacy system lives: a card that names it is about this project.
HOME: Final = "/mnt/project-files"
LEARNINGS: Final = "aprendizajes"
NICHES: Final = "nichos"
# The folders of cards, by the type of what they hold.
CARD_FOLDERS: Final = {
    LEARNINGS: "learning",
    "herramientas": "tool",
    NICHES: "niche",
    "plataformas": "platform",
}
TEMPLATES: Final = "plantillas"
VIDEO_FOLDER: Final = "videos"
FOLDERS: Final = (*CARD_FOLDERS, TEMPLATES, VIDEO_FOLDER)
VOICE_FILE: Final = "herramientas/voz.md"
# What a video file holds that does not come in with its video.
NOT_COPIED: Final = ("mediciones", "notas")

# What does not come in because something else does its job: reason and what that is.
REPLACED: Final[dict[str, tuple[str, str | None]]] = {
    "INDICE.md": ("generated", "brain/INDEX.md"),
    "cerebro.py": ("replaced_by_mcc", "mcc brain"),
    "LEEME.md": ("replaced", "brain/AGENTS.md"),
    "plantillas/aprendizaje.md": ("replaced", "brain/templates/learning.md"),
    "plantillas/herramienta.md": ("replaced", "brain/templates/tool.md"),
    "plantillas/nicho.md": ("replaced", "brain/templates/niche.md"),
    "plantillas/plataforma.md": ("replaced", "brain/templates/platform.md"),
    "plantillas/video.json": ("replaced", "schemas/video.schema.json"),
}

# Name in the header of a legacy card -> name in the new one.
FIELDS: Final = {
    "nombre": "name",
    "estado": "status",
    "actualizado": "updated",
    "resumen": "summary",
}
_SCOPE_FIELDS: Final = ("nicho", "red")
# `todos` and `todas` mean no narrowing.
_ANY: Final = ("", "todos", "todas")
_MARK: Final = "---"
# The old folders, also written as `./x/`, `../x/`, `~/…/x/` or `/x/`.
_OLD_FOLDER: Final = re.compile(
    r"(?<![\w/.~-])(?:\.{1,2}/|~/(?:[\w.-]+/)*|/)*(cerebro|diario|estudio|publicacion)/",
    re.IGNORECASE,
)
# What may stand between the words of a name: a line break, spaces, Markdown.
_BETWEEN: Final = r"[\W_]{0,5}"
_POST: Final = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)/?$")


class Refused(Exception):
    """A card that cannot be imported. It names the field, never its value."""

    def __init__(self, reason: str, field: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.field = field


@dataclass(frozen=True)
class LegacyCard:
    name: str
    status: str
    updated: str
    summary: str
    niche: str | None
    platform: str | None
    body: str


def card(text: str, learning: bool) -> LegacyCard:
    """Read as `cerebro.py` does: a value is all that follows the first colon of its line."""
    # A byte order mark is not part of the header; the body is what follows it, as it is.
    lines = text.removeprefix("\ufeff").split("\n")
    marks = [number for number, line in enumerate(lines) if line.rstrip("\r") == _MARK]
    if len(marks) < 2 or marks[0] != 0:
        raise Refused("no_header")
    # Before anything else, so that no later reason can quote it.
    header: dict[str, str] = {}
    for line in lines[1 : marks[1]]:
        key, colon, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if looks_secret(f"{key}: {value}"):
            raise Refused("secret_like_value", "header" if looks_secret(key) else key)
        if colon:
            if key in header:
                # The last one would win and the other be lost.
                raise Refused("duplicate_field", key if key.isidentifier() else "header")
            header[key] = value
        elif key:
            raise Refused("invalid_header")
    body = "\n".join(lines[marks[1] + 1 :])
    if looks_secret(body):
        raise Refused("secret_like_value", "body")
    if looks_secret(text):
        raise Refused("secret_like_value", "header")
    known = (*FIELDS, *(_SCOPE_FIELDS if learning else ()))
    for key in header:
        if key not in known:
            # What would be lost is not left out in silence.
            raise Refused("unknown_field", key if key.isidentifier() else "header")
    for key in FIELDS:
        if not header.get(key):
            raise Refused("missing_field", key)
    niche, platform = (
        None if header.get(key, "") in _ANY else header[key] for key in _SCOPE_FIELDS
    )
    return LegacyCard(
        header["nombre"],
        header["estado"],
        header["actualizado"],
        header["resumen"],
        niche,
        platform,
        body,
    )


@dataclass(frozen=True)
class Marks:
    """What gives away that a text is about the project being imported."""

    handle: str
    name: str
    project_id: str
    # The legacy folder, in every way it may be written.
    folders: tuple[str, ...]
    # Of its videos.
    slugs: tuple[str, ...] = ()
    posts: tuple[str, ...] = ()


def names_the_account(text: str, marks: Marks) -> bool:
    """Whether a text names the account, its videos or the legacy folder. In doubt it does."""
    for name in (marks.handle, marks.name, marks.project_id):
        parts = [re.escape(part) for part in re.split(r"[\W_]+", name) if part]
        if parts and _word(_BETWEEN.join(parts), text):
            return True
    if any(_word(re.escape(slug), text, after="|-[^\\W_]") for slug in marks.slugs):
        return True
    for url in marks.posts:
        post = _POST.search(url)
        if post and re.search(rf"/(?:reel|reels|p|tv)/{re.escape(post[1])}(?![\w-])", text):
            return True
    if any(folder.rstrip("/") in text for folder in (HOME, *marks.folders)):
        return True
    return _OLD_FOLDER.search(text) is not None


def _word(pattern: str, text: str, after: str = "") -> bool:
    """Whether the pattern is there, not as a piece of a longer word."""
    return re.search(rf"(?<![^\W_])(?:{pattern})(?![^\W_]{after})", text, re.IGNORECASE) is not None
