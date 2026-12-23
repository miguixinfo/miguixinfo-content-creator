"""The rules of an own skill: the Agent Skills standard and citations that exist."""

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from typing import Final

PREFIX: Final = "mcc-"
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500
# SKILL.md must stay under this.
MAX_LINES = 500
STANDARD_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")

_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"""\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)""")
# A path of one of the standard folders, written as text or code.
_PATH = re.compile(r"(?<![\w./-])(?:\./)?((?:references|scripts|assets)/[\w./*<>{}-]+)")
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_ORDER = re.compile(r"(?<![\w./-])mcc(?=[ \t])")
_WORD = re.compile(r"([a-z][a-z0-9-]*)[;&|),.:]*")


@dataclass(frozen=True)
class Skill:
    """One own skill folder, as read from disk."""

    name: str
    # None when SKILL.md is missing.
    lines: int | None
    header: Mapping[str, object] | None
    header_error: str | None
    body: str
    # `.claude/skills/<name>` is a relative link to the folder.
    linked: bool


@dataclass(frozen=True)
class Citation:
    target: str
    # A path written outside a link may also be one of the repository, as `scripts/`.
    repository: bool


def link_order(name: str) -> str:
    return f"ln -s ../../.agents/skills/{name} .claude/skills/{name}"


def header_problems(skill: Skill) -> Iterator[tuple[str, str]]:
    """(field, message) for every breach of the standard."""
    header = skill.header
    if header is None:
        return
    name = header.get("name")
    if not isinstance(name, str) or name != skill.name:
        yield "name", f"`name` debe ser igual a la carpeta, «{skill.name}»."
    elif len(name) > MAX_NAME or not _NAME.fullmatch(name):
        yield (
            "name",
            f"`name` admite hasta {MAX_NAME} caracteres: minúsculas, números y guiones sueltos.",
        )
    description = header.get("description")
    if not isinstance(description, str) or not description.strip():
        yield "description", "Falta `description`."
    elif len(description) > MAX_DESCRIPTION:
        yield "description", f"`description` supera los {MAX_DESCRIPTION} caracteres."
    for field in ("license", "allowed-tools"):
        if field in header and not isinstance(header[field], str):
            yield field, f"`{field}` debe ser un texto."
    if "compatibility" in header:
        value = header["compatibility"]
        if not isinstance(value, str) or not 0 < len(value) <= MAX_COMPATIBILITY:
            yield (
                "compatibility",
                f"`compatibility` debe ser un texto de 1 a {MAX_COMPATIBILITY} caracteres.",
            )
    if "metadata" in header and not _is_text_map(header["metadata"]):
        yield "metadata", "`metadata` debe ser un mapa de textos."
    for field in header:
        if field not in STANDARD_FIELDS:
            yield field, f"`{field}` no es un campo del estándar Agent Skills."


def _is_text_map(value: object) -> bool:
    return isinstance(value, Mapping) and all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    )


def cited_files(body: str) -> list[Citation]:
    """The internal files a skill points to, by link or by path."""
    prose = _INLINE.sub("", _FENCE.sub("", body))
    links = [
        target.partition("#")[0]
        for target in _LINK.findall(prose)
        if not target.startswith("#") and not _SCHEME.match(target)
    ]
    paths = [
        path.rstrip(".")
        for path in _PATH.findall(_LINK.sub("]", body))
        if not set(path) & set("*<>{}")
    ]
    cited = {path: Citation(path, repository=True) for path in paths if not path.endswith("/")}
    cited |= {link: Citation(link, repository=False) for link in links}
    return list(cited.values())


def unknown_orders(body: str, commands: Collection[tuple[str, ...]]) -> list[str]:
    """The `mcc` orders cited as code that do not exist."""
    code = [
        line.partition("#")[0]
        for block in _FENCE.finditer(body)
        for line in block.group().splitlines()[1:-1]
    ]
    code += _INLINE.findall(_FENCE.sub("", body))
    unknown = [
        order
        for chunk in code
        for match in _ORDER.finditer(chunk)
        if (order := _unknown_order(chunk[match.end() :].split(), commands))
    ]
    return list(dict.fromkeys(unknown))


def _unknown_order(words: list[str], commands: Collection[tuple[str, ...]]) -> str | None:
    path: tuple[str, ...] = ()
    for word in words:
        if word.startswith("-"):
            continue
        # After a command without subcommands come its arguments.
        if path and not any(c[: len(path)] == path and len(c) > len(path) for c in commands):
            break
        found = _WORD.fullmatch(word)
        if found is None:
            break
        path = (*path, found[1])
        if path not in commands:
            return " ".join(("mcc", *path))
    return None
