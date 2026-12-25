"""What the new system says of what is brought in, through the facade of `mcc.voice`."""

from collections.abc import Callable
from pathlib import Path

from mcc.shared.api import CommandError
from mcc.voice.api import script_sheet, stored_voice_problem


class NewContracts:
    def __init__(self, repository: Callable[[], Path]) -> None:
        self._repository = repository

    def script_problems(self, path: str, content: bytes) -> list[dict[str, str]]:
        try:
            script_sheet(path, content)
        except CommandError as error:
            details = error.details or {}
            return [dict(found) for found in details["errors"]]
        return []

    def voice_problem(self, content: bytes) -> tuple[str | None, str]:
        return stored_voice_problem(content)

    def studio_file(self, path: str) -> bytes | None:
        try:
            return (self._repository() / "studio" / path).read_bytes()
        except OSError:
            return None

    def repository(self) -> str | None:
        try:
            root = self._repository().resolve()
        except (OSError, RuntimeError):
            return None
        # Without `.git` it is just the folder the order was run from.
        return str(root) if (root / ".git").exists() else None
