"""Claude Code PreToolUse hook: nothing paid outside the budget gate (story 9.6, AD-24).

Denies, with exit code 2 and the reason on stderr:
- a call to the MCP of a paid integration, unless it is one of its free tools or there is a
  permit of `mcc integrations allow-mcp`, which this takes: one call, during 15 minutes;
- a shell command that names a site of a paid integration and is not an order of `mcc`.

What is paid is read in each `integrations/<id>/guard.json`. It is a help, not the guarantee:
only Claude Code runs it. Standard library only, so that it runs before anything is installed.
"""

from __future__ import annotations

import json
import os
import platform
import re
import stat
import sys
import time
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from git_guard import ASSIGNMENT, KEYWORDS, SHELLS, Scanner, name, short_options  # noqa: E402

BLOCK = 2
ROOT = Path(__file__).resolve().parents[2]
PERMITS = "mcp-permits"
PERMIT_SECONDS = 15 * 60
# How far ahead of this clock a permit may say it was made.
SKEW_SECONDS = 60
MAX_BYTES = 64 * 1024
# What may run a text that a heredoc wrote.
RUNNERS = re.compile(r"sh|bash|zsh|dash|eval|source|\.|(python|node|ruby|perl|deno|bun)[0-9.]*")
UV_FLAGS = {"--locked", "--frozen", "--no-sync", "--inexact", "--quiet", "-q"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}

DIRECT_REASON = (
    "esa orden nombra un sitio de un servicio que cobra y no es una orden de `mcc`. "
    "Alternativa: pide con `mcc`, que pasa por la puerta de presupuesto; para escribir un "
    "archivo que lo cite, usa la herramienta de edición."
)


@dataclass(frozen=True)
class Service:
    """A paid integration as its `guard.json` says it; `broken` if it cannot be read."""

    id: str
    names: tuple[str, ...] = ()
    free: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    broken: bool = False


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document = dict(pairs)
    if len(document) != len(pairs):
        raise ValueError("repeated key")
    return document


def read_json(file: Path) -> dict[str, Any]:
    """A real, small file with one JSON object; anything else raises."""
    if not stat.S_ISREG(file.lstat().st_mode):
        raise ValueError("not a file")
    with file.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("too large")
    document = json.loads(content.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(document, dict):
        raise ValueError("not an object")
    return document


def texts(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(one, str) and one for one in value):
        raise ValueError("not a list of texts")
    return tuple(value)


def read_service(folder: Path) -> Service | None:
    """None if it declares nothing that is paid."""
    file = folder / "guard.json"
    try:
        if folder.is_symlink():
            raise ValueError("a link")
        try:
            file.lstat()
        except FileNotFoundError:
            return None
        document = read_json(file)
        hosts = texts(document["paid_hosts"])
        unit = document["unit"]
        if document["schema_version"] != 1 or not (unit is None or isinstance(unit, str)):
            raise ValueError("unknown shape")
        names = texts(document["mcp_servers"])
        free = texts(document["free_tools"])
    except (OSError, ValueError, KeyError, RecursionError):
        return Service(folder.name, broken=True)
    if unit is None and not hosts:
        return None
    return Service(folder.name, names, free, hosts)


def read_services(root: Path) -> list[Service]:
    """Raises if the folders cannot be listed: then nothing is known."""
    services = []
    for folder in sorted((root / "integrations").iterdir()):
        if folder.name.startswith("_") or not folder.is_dir():
            continue
        if (service := read_service(folder)) is not None:
            services.append(service)
    return services


def visible(text: str) -> str:
    """Without lookalike forms or anything invisible."""
    plain = unicodedata.normalize("NFKC", text)
    return "".join(c for c in plain if unicodedata.category(c) not in ("Cc", "Cf"))


def plain_name(text: str) -> str:
    """A server name as compared: case and punctuation do not count."""
    return "".join(c for c in visible(text).casefold() if c.isalnum())


def server_names(server: str) -> set[str]:
    """The names a server goes by, also without the prefix of a connector or a plugin."""
    folded = visible(server).casefold()
    names = {folded}
    if folded.startswith("claude_ai_"):
        names.add(folded[len("claude_ai_") :])
    if folded.startswith("plugin_"):
        names.update(folded[i + 1 :] for i, c in enumerate(folded) if c == "_")
    return {plain_name(one) for one in names} - {""}


def mcp_calls(tool_name: str) -> list[tuple[str, str]]:
    """Every way of reading `mcp__<server>__<tool>`, since both may hold `__`."""
    folded = visible(tool_name)
    if not folded.casefold().startswith("mcp__"):
        return []
    rest = folded[len("mcp__") :]
    splits = [(rest[: m.start()], rest[m.start() + 2 :]) for m in re.finditer("(?=__)", rest)]
    return [*splits, (rest, "")]


def state_folder(env: Mapping[str, str], home: Path) -> Path:
    """`MCC_STATE_DIR` as `mcc` finds it: variable, config file and default."""
    value = env.get("MCC_STATE_DIR", "")
    if not value:
        config = home / ".config/mcc/config.toml"
        if config.exists():
            import tomllib  # Python 3.11; without it a paid call is denied.

            value = tomllib.loads(config.read_text(encoding="utf-8")).get("state_dir", "")
    if not value:
        if platform.system() == "Darwin":
            return home / "Library/Application Support/mcc"
        xdg = Path(env.get("XDG_STATE_HOME", ""))
        return (xdg if xdg.is_absolute() else home / ".local/state") / "mcc"
    folder = Path(value).expanduser()
    if not folder.is_absolute():
        raise ValueError("MCC_STATE_DIR is not absolute")
    return folder


def take_permit(folder: Path, service: str, tool: str, now: float) -> bool:
    """Uses up one permit in time for that tool. The rename is won by one call only."""
    if not folder.is_dir():
        return False
    for file in sorted(folder.glob("*.json")):
        try:
            permit = read_json(file)
            made = datetime.fromisoformat(permit["created_at"])
            if made.utcoffset() is None:
                continue
            if (permit["integration"], permit["tool"]) != (service, tool):
                continue
            if not -SKEW_SECONDS <= now - made.timestamp() <= PERMIT_SECONDS:
                continue
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            continue
        try:
            file.rename(file.with_suffix(".used"))
        except FileNotFoundError:
            continue  # another call took it
        return True
    return False


def mcp_problem(
    tool_name: str,
    services: list[Service],
    env: Mapping[str, str],
    home: Path,
    now: float,
) -> str | None:
    for server, tool in mcp_calls(tool_name):
        names = server_names(server)
        for service in services:
            if not names & {plain_name(one) for one in (service.id, *service.names)}:
                continue
            if service.broken:
                return (
                    f"no se puede leer `integrations/{service.id}/guard.json`, así que no se "
                    "sabe qué cobra. Alternativa: corrígelo y mira `mcc integrations validate`."
                )
            # A free tool is said exactly: a lookalike is not it.
            if tool in service.free and visible(tool_name) == tool_name:
                return None
            folder = state_folder(env, home) / PERMITS / service.id
            if take_permit(folder, service.id, tool, now):
                return None
            return (
                f"«{service.id}» cobra y no hay un permiso vigente para «{tool}». Alternativa: "
                f"`mcc integrations allow-mcp {service.id} --project <p> --tool {tool} "
                "--max-cost <n> --execute`, que vale para una llamada durante 15 minutos."
            )
    return None


@dataclass
class Command:
    words: list[str] = field(default_factory=list)
    # Where it is redirected to or from.
    targets: list[str] = field(default_factory=list)
    piped: bool = False


class Commands(Scanner):
    """As the scanner of `git_guard`, but keeping redirections, pipes and heredoc readers."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.found: list[Command] = []
        self.bodies: list[tuple[Command, str]] = []

    def scan(self, closing: str = "") -> None:
        command = Command()
        word: list[str] | None = None
        pending: list[tuple[str, Command]] = []
        redirect = ""

        def end_word() -> None:
            nonlocal word, redirect
            if word is None:
                return
            value = "".join(word)
            if redirect in ("<<", "<<-"):
                pending.append((value, command))
            elif redirect:
                command.targets.append(value)
            else:
                command.words.append(value)
            word, redirect = None, ""

        def end_command() -> None:
            nonlocal command
            end_word()
            if command.words or command.targets or any(r is command for _, r in pending):
                self.found.append(command)
            command = Command()

        text = self.text
        while self.position < len(text):
            char = text[self.position]
            self.position += 1
            if closing and char == closing:
                break
            if char in " \t\r":
                end_word()
            elif char == "\n":
                end_command()
                for delimiter, reader in pending:
                    self.bodies.append((reader, self._heredoc(delimiter)))
                pending = []
            elif char == "#" and word is None:
                end = text.find("\n", self.position)
                self.position = len(text) if end < 0 else end
            elif char in "<>":
                if word is not None and "".join(word).isdigit():
                    word = None
                end_word()
                operator = re.compile(r"[<>&|-]*").match(text, self.position)
                assert operator is not None
                redirect = char + operator.group()
                self.position = operator.end()
            elif char in ";&|()":
                if char == "|":
                    if text[self.position : self.position + 1] == "|":
                        self.position += 1
                    else:
                        command.piped = True
                end_command()
                if char == "(":
                    self.scan(")")
            else:
                word = [] if word is None else word
                self._word_part(char, word)
        end_command()


def program(words: list[str]) -> list[str]:
    """The command without assignments, keywords, `env`, `timeout`, `nohup` and `uv run`."""
    position = 0
    while position < len(words):
        word = words[position]
        if word in KEYWORDS or word == "nohup" or ASSIGNMENT.match(word):
            position += 1
        elif name(word) == "env":
            position += 1
            while position < len(words) and words[position] == "-i":
                position += 1
        elif name(word) == "timeout" and words[position + 1 : position + 2]:
            if not words[position + 1][:1].isdigit():
                break
            position += 2
        elif name(word) == "uv" and words[position + 1 : position + 2] == ["run"]:
            position += 2
            while position < len(words) and words[position] in UV_FLAGS:
                position += 1
        else:
            break
    return words[position:]


def checked_words(words: list[str]) -> list[str]:
    """What of a command may not name a paid site: all but the arguments of `mcc` and of
    `git commit`, which are text for this machine."""
    run = program(words)
    if not run:
        return words
    head = name(run[0])
    before = words[: len(words) - len(run)]
    if head == "mcc" or (
        re.fullmatch(r"python[0-9.]*", head) and run[1:3] == ["-m", "mcc.cli.wiring"]
    ):
        return before
    if head == "git":
        position = 1
        while position < len(run) and run[position].startswith("-"):
            position += 2 if run[position] in GIT_VALUE_OPTIONS else 1
        if run[position : position + 1] == ["commit"]:
            return before + run[: position + 1]
    return words


def script_of(words: list[str]) -> tuple[str, list[str]] | None:
    """The script that a shell or `eval` is given, and the other words."""
    run = program(words)
    before = words[: len(words) - len(run)]
    if not run:
        return None
    if name(run[0]) == "eval":
        return " ".join(run[1:]), [*before, run[0]]
    if name(run[0]) in SHELLS:
        for position in range(1, len(run) - 1):
            if "c" in short_options(run[position]):
                return run[position + 1], before + run[: position + 1] + run[position + 2 :]
    return None


def names_a_site(text: str, services: list[Service]) -> bool:
    """`text` as the program that receives it may read it."""
    for _ in range(8):
        plain = visible(unquote(text)).replace("\u3002", ".").casefold()
        if plain == text:
            break
        text = plain
    else:
        return True  # encoded too many times to tell
    for service in services:
        for host in service.hosts:
            if re.search(rf"(?<![a-z0-9-]){re.escape(host.casefold())}(?![a-z0-9-])", text):
                return True
        # With no list, any site with its name.
        if service.broken and re.search(rf"{re.escape(service.id.casefold())}\.[a-z]{{2}}", text):
            return True
    return False


def calls_directly(text: str, services: list[Service]) -> bool:
    scanner = Commands(text)
    scanner.scan()
    runs = [program(command.words) for command in scanner.found]
    any_runner = any(run and RUNNERS.fullmatch(name(run[0])) for run in runs)
    for command in scanner.found:
        words = command.words
        if inner := script_of(words):
            script, words = inner
            if calls_directly(script, services):
                return True
        if any(names_a_site(word, services) for word in checked_words(words) + command.targets):
            return True
    for reader, body in scanner.bodies:
        run = program(reader.words)
        # What `cat` only writes is data, unless something in the line could run it.
        written = bool(run) and name(run[0]) == "cat" and not (reader.piped or any_runner)
        own = bool(run) and checked_words(reader.words) != reader.words
        if not (written or own) and names_a_site(body, services):
            return True
    return False


def find_problem(
    event: Any, root: Path, env: Mapping[str, str], home: Path, now: float
) -> str | None:
    """Raises for an event or a repository that cannot be read."""
    tool_name = event["tool_name"]
    if not isinstance(tool_name, str):
        raise TypeError("tool_name is not a text")
    if tool_name == "Bash":
        command = event["tool_input"]["command"]
        if not isinstance(command, str):
            raise TypeError("command is not a text")
        return DIRECT_REASON if calls_directly(command, read_services(root)) else None
    if mcp_calls(tool_name):
        return mcp_problem(tool_name, read_services(root), env, home, now)
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        problem = find_problem(event, ROOT, os.environ, Path.home(), time.time())
    except Exception as error:
        # Any other exit code would let the call run.
        print(f"paid-guard: no se puede revisar la llamada: {error!r}", file=sys.stderr)
        return BLOCK
    if problem:
        print(f"paid-guard: llamada bloqueada: {problem}", file=sys.stderr)
        return BLOCK
    return 0


if __name__ == "__main__":
    sys.exit(main())
