"""The rules of an own skill: the Agent Skills standard and citations that exist."""

import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

PREFIX: Final = "mcc-"
LOCK: Final = "skills-lock.json"
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500
# SKILL.md must stay under this.
MAX_LINES = 500
STANDARD_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")

_COMMIT = re.compile(r"[0-9a-f]{40}")
_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# A fence may open on a list or quote line, as `- ```bash`.
_FENCE = re.compile(r"[ \t]*(?:(?:[-*+]|\d+[.)]|>)[ \t]+)*(`{3,}|~{3,})(.*)")
_INLINE = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"""\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)""")
# Which paths written outside a link are cited files (links are always checked):
# - `references/`, `scripts/` or `assets/` paths, and the full path of a file of any skill,
#   also after a command such as `python`;
# - not an enumeration of the standard folders, such as `scripts/assets`;
# - not an `assets/` path the text says the skill writes (`genera X`, `-o X`, `> X`).
#   `references/` and `scripts/` are always inputs.
_PATH = re.compile(
    r"(?<![\w./-])(?:\./)?"
    r"((?:\.(?:agents|claude)/skills/[\w-]+/|(?:references|scripts|assets)/)[\w./*<>{}-]+)"
)
_STANDARD_FOLDERS = frozenset({"references", "scripts", "assets"})
# `>` counts only as a shell redirection, not as the mark of a quote.
_OUTPUT = re.compile(
    r"(?:(?<!\S)(?:-o|--output|--out)|(?<=[^\s>] )>"
    r"|\b(?:genera|produce|crea|escribe|guarda|exporta|renderiza|salida)\w*\b)",
    re.IGNORECASE,
)
# Between an output word and a path, these say that the path is read after all.
_INPUT = re.compile(r"\b(?:de|del|desde|con|usa\w*|lee\w*|partir)\b|[.;:]\s", re.IGNORECASE)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_ORDER = re.compile(r"(?<![\w./-])mcc(?=[ \t])")
_WORD = re.compile(r"[a-z][a-z0-9-]*")
# `<proyecto>`, `[opciones]`, `{x}`, `$VAR` and `...` stand for something else.
_PLACEHOLDER = ("<", "[", "{", "$", "..", "…")
_SHELL = re.compile(r"[;&|()<>]")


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
class Stray:
    """An `mcc-*` entry that is not the folder of a skill, nor the link to one."""

    name: str
    # `entry` under `.agents/skills`, `link` under `.claude/skills`.
    field: str
    path: str


@dataclass(frozen=True)
class Citation:
    target: str
    # A path written outside a link may also be one of the repository, as `scripts/`.
    repository: bool


def link_target(name: str) -> str:
    """What `.claude/skills/<name>` must say, character by character."""
    return f"../../.agents/skills/{name}"


def link_order(name: str) -> str:
    return f"ln -s {link_target(name)} .claude/skills/{name}"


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


def _split_code(body: str) -> tuple[str, list[str]]:
    """(prose, lines inside fences). An unclosed fence runs to the end, as in Markdown."""
    prose: list[str] = []
    code: list[str] = []
    fence = ""
    for line in body.splitlines():
        if fence:
            closing = line.strip()
            if closing.startswith(fence) and not closing.strip(fence[0]):
                fence = ""
            else:
                code.append(line)
            continue
        opening = _FENCE.fullmatch(line)
        if opening and not (opening[1][0] == "`" and "`" in opening[2]):
            fence = opening[1]
        else:
            prose.append(line)
    return "\n".join(prose), code


def cited_files(body: str) -> list[Citation]:
    """The internal files a skill points to, by link or by path."""
    prose = _INLINE.sub("", _split_code(body)[0])
    links = [
        target.partition("#")[0]
        for target in _LINK.findall(prose)
        if not target.startswith("#") and not _SCHEME.match(target)
    ]
    paths = [path for line in _LINK.sub("]", body).splitlines() for path in _input_paths(line)]
    cited = {path: Citation(path, repository=True) for path in paths}
    cited |= {link: Citation(link, repository=False) for link in links}
    return list(cited.values())


def _input_paths(line: str) -> Iterator[str]:
    for match in _PATH.finditer(line):
        path = match[1].rstrip(".")
        if path.endswith("/") or set(path) & set("*<>{}"):
            continue
        if set(path.split("/")) <= _STANDARD_FOLDERS:
            continue
        if "assets" in path.split("/") and _is_output(line[: match.start()]):
            continue
        yield path


def _is_output(before: str) -> bool:
    marks = list(_OUTPUT.finditer(before))
    return bool(marks) and not _INPUT.search(before, marks[-1].end())


def unknown_orders(body: str, commands: Collection[tuple[str, ...]]) -> list[str]:
    """The `mcc` orders cited as code that do not exist."""
    prose, block = _split_code(body)
    code = [line.partition("#")[0] for line in block]
    code += _INLINE.findall(prose)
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
        if word.startswith(_PLACEHOLDER):
            break
        head, *rest = _SHELL.split(word.replace("…", "..."), maxsplit=1)
        name = head.rstrip(",.:")
        if not name:
            break
        # Any other word is meant as a command, however it is written.
        path = (*path, name)
        if not _WORD.fullmatch(name) or path not in commands:
            return " ".join(("mcc", *path))
        if rest:
            break
    return None


@dataclass(frozen=True)
class Installed:
    """What is on disk and in the list of third-party skills."""

    # Every entry of `.agents/skills` that is not ours: whether it is a real folder.
    third_party: Mapping[str, bool]
    # Every entry of `.claude/skills` that is not ours: whether it is the link to its skill.
    links: Mapping[str, bool]
    # `skills` of `skills-lock.json`, or None if the file cannot be used.
    pins: Mapping[str, object] | None
    # The folders on the way to a skill that are links: what they hold may be outside git.
    linked_folders: Sequence[str] = ()


def pin_problems(installed: Installed) -> Iterator[tuple[str, str, str, str]]:
    """(skill, field, path, message) of every breach of E09-REQ-10."""
    for path in installed.linked_folders:
        yield path, "entry", path, f"`{path}` debe ser una carpeta real, no un enlace."
    for name, linked in installed.links.items():
        if not linked:
            path = f".claude/skills/{name}"
            message = f"`{path}` solo puede ser el enlace `{link_order(name)}`."
            yield name, "link", path, message
    for name, real in installed.third_party.items():
        if not real:
            path = f".agents/skills/{name}"
            yield name, "entry", path, f"`{path}` debe ser una carpeta real, no un enlace."
    if installed.pins is None:
        message = f"`{LOCK}` debe ser un JSON con el mapa `skills`, sin claves repetidas."
        yield LOCK, LOCK, LOCK, message
        return
    for name, real in installed.third_party.items():
        if real and name not in installed.pins:
            message = f"La skill de terceros «{name}» no está fijada en `{LOCK}`."
            yield name, LOCK, f".agents/skills/{name}", message
    for name, entry in installed.pins.items():
        if name not in installed.third_party:
            yield name, LOCK, LOCK, f"`{LOCK}` nombra «{name}», que no está instalada."
            continue
        fields = entry if isinstance(entry, Mapping) else {}
        for field, valid, wanted in (
            ("source", _is_text, "su origen"),
            ("commit", _is_commit, "un commit de 40 cifras hexadecimales"),
            ("computedHash", _is_text, "su huella"),
        ):
            if not valid(fields.get(field)):
                yield name, field, LOCK, f"A «{name}» le falta {wanted} en `{field}`."


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_commit(value: object) -> bool:
    return isinstance(value, str) and _COMMIT.fullmatch(value) is not None
