"""Frames sampled by `studio/scripts/sample-frames.mjs` in a headless Chrome.

The composition is written to a folder of the work folder that is removed afterwards. The
script gets paths and numbers as arguments, has a time limit, and its answer is read with a
size limit and checked.
"""

import contextlib
import os
import signal
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mcc.shared.api import SAMPLER_FAILED, TOOL_MISSING, CommandError, ProcessRunner
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.application.frames import Sample
from mcc.studio.application.health import CHROME_VARIABLE, find_chrome
from mcc.studio.domain.composition import INDEX
from mcc.studio.domain.frames import Observation, Observed, PageError, Remote

SCRIPT: Final = "studio/scripts/sample-frames.mjs"
# How long the script has to close the browser after being told to stop.
GRACE_S: float = 5.0
# What the PNG of one frame may weigh: one of 1080x1920 with nothing to compress takes 8.3 MB.
FRAME_LIMIT: int = 10 * 1024 * 1024
_REPORT_LIMIT: Final = 2 * 1024 * 1024
_SHEET_LIMIT: Final = 30 * 1024 * 1024
_Second = float | None


def time_limit(frames: int) -> float:
    return 90.0 + 6.0 * frames


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Error(_Model):
    kind: Literal["page", "console"]
    message: str
    second: _Second


class _Remote(_Model):
    url: str
    second: _Second


class _Frame(_Model):
    second: float
    canvas: tuple[int, int]
    uniform: bool
    repeatable: bool


class _Report(_Model):
    timeline: bool
    font_loaded: bool
    errors: Annotated[list[_Error], Field(max_length=100)]
    remote: Annotated[list[_Remote], Field(max_length=100)]
    frames: Annotated[list[_Frame], Field(max_length=200)]
    size: tuple[int, int]


class NodeSampler:
    def __init__(
        self,
        scratch: str,
        project_id: str,
        repository: Callable[[], Path],
        runner: ProcessRunner,
        chrome: str,
    ) -> None:
        self._scratch = ScratchCompositions(scratch)
        self._project_id = project_id
        self._repository = repository
        self._runner = runner
        # The value of `MCC_CHROME_PATH`, empty if it is not set.
        self._chrome = chrome

    def sample(
        self,
        files: Mapping[str, bytes],
        seconds: Sequence[float],
        width: int,
        height: int,
        family: str,
    ) -> Sample:
        node = self._runner.find("node")
        if node is None:
            raise _missing("Node", "Instala Node 22.19 o más.")
        chrome = find_chrome(self._runner, self._chrome)
        if chrome is None:
            raise _missing("Chrome", f"Instala Chrome o di dónde está en {CHROME_VARIABLE}.")
        with self._scratch.temporary(self._project_id) as folder:
            for name, content in files.items():
                file = folder / "composition" / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            report, sheet = folder / "report.json", folder / "sheet.jpg"
            command = [
                node,
                str(self._repository() / SCRIPT),
                chrome[0],
                str(folder / "composition" / INDEX),
                str(report),
                str(sheet),
                str(width),
                str(height),
                family,
                ",".join(map(str, seconds)),
                str(FRAME_LIMIT),
            ]
            _run(command, folder / "log.txt", time_limit(len(seconds)))
            return _read(report, sheet, tuple(seconds))


def _run(command: Sequence[str], log: Path, seconds: float) -> None:
    # Chrome puts a socket in its temporary folder, and a long path does not fit in one.
    with (
        tempfile.TemporaryDirectory(prefix="mcc-", dir="/tmp") as short,
        log.open("wb") as errors,
    ):
        kept = ("PATH", "HOME", "LANG")
        environment = {name: os.environ[name] for name in kept if name in os.environ}
        try:
            process = subprocess.Popen(
                list(command),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=errors,
                env=environment | {"TMPDIR": short},
                start_new_session=True,
            )
        except OSError as error:
            raise _failed("no se puede arrancar") from error
        try:
            code = process.wait(seconds)
        except subprocess.TimeoutExpired:
            raise _failed("ha tardado demasiado y se ha parado") from None
        finally:
            _stop(process)
        if code != 0:
            raise _failed(f"ha terminado con código {code}: {_tail(log)}")


def _stop(process: "subprocess.Popen[bytes]") -> None:
    """Asked first, so that it closes its browser, which is in a group of its own."""
    if process.poll() is None:
        process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(GRACE_S)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _tail(log: Path) -> str:
    with log.open("rb") as file:
        file.seek(max(0, log.stat().st_size - 500))
        text = file.read(500).decode("utf-8", "replace")
    return " ".join(text.split()) or "sin explicación"


def _read(report: Path, sheet: Path, seconds: tuple[float, ...]) -> Sample:
    try:
        with report.open("rb") as file:
            said = file.read(_REPORT_LIMIT + 1)
        with sheet.open("rb") as file:
            picture = file.read(_SHEET_LIMIT + 1)
        if len(said) > _REPORT_LIMIT or len(picture) > _SHEET_LIMIT:
            raise _failed("ha respondido con demasiado")
        found = _Report.model_validate_json(said)
    except (OSError, ValidationError) as error:
        raise _failed("no ha dado una respuesta que se entienda") from error
    # One frame for each second asked, unless the page never got that far.
    if tuple(f.second for f in found.frames) != (seconds if found.timeline else ()):
        raise _failed("no ha dibujado los segundos pedidos")
    observation = Observation(
        found.timeline,
        found.font_loaded,
        tuple(PageError(e.kind, e.message, e.second) for e in found.errors),
        tuple(Remote(r.url, r.second) for r in found.remote),
        tuple(Observed(f.second, f.canvas, f.uniform, f.repeatable) for f in found.frames),
    )
    return Sample(observation, picture, found.size)


def _missing(tool: str, hint: str) -> CommandError:
    return CommandError(
        TOOL_MISSING,
        f"Falta {tool} para dibujar los fotogramas.",
        f"{hint} Compruébalo con `mcc doctor --profile studio`.",
    )


def _failed(reason: str) -> CommandError:
    return CommandError(
        SAMPLER_FAILED,
        f"El muestreo de fotogramas {reason}.",
        "Comprueba `mcc doctor --profile studio` y que las escenas terminen.",
    )
