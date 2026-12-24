"""The guard of the content store and the work folders (AD-5). Nothing can skip it."""

from dataclasses import dataclass
from typing import Protocol

from mcc.shared.api import (
    CONTENT_ROOT_IN_GIT,
    CONTENT_ROOT_MISSING,
    CONTENT_ROOT_NOT_FOUND,
    CONTENT_ROOT_NOT_WRITABLE,
    WORK_DIR_NOT_USABLE,
    CommandError,
)
from mcc.workspace.domain.config import CONTENT_ROOT, WORK_DIRS, Setting


@dataclass(frozen=True)
class Folder:
    """What is known about a path once its symbolic links are resolved."""

    path: str
    # The path or the closest ancestor that holds `.git`.
    git_ancestor: str | None = None
    holds_repository: bool = False
    is_dir: bool = False
    writable: bool = False
    unverifiable: bool = False


class FolderInspector(Protocol):
    def inspect(self, path: str) -> Folder:
        """Never writes."""
        ...


def check_store(settings: dict[str, Setting], inspector: FolderInspector) -> str:
    """E02-REQ-04: the content root exists, admits writes and is outside git.

    Returns the path that was checked, the only one that may be used.
    """
    setting = settings[CONTENT_ROOT]
    if setting.value is None:
        raise CommandError(
            CONTENT_ROOT_MISSING,
            f"Falta {setting.variable}: no se sabe dónde está el almacén.",
            f"Define {setting.variable} con una carpeta fuera de cualquier repositorio git.",
            details={"variable": setting.variable},
        )
    folder = inspector.inspect(setting.value)
    _require_outside_git(setting, folder)
    details = {"variable": setting.variable, "path": setting.value}
    if folder.unverifiable:
        raise CommandError(
            CONTENT_ROOT_NOT_WRITABLE,
            f"No se puede comprobar el almacén «{setting.value}».",
            "Revisa la ruta y los permisos de sus carpetas.",
            details=details,
        )
    if not folder.is_dir:
        raise CommandError(
            CONTENT_ROOT_NOT_FOUND,
            f"El almacén «{setting.value}» no existe o no es una carpeta.",
            f"Crea la carpeta o corrige {setting.variable}.",
            details=details,
        )
    if not folder.writable:
        raise CommandError(
            CONTENT_ROOT_NOT_WRITABLE,
            f"El almacén «{setting.value}» no admite escritura.",
            "Da permiso de escritura a la carpeta o elige otra.",
            details=details,
        )
    return folder.path


def check_work_dirs(settings: dict[str, Setting], inspector: FolderInspector) -> dict[str, str]:
    """INV-3.4: the work folders follow the same git rule; they may not exist yet.

    Returns the path that was checked for each, the only one that may be written.
    """
    checked = {}
    for key in WORK_DIRS:
        setting = settings[key]
        assert setting.value is not None  # they have a default
        folder = inspector.inspect(setting.value)
        _require_outside_git(setting, folder)
        if folder.unverifiable:
            raise work_dir_not_usable(setting)
        checked[key] = folder.path
    return checked


def work_dir_not_usable(setting: Setting) -> CommandError:
    return CommandError(
        WORK_DIR_NOT_USABLE,
        f"No se puede usar {setting.variable}: «{setting.value}».",
        f"Corrige {setting.variable} o los permisos de la carpeta.",
        details={"variable": setting.variable, "path": setting.value},
    )


def _require_outside_git(setting: Setting, folder: Folder) -> None:
    if folder.git_ancestor is not None:
        reason = f"está dentro del árbol de git de «{folder.git_ancestor}»"
    elif folder.holds_repository:
        reason = "contiene el repositorio de mcc"
    else:
        return
    raise CommandError(
        CONTENT_ROOT_IN_GIT,
        f"{setting.variable} no es válida: «{folder.path}» {reason}.",
        f"Pon {setting.variable} en una carpeta fuera de cualquier repositorio git.",
        details={
            "variable": setting.variable,
            "path": folder.path,
            "git_ancestor": folder.git_ancestor,
        },
    )
