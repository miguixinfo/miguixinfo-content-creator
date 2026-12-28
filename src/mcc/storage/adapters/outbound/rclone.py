"""rclone behind the `CloudBackend` port: it lists, reads and copies one file at a time.

It never gets `sync`, `bisync`, `move`, `delete`, `purge`, `cleanup` or `rmdir`. Only
`mcc sync cleanup` takes anything out: one file per call, with `deletefile`, to the trash.

It runs with a list of arguments, no shell, a time limit and a minimal environment, so that
no variable can add a filter, a flag, an option or a remote. Only the few that define a remote
in use, `RCLONE_CONFIG_<REMOTE>_<KEY>` with a key of `_REMOTE_KEYS`, reach it, and only with its
`_TYPE`. The type is the one value that is looked at. What it writes to stderr is read only to
tell the kind of failure, and is never repeated or logged: it may hold a token.
"""

import ctypes
import json
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Final

from mcc.shared.api import (
    AUTH_REJECTED,
    PROVIDER_UNAVAILABLE,
    REDACTED,
    SYNC_REMOTE_INVALID,
    TOOL_MISSING,
    CommandError,
    looks_secret,
    printable,
)
from mcc.storage.application.health import ConfigFileState
from mcc.storage.application.status import RemoteFile

TIMEOUT_SECONDS: Final = 600.0
# A render takes longer to travel than a listing.
UPLOAD_TIMEOUT_SECONDS: Final = 3600.0
_KEPT_VARIABLES: Final = (
    *("PATH", "HOME", "USER", "TMPDIR", "LANG", "LC_ALL", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"),
    *("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "RCLONE_CONFIG", "RCLONE_CONFIG_PASS"),
)
# What defines a remote of Drive. Any other option could point it at another account or folder,
# send the token elsewhere or change what a listing says.
_REMOTE_KEYS: Final = ("TYPE", "SCOPE", "CLIENT_ID", "CLIENT_SECRET", "TOKEN")
_NO_PROMPT: Final = "--ask-password=false"
_FLAGS: Final = (_NO_PROMPT, "--retries=1", "--drive-skip-gdocs", "--drive-skip-shortcuts")
_PLAIN: Final = ("--no-modtime", "--no-mimetype")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_REFUSED: Final = re.compile(
    r"invalid_grant|unauthorized|couldn't fetch token|token expired|empty token|\b401\b",
    re.IGNORECASE,
)
_NOT_FOUND: Final = 3
_NOTHING: Final = "No se ha comparado nada."
_REMOTE_TYPE: Final = re.compile(r"RCLONE_CONFIG_(.+?)_TYPE")
_VERSION: Final = re.compile(r"v?[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}(?![.0-9])")
_CHUNK: Final = 1024 * 1024
_ENDING: Final = (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
_PR_SET_PDEATHSIG: Final = 1
# Loaded before any fork: little may be done between it and the program of the child.
_LIBC: Final = ctypes.CDLL(None) if sys.platform == "linux" else None


class RcloneTool:
    """The executable: the one of the PATH or the one installed next to this Python."""

    def __init__(self, env: Mapping[str, str], timeout: float = TIMEOUT_SECONDS) -> None:
        self._given = env
        self._env = {name: env[name] for name in _KEPT_VARIABLES if name in env}
        self._timeout = timeout
        self._inherited: tuple[int, ...] = ()

    def admit(self, remote: str) -> None:
        """The variables that define that remote reach rclone. Without its `_TYPE` none does:
        they would change a remote of the file."""
        if not self.defined_in_environment(remote):
            return
        for key in _REMOTE_KEYS:
            name = f"{_prefix(remote)}{key}"
            if name in self._given:
                self._env[name] = self._given[name]

    def ignored_variables(self, remote: str) -> tuple[str, ...]:
        """The names of the variables of that remote that rclone does not get."""
        prefix = _prefix(remote)
        return tuple(sorted(n for n in self._given if n.startswith(prefix) and n not in self._env))

    def defined_in_environment(self, remote: str) -> bool:
        return f"{_prefix(remote)}TYPE" in self._given

    def defined_in_file(self, remote: str) -> bool:
        """Listed by a rclone that gets none of the variables."""
        return remote in RcloneTool(self._given, self._timeout)._listed()

    def token_variable(self, remote: str) -> str | None:
        return f"{_prefix(remote)}TOKEN" if self.defined_in_environment(remote) else None

    def environment_remotes(self) -> tuple[str, ...]:
        """The names of the remotes that variables define, as rclone lists them."""
        found = (_REMOTE_TYPE.fullmatch(name) for name in self._given)
        return tuple(sorted(match[1].lower() for match in found if match))

    def inherit(self, handle: int) -> None:
        """What is started from now on keeps that file open, and so its lock, even if `mcc`
        is killed and it is not."""
        self._inherited = (handle,)

    def command(self, *arguments: str) -> list[str]:
        found = shutil.which("rclone", path=self._env.get("PATH")) or shutil.which(
            "rclone", path=str(Path(sys.prefix) / "bin")
        )
        if found is None:
            raise _missing()
        return [found, *arguments]

    def start(self, command: list[str], errors: int) -> subprocess.Popen[bytes]:
        try:
            return subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                env=self._env,
                # A group of its own, so that what a wrapper starts is stopped with it.
                process_group=0,
                pass_fds=self._inherited,
                preexec_fn=_dying_with(os.getpid()),
            )
        except OSError as error:
            raise _missing() from error

    def run(self, *arguments: str, timeout: float | None = None) -> tuple[int, str, str]:
        process = self.start(self.command(*arguments), subprocess.PIPE)
        try:
            with _stopped_on_signal(process):
                out, errors = process.communicate(timeout=timeout or self._timeout)
        except subprocess.TimeoutExpired as error:
            raise _too_slow() from error
        finally:
            _stop(process)
        return (
            process.returncode,
            out.decode("utf-8", "surrogateescape"),
            errors.decode("utf-8", "replace"),
        )

    def stream(self, *arguments: str, timeout: float | None = None) -> Iterator[bytes]:
        process = self.start(self.command(*arguments), subprocess.DEVNULL)
        deadline = time.monotonic() + (timeout or self._timeout)
        try:
            with _stopped_on_signal(process):
                assert process.stdout is not None
                # Never a read that blocks: a child may keep the pipe open after its parent.
                with selectors.DefaultSelector() as ready:
                    ready.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        left = deadline - time.monotonic()
                        if left <= 0 or not ready.select(left):
                            raise _too_slow()
                        if not (chunk := os.read(process.stdout.fileno(), _CHUNK)):
                            break
                        yield chunk
                try:
                    code = process.wait(max(0.0, deadline - time.monotonic()))
                except subprocess.TimeoutExpired as error:
                    raise _too_slow() from error
                if code != 0:
                    raise _unavailable("rclone no ha podido leer un archivo de la nube.")
        finally:
            _stop(process)

    def version(self) -> str:
        code, out, _ = self.run("version")
        words = out.split()
        found = _VERSION.match(words[1]) if code == 0 and len(words) > 1 else None
        if found is None:
            raise _unavailable("rclone no dice su versión.")
        # Only the numbers: nothing else that it prints is repeated.
        return found[0]

    def remotes(self, *names: str) -> Mapping[str, str]:
        """The type of each of those remotes that exists. `listremotes --long` shows no key."""
        for name in names:
            self.admit(name)
        found = self._listed()
        types = {}
        for name in names:
            # rclone takes the type of a variable over that of the file, whatever the case of
            # the name, and lists such a remote in lower case. The listing trims it, so the
            # type to be checked is the one of the variable, as it is.
            if self.defined_in_environment(name):
                if name.lower() in found:
                    types[name] = self._given[f"{_prefix(name)}TYPE"]
            elif name in found:
                types[name] = found[name]
        return types

    def _listed(self) -> Mapping[str, str]:
        code, out, errors = self.run("listremotes", "--long", _NO_PROMPT)
        if code != 0:
            raise _failure(code, errors)
        found = {}
        for line in out.splitlines():
            name, separator, rest = line.partition(":")
            if separator and rest.split():
                found[name] = rest.split()[0]
        return found

    def config_file(self, forbidden: Mapping[str, str]) -> ConfigFileState:
        """Where the configuration is and who can read it. The file is not opened."""
        code, out, _ = self.run("config", "file", _NO_PROMPT)
        lines = out.strip().splitlines()
        if code != 0 or not lines or not Path(lines[-1]).is_absolute():
            raise _unavailable("rclone no dice dónde está su configuración.")
        path = Path(lines[-1]).resolve()
        shown = REDACTED if looks_secret(str(path)) else printable(str(path))
        try:
            mode = path.stat().st_mode
        except (OSError, ValueError):
            return ConfigFileState(shown, None, None)
        inside = next(
            (what for what, folder in forbidden.items() if path.is_relative_to(folder)), None
        )
        return ConfigFileState(shown, not mode & (stat.S_IRWXG | stat.S_IRWXO), inside)


class RcloneCloud:
    """One remote, `<name>:<folder>`, already checked. `types` is widened only by tests."""

    def __init__(self, tool: RcloneTool, remote: str, types: tuple[str, ...] = ("drive",)) -> None:
        self._tool = tool
        self._name, _, self._folder = remote.partition(":")
        self._types = types
        tool.admit(self._name)

    def check_type(self) -> None:
        if self._tool.remotes(self._name).get(self._name) not in self._types:
            raise CommandError(
                SYNC_REMOTE_INVALID,
                f"El remoto «{self._name}» no existe en rclone o no es de Google Drive.",
                "Compruébalo con `mcc doctor --profile sync` y `rclone listremotes --long`.",
                details={"field": "remote"},
            )

    def list_files(self, folder: str) -> tuple[RemoteFile, ...] | None:
        return self._list(folder, "--recursive")

    def list_folder(self, folder: str) -> tuple[RemoteFile, ...] | None:
        return self._list(folder)

    def upload(self, source: str, folder: str, path: str, versions: str, *, replace: bool) -> None:
        # `--immutable` refuses to overwrite; `--ignore-times` never skips by size and date.
        # `--backup-dir` goes always: it keeps whatever is found there.
        how = "--ignore-times" if replace else "--immutable"
        keep = [how, f"--backup-dir={self._path(versions)}"]
        code, _, errors = self._tool.run(
            "copyto",
            *_FLAGS,
            *keep,
            "--",
            source,
            f"{self._path(folder)}/{path}",
            timeout=UPLOAD_TIMEOUT_SECONDS,
        )
        if code != 0:
            raise self._failure(code, errors, "Lo que falta por subir está en `data.pending`.")

    def trash(self, folder: str, path: str) -> None:
        """Send one file to the trash of Drive. `deletefile` goes by name and looks at no hash:
        who calls has to have looked just before, and has to look again after, also when this
        fails. `--drive-use-trash=true` is always written, whatever the configuration says."""
        code, _, errors = self._tool.run(
            "deletefile",
            *_FLAGS,
            "--drive-use-trash=true",
            "--",
            f"{self._path(folder)}/{path}",
        )
        if code != 0:
            done = "Lo que no consta como quitado está en `data.pending`."
            raise self._failure(code, errors, done)

    def _list(self, folder: str, *depth: str) -> tuple[RemoteFile, ...] | None:
        code, out, errors = self._tool.run(
            "lsjson",
            *_FLAGS,
            *depth,
            "--files-only",
            "--hash",
            "--hash-type=sha256",
            *_PLAIN,
            "--",
            self._path(folder),
        )
        if code == _NOT_FOUND and self._surely_absent(folder):
            return None
        if code != 0:
            raise self._failure(code, errors)
        return tuple(_file(entry) for entry in _entries(out))

    def read(self, folder: str, path: str, count: int | None = None) -> Iterator[bytes]:
        limit = () if count is None else (f"--count={count}",)
        return self._tool.stream("cat", *_FLAGS, *limit, "--", f"{self._path(folder)}/{path}")

    def download(self, folder: str, path: str) -> Iterator[bytes]:
        """rclone only reads: `mcc` writes what arrives, so rclone never writes here."""
        source = f"{self._path(folder)}/{path}"
        return self._tool.stream("cat", *_FLAGS, "--", source, timeout=UPLOAD_TIMEOUT_SECONDS)

    def _failure(self, code: int, errors: str, done: str = _NOTHING) -> CommandError:
        return _failure(code, errors, done, self._tool.token_variable(self._name))

    def _path(self, folder: str) -> str:
        return f"{self._name}:{self._folder}/{folder}"

    def _surely_absent(self, folder: str) -> bool:
        """Only a listing of the parent that works and lacks the folder says it is not there."""
        above = f"{self._name}:"
        for part in f"{self._folder}/{folder}".split("/"):
            code, out, errors = self._tool.run(
                "lsjson", *_FLAGS, "--dirs-only", *_PLAIN, "--", above
            )
            if code != 0:
                raise self._failure(code, errors)
            if part not in [entry.get("Path") for entry in _entries(out)]:
                return True
            above += part if above.endswith(":") else f"/{part}"
        return False


def _prefix(remote: str) -> str:
    return f"RCLONE_CONFIG_{remote.upper()}_"


def _dying_with(parent: int) -> Callable[[], None] | None:
    """Best effort, Linux only: the system kills the child if `mcc` dies without stopping it.
    A Mac has nothing like it, and there only the push lock that the child holds protects."""
    if _LIBC is None:
        return None

    def tie() -> None:
        _LIBC.prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
        if os.getppid() != parent:
            os._exit(1)

    return tie


@contextmanager
def _stopped_on_signal(process: subprocess.Popen[bytes]) -> Iterator[None]:
    """A signal that would end `mcc` first stops the group of its child."""

    def end(number: int, _frame: object) -> None:
        if process.returncode is None:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)

    taken = []
    if threading.current_thread() is threading.main_thread():
        # One that is ignored, as under `nohup`, stays ignored.
        taken = [n for n in _ENDING if signal.getsignal(n) is signal.SIG_DFL]
    try:
        for number in taken:
            signal.signal(number, end)
        yield
    finally:
        for number in taken:
            signal.signal(number, signal.SIG_DFL)


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Kill what is left of its group and let go of its pipes, without reading them."""
    # Not yet waited for: its number, and so that of its group, is still its own.
    if process.returncode is None:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    for pipe in (process.stdout, process.stderr):
        if pipe is not None:
            pipe.close()
    process.wait()


def _too_slow() -> CommandError:
    return _unavailable("rclone no ha respondido a tiempo.")


def _entries(out: str) -> list[dict[str, Any]]:
    try:
        entries = json.loads(out)
    except (ValueError, RecursionError) as error:
        raise _not_understood() from error
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise _not_understood()
    return entries


def _file(entry: Mapping[str, Any]) -> RemoteFile:
    path, size, hashes = entry.get("Path"), entry.get("Size"), entry.get("Hashes")
    if not isinstance(path, str) or type(size) is not int or size < 0 or entry.get("IsDir"):
        raise _not_understood()
    digest = hashes.get("sha256") if isinstance(hashes, dict) else None
    # Anything but a SHA-256 is no hash, and the file is then read.
    usable = isinstance(digest, str) and _SHA256.fullmatch(digest) is not None
    return RemoteFile(path, size, digest if usable else None)


def _not_understood() -> CommandError:
    return _unavailable("El listado de la nube no se entiende.")


def _unavailable(message: str, exit_code: int | None = None, done: str = _NOTHING) -> CommandError:
    return CommandError(
        PROVIDER_UNAVAILABLE,
        message,
        f"{done} Comprueba la conexión y repite la orden.",
        retryable=True,
        details={} if exit_code is None else {"rclone_exit_code": exit_code},
    )


def _failure(
    exit_code: int, errors: str, done: str = _NOTHING, variable: str | None = None
) -> CommandError:
    """`variable` holds the token of a remote that no file defines."""
    if _REFUSED.search(errors):
        return CommandError(
            AUTH_REJECTED,
            "La nube no acepta la credencial de rclone.",
            f"Vuelve a dar el permiso y actualiza la variable `{variable}`."
            if variable
            else "Vuelve a autorizar el remoto con `rclone config reconnect <nombre>:`.",
            details={"rclone_exit_code": exit_code},
        )
    return _unavailable("La nube ha fallado antes de terminar.", exit_code, done)


def _missing() -> CommandError:
    return CommandError(
        TOOL_MISSING,
        "No se encuentra rclone.",
        "Instálalo y compruébalo con `mcc doctor --profile sync`.",
        details={"missing": ["rclone"]},
    )
