"""Read the own skills of a repository."""

import json
import os
from collections.abc import Mapping
from pathlib import Path

import yaml

from mcc.cli.domain.skills import (
    LOCK,
    PREFIX,
    Installed,
    Skill,
    Stray,
    link_target,
)


class SkillFolders:
    """`.agents/skills/mcc-*` and their links in `.claude/skills/`."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._folder = root / ".agents" / "skills"

    def skills(self) -> list[Skill]:
        return [self._read(entry) for entry in self._entries(self._folder) if _is_folder(entry)]

    def strays(self) -> list[Stray]:
        entries = [
            Stray(entry.name, "entry", f".agents/skills/{entry.name}")
            for entry in self._entries(self._folder)
            if not _is_folder(entry)
        ]
        links = [
            Stray(link.name, "link", f".claude/skills/{link.name}")
            for link in self._entries(self._root / ".claude" / "skills")
            if not _is_folder(self._folder / link.name)
        ]
        return entries + links

    def installed(self) -> Installed:
        claude = self._root / ".claude" / "skills"
        folders = (".agents", ".agents/skills", ".claude", ".claude/skills")
        return Installed(
            linked_folders=[name for name in folders if (self._root / name).is_symlink()],
            third_party={e.name: _is_folder(e) for e in _others(self._folder)},
            links={
                e.name: _is_folder(self._folder / e.name) and self._is_linked(self._folder / e.name)
                for e in _others(claude)
            },
            pins=_pins(self._root / LOCK),
        )

    def _entries(self, folder: Path) -> list[Path]:
        return sorted(folder.glob(f"{PREFIX}*"))

    def has_file(self, skill: str, target: str, repository: bool) -> bool:
        if target.startswith("/"):
            return False
        bases = [self._folder / skill, *([self._root] if repository else [])]
        try:
            root = self._root.resolve()
            found = [(base / target).resolve() for base in bases]
            return any(path.is_relative_to(root) and path.exists() for path in found)
        except (OSError, RuntimeError, ValueError):
            return False

    def _read(self, folder: Path) -> Skill:
        linked = self._is_linked(folder)
        try:
            text = (folder / "SKILL.md").read_bytes().decode("utf-8")
        except FileNotFoundError:
            return Skill(folder.name, None, None, None, "", linked)
        except (OSError, UnicodeDecodeError):
            return Skill(folder.name, 0, None, "SKILL.md no se puede leer como UTF-8.", "", linked)
        lines = text.splitlines()
        header, error, body = _parse(lines)
        return Skill(folder.name, len(lines), header, error, body, linked)

    def _is_linked(self, folder: Path) -> bool:
        link = self._root / ".claude" / "skills" / folder.name
        try:
            # The text of the link: one that resolves here may go through another, outside.
            # `Path.readlink` would tidy it up.
            return os.readlink(link) == link_target(folder.name)  # noqa: PTH115
        except OSError:
            return False


def _others(folder: Path) -> list[Path]:
    """The entries that are not ours, but for the file a Mac leaves anywhere."""
    if not folder.is_dir():
        return []
    return sorted(e for e in folder.iterdir() if not (e.name.startswith(PREFIX) or _is_mac_file(e)))


def _is_mac_file(entry: Path) -> bool:
    return entry.name == ".DS_Store" and entry.is_file() and not entry.is_symlink()


def _pins(file: Path) -> Mapping[str, object] | None:
    """`skills` of the list; empty without a file and None if it cannot be trusted."""

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate key")
        return dict(pairs)

    if file.is_symlink():
        return None
    try:
        content = file.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    try:
        document = json.loads(content, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return None
    pins = document.get("skills") if isinstance(document, dict) else None
    return pins if isinstance(pins, dict) else None


def _is_folder(entry: Path) -> bool:
    return entry.is_dir() and not entry.is_symlink()


def _load(text: str) -> object:
    """`yaml.safe_load`, but refusing a repeated top-level key instead of keeping the last."""
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    if isinstance(node, yaml.MappingNode):
        keys = [(k.tag, k.value) for k, _ in node.value if isinstance(k, yaml.ScalarNode)]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate key")
    return yaml.safe_load(text)


def _parse(lines: list[str]) -> tuple[dict[str, object] | None, str | None, str]:
    """(header, why there is none, body) of the lines of a SKILL.md."""
    marks = [number for number, line in enumerate(lines) if line.rstrip() == "---"]
    if len(marks) < 2 or marks[0] != 0:
        return None, "Falta la cabecera YAML entre dos líneas `---`.", "\n".join(lines)
    body = "\n".join(lines[marks[1] + 1 :])
    try:
        header = _load("\n".join(lines[1 : marks[1]]))
    except (yaml.YAMLError, ValueError, RecursionError):
        return None, "La cabecera no es YAML válido o repite un campo.", body
    if not isinstance(header, dict):
        return None, "La cabecera debe ser una lista de campos `clave: valor`.", body
    return {str(key): value for key, value in header.items()}, None, body
