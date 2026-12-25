"""Folders, the config file and the host identifier on the real machine."""

import os
import stat
import tempfile
import tomllib
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from mcc.shared.api import CONFIG_INVALID, CommandError
from mcc.workspace.application.guard import Folder
from mcc.workspace.domain.config import HOST_ID_SHAPE, KEYS

HOST_ID_FILE = "host-id"


class LocalFolders:
    """`repositories` are the ones that no folder of `mcc` may hold."""

    def __init__(self, repositories: Sequence[Path]) -> None:
        self._repositories = tuple(repositories)

    def inspect(self, path: str) -> Folder:
        try:
            real = Path(path).expanduser().resolve()
            ancestor = next((p for p in (real, *real.parents) if _has_git(p)), None)
            is_dir = real.is_dir()
            return Folder(
                str(real),
                git_ancestor=None if ancestor is None else str(ancestor),
                holds_repository=self._holds_repository(real),
                is_dir=is_dir,
                writable=is_dir and _is_writable(real),
            )
        except (OSError, RuntimeError, ValueError):
            return Folder(path, unverifiable=True)

    def _holds_repository(self, folder: Path) -> bool:
        if not folder.exists():
            return False
        # `samefile` also sees through case-insensitive disks and bind mounts.
        return any(
            folder.samefile(part)
            for repository in self._repositories
            for part in (repository, *repository.parents)
        )


def repositories_of(path: Path) -> tuple[Path, ...]:
    """The git tree that holds `path`, if any."""
    real = path.resolve()
    return tuple(p for p in (real, *real.parents) if _has_git(p))[:1]


def _has_git(folder: Path) -> bool:
    """A `.git` folder or file, or even a broken link. Any other doubt raises."""
    try:
        (folder / ".git").lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def _is_writable(folder: Path) -> bool:
    # The mode counts on its own because root may write anyway, and the system is asked
    # because a read-only mount keeps its write bits.
    marked = folder.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    return bool(marked) and os.access(folder, os.W_OK | os.X_OK)


class TomlConfigFile:
    """`~/.config/mcc/config.toml`. Unknown keys are ignored and never shown."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> str:
        return str(self._path)

    def volumes(self) -> Mapping[str, str]:
        found = self._content().get("volumes", {})
        # A relative folder would depend on where the order is given from.
        if not isinstance(found, dict) or not all(
            isinstance(folder, str) and Path(folder).is_absolute() for folder in found.values()
        ):
            raise self._invalid("`[volumes]` debe dar a cada nombre una ruta absoluta")
        return found

    def _content(self) -> dict[str, Any]:
        try:
            return tomllib.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            raise self._invalid("no se puede leer como TOML") from error

    def read(self) -> Mapping[str, str]:
        content = self._content()
        values: dict[str, str] = {}
        for key in KEYS:
            if key not in content:
                continue
            value = content[key]
            if not isinstance(value, str):
                raise self._invalid(f"`{key}` debe ser un texto entre comillas")
            values[key] = value
        return values

    def _invalid(self, reason: str) -> CommandError:
        return CommandError(
            CONFIG_INVALID,
            f"El archivo de configuración no es válido: {reason}.",
            "Corrige el archivo y repite la orden.",
            details={"path": self.path},
        )


class HostIdFile:
    """`MCC_STATE_DIR/host-id`, written once."""

    def peek(self, state_dir: str) -> str | None:
        try:
            found = (Path(state_dir) / HOST_ID_FILE).read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise CommandError(
                CONFIG_INVALID,
                "No se puede leer el identificador de esta máquina.",
                "Revisa los permisos de `MCC_STATE_DIR`.",
            ) from error
        identifier = found.decode("utf-8", errors="replace").strip()
        return identifier if HOST_ID_SHAPE.fullmatch(identifier) else None

    def get_or_create(self, state_dir: str) -> tuple[str, bool]:
        folder = Path(state_dir)
        target = folder / HOST_ID_FILE
        created = False
        if not target.exists():
            folder.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=folder, prefix=f".{HOST_ID_FILE}.")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    file.write(f"host-{uuid.uuid4().hex[:12]}\n")
                # A link never replaces: if two processes race, the first one wins.
                os.link(temporary, target)
                created = True
            except FileExistsError:
                pass
            finally:
                Path(temporary).unlink()
        identifier = target.read_bytes().decode("utf-8", errors="replace").strip()
        if not HOST_ID_SHAPE.fullmatch(identifier):
            raise CommandError(
                CONFIG_INVALID,
                "El identificador de esta máquina está dañado.",
                "Borra el archivo para generar otro.",
                details={"path": str(target)},
            )
        return identifier, created


def share_a_tree(one: Path, other: Path) -> bool:
    """Whether either folder is the other or is inside it, through links, case-insensitive
    disks and bind mounts. Neither has to exist."""
    return _inside(one.resolve(), other.resolve()) or _inside(other.resolve(), one.resolve())


def _inside(path: Path, folder: Path) -> bool:
    if not folder.exists():
        return path.is_relative_to(folder)
    return any(part.exists() and part.samefile(folder) for part in (path, *path.parents))
