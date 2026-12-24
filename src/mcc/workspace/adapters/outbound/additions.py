"""Files added next to the manifests, and never written over (INV-4, INV-13).

The write is create-only by itself (a hard link, or `O_EXCL` where there are none), so no
lock is needed to keep an existing file; what was written is read back.
"""

import contextlib
import os
import stat
import tempfile
from pathlib import Path

from mcc.shared.api import CONTENT_ROOT_NOT_WRITABLE, PATH_OUTSIDE_PROJECT, CommandError
from mcc.workspace.domain.adoption import AddedFile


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
        if found != "absent":
            return AddedFile(found, False)
        target = _inside(root, path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Again, now that the folders are there: nothing is created through a link.
            target = _inside(root, path)
            created = _create(target, content)
        except OSError as error:
            raise _unwritable(target) from error
        found = self.state(root, path, content)
        if not created:
            return AddedFile(found if found != "absent" else "conflict", False)
        if found != "identical":
            raise _unwritable(target)
        return AddedFile("copied", True, _sync(target.parent))


def _create(target: Path, content: bytes) -> bool:
    """Whole or not at all, and only if nothing is there; False if something was."""
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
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
            return _create_in_place(target, content)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def _create_in_place(target: Path, content: bytes) -> bool:
    """A cut here leaves a short file, which the next run reports as a conflict."""
    try:
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(handle, "wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    return True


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
