"""Files added next to the manifests, and never written over (INV-4, INV-13).

A file is written aside, synced and then put in place whole (a hard link, or a rename under a
lock on the folder where there are none), so that a cut never leaves a short one; what was
written is read back. The turn of the folder is held while writing: whatever temporary of
this writer is found with it is from a run that was cut.
"""

import contextlib
import os
import stat
import tempfile
from pathlib import Path

from mcc.shared.api import (
    CONTENT_ROOT_NOT_WRITABLE,
    PATH_OUTSIDE_PROJECT,
    CommandError,
    folder_turn,
    rename_if_absent,
)
from mcc.workspace.domain.adoption import AddedFile

# How the temporaries of this writer are named, and no other file.
_TEMPORARY = ".mcc-add."


class FileAdditions:
    """`root` is a resolved folder of the store; no part of the way below it may be a link."""

    def state(self, root: str, path: str, content: bytes) -> str:
        target = _inside(root, path)
        try:
            handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return "absent"
        except OSError:
            # A link, a folder in the way or a file that cannot be read: it stays.
            return "conflict"
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                return "conflict"
            with os.fdopen(handle, "rb", closefd=False) as file:
                return "identical" if file.read(len(content) + 1) == content else "conflict"
        except OSError:
            return "conflict"
        finally:
            os.close(handle)

    def add(self, root: str, path: str, content: bytes) -> AddedFile:
        found = self.state(root, path, content)
        target = _inside(root, path)
        if found != "absent" and not target.parent.is_dir():
            return AddedFile(found, False)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Again, now that the folders are there: nothing is created through a link.
            target = _inside(root, path)
            with folder_turn(target.parent):
                _sweep(target.parent)
                found = self.state(root, path, content)
                if found != "absent":
                    return AddedFile(found, False)
                created = _create(target, content)
        except OSError as error:
            raise _unwritable(target) from error
        found = self.state(root, path, content)
        if not created:
            return AddedFile(found if found != "absent" else "conflict", False)
        if found != "identical":
            raise _unwritable(target)
        return AddedFile("copied", True, _sync(target.parent))


def _sweep(folder: Path) -> None:
    """Removes what a cut run left aside. Links are neither followed nor removed."""
    with os.scandir(folder) as entries:
        stale = [
            Path(entry.path)
            for entry in entries
            if entry.name.startswith(_TEMPORARY) and entry.is_file(follow_symlinks=False)
        ]
    for path in stale:
        path.unlink(missing_ok=True)


def _create(target: Path, content: bytes) -> bool:
    """Whole or not at all, and only if nothing is there; False if something was. Only with
    the turn of the folder."""
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=f"{_TEMPORARY}{target.name}.")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        temporary.chmod(0o644)
        try:
            os.link(temporary, target)
        except FileExistsError:
            return False
        except OSError:
            # A file system without hard links.
            return rename_if_absent(temporary, target)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def _inside(root: str, path: str) -> Path:
    target = Path(root) / path
    try:
        direct = target.parent.resolve() == target.parent
    except (OSError, RuntimeError):
        direct = False
    if not direct:
        raise CommandError(
            PATH_OUTSIDE_PROJECT,
            f"«{target}» pasa por un enlace; no se escribe nada en él.",
            "Quita el enlace del almacén y repite la orden.",
            details={"path": str(target)},
        )
    return target


def _unwritable(target: Path) -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        f"No se puede dejar «{target}» con el contenido del origen.",
        "Revisa los permisos y el espacio del almacén; no se ha sustituido nada.",
        details={"path": str(target)},
    )


def _sync(folder: Path) -> bool:
    with contextlib.suppress(OSError):
        handle = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(handle)
            return True
        finally:
            os.close(handle)
    return False
