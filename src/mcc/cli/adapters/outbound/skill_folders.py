"""Read the own skills of a repository."""

from pathlib import Path

import yaml

from mcc.cli.domain.skills import PREFIX, Skill


class SkillFolders:
    """`.agents/skills/mcc-*` and their links in `.claude/skills/`."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._folder = root / ".agents" / "skills"

    def skills(self) -> list[Skill]:
        return [
            self._read(folder)
            for folder in sorted(self._folder.glob(f"{PREFIX}*"))
            if folder.is_dir()
        ]

    def has_file(self, skill: str, target: str, repository: bool) -> bool:
        if target.startswith("/"):
            return False
        bases = [self._folder / skill, *([self._root] if repository else [])]
        try:
            return any((base / target).exists() for base in bases)
        except OSError:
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
            # An absolute target would break in any other clone.
            return (
                link.is_symlink()
                and not link.readlink().is_absolute()
                and link.resolve() == folder.resolve()
            )
        except (OSError, RuntimeError):
            return False


def _parse(lines: list[str]) -> tuple[dict[str, object] | None, str | None, str]:
    """(header, why there is none, body) of the lines of a SKILL.md."""
    marks = [number for number, line in enumerate(lines) if line.rstrip() == "---"]
    if len(marks) < 2 or marks[0] != 0:
        return None, "Falta la cabecera YAML entre dos líneas `---`.", "\n".join(lines)
    body = "\n".join(lines[marks[1] + 1 :])
    try:
        header = yaml.safe_load("\n".join(lines[1 : marks[1]]))
    except (yaml.YAMLError, ValueError):
        return None, "La cabecera no es YAML válido.", body
    if not isinstance(header, dict):
        return None, "La cabecera debe ser una lista de campos `clave: valor`.", body
    return {str(key): value for key, value in header.items()}, None, body
