"""Contract files in a folder."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mcc.shared.domain.errors import OUTPUT_PATH_INVALID, CommandError


class SchemaFolder:
    def __init__(self, path: Path) -> None:
        self._path = path
        self.directory = path.as_posix()

    def read(self, name: str) -> bytes | None:
        with self._reported(name):
            try:
                return (self._path / name).read_bytes()
            except FileNotFoundError:
                return None

    def write(self, name: str, content: bytes) -> None:
        """Replace the file in one step, so a reader never sees half of it."""
        with self._reported(name):
            self._path.mkdir(parents=True, exist_ok=True)
            temporary = self._path / f".{name}.{os.getpid()}.tmp"
            try:
                temporary.write_bytes(content)
                temporary.replace(self._path / name)
            finally:
                temporary.unlink(missing_ok=True)

    @contextmanager
    def _reported(self, name: str) -> Iterator[None]:
        try:
            yield
        except OSError as error:
            raise CommandError(
                OUTPUT_PATH_INVALID,
                "No se puede usar la carpeta de destino de los esquemas.",
                "Indica otra carpeta con `--dir` o revisa sus permisos.",
                details={"path": (self._path / name).as_posix()},
            ) from error
