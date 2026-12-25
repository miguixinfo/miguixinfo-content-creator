"""rclone behind the `CloudBackend` port, with read-only commands only.

It runs with a list of arguments, no shell, a time limit and a minimal environment, so that
no variable can add a filter, a flag or a remote. What it writes to stderr is read only to
tell the kind of failure, and is never repeated or logged: it may hold a token.
"""

import json
import re
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Final

from mcc.shared.api import (
    AUTH_REJECTED,
    PROVIDER_UNAVAILABLE,
    SYNC_REMOTE_INVALID,
    TOOL_MISSING,
    CommandError,
)
from mcc.storage.application.health import ConfigFileState
from mcc.storage.application.status import RemoteFile

TIMEOUT_SECONDS: Final = 600.0
_KEPT_VARIABLES: Final = (
    *("PATH", "HOME", "USER", "TMPDIR", "LANG", "LC_ALL", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"),
    *("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "RCLONE_CONFIG", "RCLONE_CONFIG_PASS"),
)
_NO_PROMPT: Final = "--ask-password=false"
_FLAGS: Final = (_NO_PROMPT, "--retries=1", "--drive-skip-gdocs", "--drive-skip-shortcuts")
_PLAIN: Final = ("--no-modtime", "--no-mimetype")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_REFUSED: Final = re.compile(
    r"invalid_grant|unauthorized|couldn't fetch token|token expired|empty token|\b401\b",
    re.IGNORECASE,
)
_NOT_FOUND: Final = 3
_CHUNK: Final = 1024 * 1024


class RcloneTool:
    """The executable: the one of the PATH or the one installed next to this Python."""

    def __init__(self, env: Mapping[str, str], timeout: float = TIMEOUT_SECONDS) -> None:
        self._env = {name: env[name] for name in _KEPT_VARIABLES if name in env}
        self._timeout = timeout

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
            )
        except OSError as error:
            raise _missing() from error

    def run(self, *arguments: str) -> tuple[int, str, str]:
        process = self.start(self.command(*arguments), subprocess.PIPE)
        try:
            out, errors = process.communicate(timeout=self._timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            process.communicate()
            raise _unavailable("rclone no ha respondido a tiempo.") from error
        return (
            process.returncode,
            out.decode("utf-8", "surrogateescape"),
            errors.decode("utf-8", "replace"),
        )

    def stream(self, *arguments: str) -> Iterator[bytes]:
        process = self.start(self.command(*arguments), subprocess.DEVNULL)
        timer = threading.Timer(self._timeout, process.kill)
        timer.start()
        try:
            assert process.stdout is not None
            while chunk := process.stdout.read(_CHUNK):
                yield chunk
            if process.wait() != 0:
                raise _unavailable("rclone no ha podido leer un archivo de la nube.")
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
            process.communicate()

    def version(self) -> str:
        code, out, _ = self.run("version")
        words = out.split()
        if code != 0 or len(words) < 2:
            raise _unavailable("rclone no responde.")
        return words[1]

    def remotes(self) -> Mapping[str, str]:
        """Names and types only: `listremotes --long` shows no key."""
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
        if code != 0 or not lines:
            raise _unavailable("rclone no dice dónde está su configuración.")
        path = Path(lines[-1]).resolve()
        try:
            mode = path.stat().st_mode
        except OSError:
            return ConfigFileState(str(path), None, None)
        inside = next(
            (what for what, folder in forbidden.items() if path.is_relative_to(folder)), None
        )
        return ConfigFileState(str(path), not mode & (stat.S_IRWXG | stat.S_IRWXO), inside)


class RcloneCloud:
    """One remote, `<name>:<folder>`, already checked. `types` is widened only by tests."""

    def __init__(self, tool: RcloneTool, remote: str, types: tuple[str, ...] = ("drive",)) -> None:
        self._tool = tool
        self._name, _, self._folder = remote.partition(":")
        self._types = types

    def check_type(self) -> None:
        if self._tool.remotes().get(self._name) not in self._types:
            raise CommandError(
                SYNC_REMOTE_INVALID,
                f"El remoto «{self._name}» no existe en rclone o no es de Google Drive.",
                "Compruébalo con `mcc doctor --profile sync` y `rclone listremotes --long`.",
                details={"field": "remote"},
            )

    def list_files(self, folder: str) -> tuple[RemoteFile, ...] | None:
        code, out, errors = self._tool.run(
            "lsjson",
            *_FLAGS,
            "--recursive",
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
            raise _failure(code, errors)
        return tuple(_file(entry) for entry in _entries(out))

    def read(self, folder: str, path: str, count: int | None = None) -> Iterator[bytes]:
        limit = () if count is None else (f"--count={count}",)
        return self._tool.stream("cat", *_FLAGS, *limit, "--", f"{self._path(folder)}/{path}")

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
                raise _failure(code, errors)
            if part not in [entry.get("Path") for entry in _entries(out)]:
                return True
            above += part if above.endswith(":") else f"/{part}"
        return False


def _entries(out: str) -> list[dict[str, Any]]:
    try:
        entries = json.loads(out)
    except ValueError as error:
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


def _unavailable(message: str, exit_code: int | None = None) -> CommandError:
    return CommandError(
        PROVIDER_UNAVAILABLE,
        message,
        "No se ha comparado nada. Comprueba la conexión y repite la orden.",
        retryable=True,
        details={} if exit_code is None else {"rclone_exit_code": exit_code},
    )


def _failure(exit_code: int, errors: str) -> CommandError:
    if _REFUSED.search(errors):
        return CommandError(
            AUTH_REJECTED,
            "La nube no acepta la credencial de rclone.",
            "Vuelve a autorizar el remoto con `rclone config reconnect <nombre>:`.",
            details={"rclone_exit_code": exit_code},
        )
    return _unavailable("La nube ha fallado antes de terminar.", exit_code)


def _missing() -> CommandError:
    return CommandError(
        TOOL_MISSING,
        "No se encuentra rclone.",
        "Instálalo y compruébalo con `mcc doctor --profile sync`.",
        details={"missing": ["rclone"]},
    )
