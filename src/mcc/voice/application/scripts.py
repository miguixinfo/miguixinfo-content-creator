"""`mcc script validate`: read the script of one video of one project; nothing is written."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from mcc.shared.api import CommandError, CommandResult
from mcc.voice.domain.script import SCRIPT_FILE, Script


class ScriptSource(Protocol):
    def read(self, folder: str) -> Script:
        """The script of the folder of a video; `SCRIPT_INVALID` if it is not one."""
        ...


@dataclass(frozen=True)
class Scripts:
    source: ScriptSource
    # The folder of a video of a project.
    locate: Callable[[str, str], str]

    def validate(self, project_id: str, video_id: str) -> CommandResult:
        folder = self.locate(project_id, video_id)
        script = self.source.read(folder)
        characters = sum(len(paragraph) for paragraph in script.paragraphs)
        data = {
            "video_id": video_id,
            "path": f"{folder.rstrip('/')}/{SCRIPT_FILE}",
            "paragraphs": len(script.paragraphs),
            "characters": characters,
            "voice": script.voice,
            "single_take": script.single_take,
        }
        return CommandResult(
            data=data,
            text=f"Guion válido: {len(script.paragraphs)} párrafos, voz {script.voice}.",
        )

    def is_valid(self, folder: str) -> bool:
        """The proof of `script` → `production`, checked against the file as it is now."""
        try:
            self.source.read(folder)
        except CommandError:
            return False
        return True
