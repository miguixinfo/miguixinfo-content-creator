"""The composition folders: `<MCC_SCRATCH_DIR>/studio/<project>/<video>/<fingerprint>/`,
and the folders thrown away after sampling frames."""

import fcntl
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from mcc.shared.api import WORK_DIR_NOT_USABLE, CommandError


class ScratchCompositions:
    """`scratch` is the checked work folder. No part of the way under it may be a link."""

    def __init__(self, scratch: str) -> None:
        self._scratch = Path(scratch)

    def path(self, project_id: str, video_id: str, fingerprint: str) -> str:
        return str(self._scratch / "studio" / project_id / video_id / fingerprint)

    def write(
        self, project_id: str, video_id: str, fingerprint: str, files: Mapping[str, bytes]
    ) -> bool:
        """Built aside and renamed into place, so that a composition is never half there."""
        target = Path(self.path(project_id, video_id, fingerprint))
        parent = target.parent
        try:
            self._made(parent)
            # One order at a time for the compositions of a video, so that the target is
            # still what it was found to be when it is replaced.
            with _locked(parent):
                return self._place(target, files)
        except (OSError, RuntimeError) as error:
            raise _unusable(target) from error

    @contextmanager
    def temporary(self, project_id: str) -> Iterator[Path]:
        """A new folder under that of the project, removed on the way out."""
        parent = self._scratch / "studio" / project_id
        try:
            self._made(parent)
            folder = Path(tempfile.mkdtemp(dir=parent, prefix=".frames."))
        except (OSError, RuntimeError) as error:
            raise _unusable(parent) from error
        try:
            yield folder
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def _place(self, target: Path, files: Mapping[str, bytes]) -> bool:
        if target.is_symlink():
            raise _unusable(target)
        if _holds(target, files):
            return False
        aside = Path(tempfile.mkdtemp(dir=target.parent, prefix=".new."))
        try:
            for name, content in files.items():
                file = aside / name
                file.parent.mkdir(exist_ok=True)
                file.write_bytes(content)
            try:
                _swap(aside, target)
            except OSError:
                # Whatever does not take the lock put the same composition there.
                if not _holds(target, files):
                    raise
                return False
        finally:
            shutil.rmtree(aside, ignore_errors=True)
        return True

    def _made(self, folder: Path) -> None:
        """Each level is checked before the next one is made: nothing is created through a
        link (INV-13)."""
        self._scratch.mkdir(parents=True, exist_ok=True)
        level = self._scratch
        for name in folder.relative_to(self._scratch).parts:
            level = level / name
            level.mkdir(exist_ok=True)
            if level.is_symlink():
                raise _unusable(level)


@contextmanager
def _locked(folder: Path) -> Iterator[None]:
    """An exclusive lock on the folder itself: no lock file is left behind."""
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def _swap(new: Path, target: Path) -> None:
    """Puts `new` where `target` is, taking away what was there."""
    if not os.path.lexists(target):
        new.replace(target)
        return
    old = Path(tempfile.mkdtemp(dir=target.parent, prefix=".old."))
    try:
        target.replace(old / "composition")
        new.replace(target)
    finally:
        shutil.rmtree(old, ignore_errors=True)


def _holds(folder: Path, files: Mapping[str, bytes]) -> bool:
    """Whether the folder has exactly those files, all of them plain."""
    if not folder.is_dir():
        return False
    entries = [entry for entry in folder.rglob("*") if entry.is_symlink() or not entry.is_dir()]
    if any(entry.is_symlink() or not entry.is_file() for entry in entries):
        return False
    if {entry.relative_to(folder).as_posix() for entry in entries} != set(files):
        return False
    return all((folder / name).read_bytes() == content for name, content in files.items())


def _unusable(path: Path) -> CommandError:
    return CommandError(
        WORK_DIR_NOT_USABLE,
        f"No se puede escribir la composición en «{path}»: hay un enlace o faltan permisos o "
        "espacio.",
        "Revisa MCC_SCRATCH_DIR.",
        details={"variable": "MCC_SCRATCH_DIR", "path": str(path)},
    )
