"""The renderer: HyperFrames of `studio/package.json`, never installed from here.

It runs behind `jail.py`: in a network namespace of its own where the system gives one, and
always with Chrome on a proxy that refuses and writes down what was asked. Its own time
limit, a minimal environment, a home of its own, and only the end of what it says is kept.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from mcc.shared.api import RENDER_FAILED, TOOL_MISSING, CommandError, ProcessRunner
from mcc.shared.domain.secrets import shown
from mcc.studio.adapters.outbound.packages import differences
from mcc.studio.application.health import CHROME_VARIABLE, find_chrome
from mcc.studio.domain.composition import INDEX

HYPERFRAMES: Final = "studio/node_modules/hyperframes/bin/hyperframes.mjs"
FLAGS: Final = "studio/scripts/offline-flags.mjs"
JAIL: Final = Path(__file__).with_name("jail.py")
UNSHARE: Final = ("--map-root-user", "--net", "--pid", "--fork", "--kill-child", "--mount-proc")
_PROGRESS: Final = "@hf-progress "
_LINES: Final = 40
_LINE: Final = 4096
_TAIL: Final = 1500
_MAX_WORKERS: Final = 4
# Short: Chrome puts a socket in its temporary folder, and a long path does not fit in one.
_TEMPORARY_ROOT: Final = Path("/tmp")


def temporary_prefix(folder: Path) -> str:
    """How the temporary folders of the renders in that work folder start: one per video."""
    return f"mcc-{hashlib.sha256(str(folder).encode()).hexdigest()[:12]}-"


def isolation(runner: ProcessRunner) -> list[str]:
    """The command that gives a network namespace, or nothing where the system has none."""
    unshare = runner.find("unshare")
    if unshare is None or runner.run([unshare, *UNSHARE, "true"]).returncode != 0:
        return []
    return [unshare, *UNSHARE]


class HyperframesRenderer:
    def __init__(self, repository: Callable[[], Path], runner: ProcessRunner, chrome: str) -> None:
        self._repository = repository
        self._runner = runner
        # The value of `MCC_CHROME_PATH`, empty if it is not set.
        self._chrome = chrome

    def tools(self) -> Mapping[str, str]:
        studio = self._repository() / "studio"
        node, chrome = self._found("node", "Node"), find_chrome(self._runner, self._chrome)
        if chrome is None:
            raise _missing("Chrome", f"Instala Chrome o di dónde está en {CHROME_VARIABLE}.")
        self._found("ffprobe", "ffprobe")
        if wrong := differences(studio):
            raise _missing(
                f"studio/node_modules ({', '.join(wrong[:3])})",
                "Instálalas con `npm ci --ignore-scripts --prefix studio`; mcc no lo hace.",
            )
        ffmpeg = self._said([self._found("ffmpeg", "ffmpeg"), "-version"]).split()
        return {
            "hyperframes": _version(studio, "hyperframes"),
            "gsap": _version(studio, "gsap"),
            "node": self._said([node, "--version"]).strip().removeprefix("v"),
            "chrome": chrome[1],
            "ffmpeg": ffmpeg[2] if len(ffmpeg) > 2 else "desconocida",
        }

    def render(
        self,
        folder: Path,
        *,
        fps: int,
        final: bool,
        seconds: float,
        progress: Callable[[int], None],
    ) -> tuple[Path, Mapping[str, Any]]:
        repository = self._repository()
        node = self._found("node", "Node")
        chrome = find_chrome(self._runner, self._chrome)
        if chrome is None:
            raise _missing("Chrome", f"Instala Chrome o di dónde está en {CHROME_VARIABLE}.")
        output, report, home = folder / "render.mp4", folder / "report.json", folder / "home"
        home.mkdir()
        isolated = self._isolation()
        quality = "delivery" if final else "draft"
        workers = min(_MAX_WORKERS, os.cpu_count() or 1)
        command = [
            node,
            str(repository / HYPERFRAMES),
            "render",
            str((folder / "composition" / INDEX).parent),
            "-o",
            str(output),
            "-f",
            str(fps),
            "-q",
            quality,
            "-w",
            str(workers),
            "--no-best-effort",
            "--refuse-outside-files",
        ]
        jail = [
            *isolated,
            sys.executable,
            "-I",
            str(JAIL),
            str(report),
            "1" if isolated else "0",
            chrome[0],
            node,
            str(repository / FLAGS),
            str(folder / "composition" / INDEX),
            "--",
            *command,
        ]
        environment = {
            "PATH": os.environ.get("PATH", os.defpath),
            "LANG": "C.UTF-8",
            "HOME": str(home),
            "DO_NOT_TRACK": "1",
            "HYPERFRAMES_NO_TELEMETRY": "1",
            "HYPERFRAMES_NO_UPDATE_CHECK": "1",
            "HYPERFRAMES_SKIP_SKILLS": "1",
            "HYPERFRAMES_FONT_CACHE_DIR": str(home / "fonts"),
            "HYPERFRAMES_FFMPEG_PATH": self._found("ffmpeg", "ffmpeg"),
            "HYPERFRAMES_FFPROBE_PATH": self._found("ffprobe", "ffprobe"),
        }
        said = run_bounded(jail, environment, seconds, progress, temporary_prefix(folder))
        asked, code = _report(report, said)
        if asked:
            listed = ", ".join(shown(url) for url in asked)
            raise CommandError(
                RENDER_FAILED,
                f"La composición ha pedido algo a la red, que está cortada: {listed}.",
                "Quita de las escenas lo que carga de fuera y vuelve a mirar la hoja. Si no "
                f"cargan nada, lo ha pedido el navegador ({chrome[1]}): es un fallo de mcc.",
                details={"asked": [shown(url) for url in asked], "browser": chrome[1]},
            )
        if code != 0 or not output.is_file() or output.stat().st_size == 0:
            raise _failed(f"HyperFrames ha terminado con código {code}", said)
        capture = next((line for line in said if " capture · " in line), "")
        settings = {
            "quality": quality,
            "workers": workers,
            "network": "namespace" if isolated else "proxy",
            "capture": capture.strip().partition(" capture · ")[0] or "desconocida",
        }
        return output, settings

    def _isolation(self) -> list[str]:
        return isolation(self._runner)

    def _found(self, name: str, shown_as: str) -> str:
        found = self._runner.find(name)
        if found is None:
            raise _missing(shown_as, "Instálalo.")
        return str(Path(found).absolute())

    def _said(self, command: list[str]) -> str:
        return self._runner.run(command).stdout


def run_bounded(
    command: list[str],
    environment: Mapping[str, str],
    seconds: float,
    progress: Callable[[int], None],
    prefix: str = "mcc-",
) -> list[str]:
    """Runs it and returns the last lines it said; `RENDER_FAILED` if it takes too long.

    Its input stays open while it may run: closing it, as when this process ends, stops it.
    """
    lines: deque[str] = deque(maxlen=_LINES)
    _sweep(prefix)
    with tempfile.TemporaryDirectory(prefix=prefix, dir=_TEMPORARY_ROOT) as short:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=dict(environment) | {"TMPDIR": short},
                start_new_session=True,
            )
        except OSError as error:
            raise _failed("No se puede arrancar HyperFrames", []) from error
        reader = threading.Thread(target=_read, args=(process, lines, progress), daemon=True)
        reader.start()
        try:
            process.wait(seconds)
        except subprocess.TimeoutExpired:
            raise _failed(
                f"HyperFrames ha tardado más de {round(seconds)} segundos y se ha parado",
                list(lines),
            ) from None
        finally:
            _stop(process)
            reader.join(5)
    return list(lines)


def _sweep(prefix: str) -> None:
    """Removes the folders that a killed render of the same video left: our own names, our own
    folders and never through a link."""
    ours = re.compile(re.escape(prefix) + r"[a-z0-9_]{8}")
    for entry in _TEMPORARY_ROOT.glob(f"{prefix}*"):
        with contextlib.suppress(OSError):
            status = entry.lstat()
            if (
                ours.fullmatch(entry.name)
                and stat.S_ISDIR(status.st_mode)
                and status.st_uid == os.getuid()
            ):
                shutil.rmtree(entry, ignore_errors=True)


def _read(
    process: "subprocess.Popen[bytes]", lines: deque[str], progress: Callable[[int], None]
) -> None:
    assert process.stdout is not None
    last = -1
    while chunk := process.stdout.readline(_LINE):
        for line in chunk.decode("utf-8", "replace").split("\r"):
            if line.startswith(_PROGRESS):
                try:
                    percent = int(json.loads(line.removeprefix(_PROGRESS))["pct"])
                except (ValueError, KeyError, TypeError):
                    continue
                if percent > last:
                    last = percent
                    progress(percent)
            elif line.strip():
                lines.append(line.rstrip())


def _stop(process: "subprocess.Popen[bytes]") -> None:
    assert process.stdin is not None
    with contextlib.suppress(OSError):
        process.stdin.close()
    if process.poll() is None:
        # The jail stops what it runs when its input closes.
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(2)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _report(report: Path, said: list[str]) -> tuple[list[str], int]:
    try:
        with report.open("rb") as file:
            found = json.loads(file.read(64 * 1024))
        return [str(url) for url in found["asked"]], int(found["exit_code"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise _failed("HyperFrames no ha terminado", said) from error


def _version(studio: Path, package: str) -> str:
    found = json.loads((studio / "node_modules" / package / "package.json").read_bytes())
    return str(found["version"])


def _missing(tool: str, hint: str) -> CommandError:
    return CommandError(
        TOOL_MISSING,
        f"Falta {tool} para renderizar.",
        f"{hint} Compruébalo con `mcc doctor --profile studio`.",
    )


def _failed(reason: str, said: list[str]) -> CommandError:
    tail = shown(" ".join(" ".join(said).split()))[-_TAIL:]
    return CommandError(
        RENDER_FAILED,
        f"{reason}. No se ha registrado ningún render.",
        "Mira `details.log`, corrige la causa y repite la orden.",
        details={"log": tail},
    )
