"""Claude Code PreToolUse hook: deny the git shortcuts that skip the guards (AD-24).

Denies `git add -f`, `--no-verify`, other ways of switching the hooks off and forced pushes:
exit code 2 with the reason on stderr.
It is a help, not the guarantee: CI is. Standard library only, so that it runs before anything
is installed, also with an old system Python.
"""

from __future__ import annotations

import json
import re
import sys

BLOCK = 2

ADD_REASON = (
    "`git add -f` añade archivos ignorados (medios, secretos). "
    "Alternativa: `git add <archivo>` sin forzar; si está ignorado, va al almacén, no a git."
)
VERIFY_REASON = (
    "`--no-verify` (`git commit -n`) se salta las guardas locales. "
    "Alternativa: ejecuta la orden sin esa opción y corrige lo que indique el hook."
)
HOOKS_REASON = (
    "esa orden desactiva los hooks locales (`LEFTHOOK=0`, `core.hooksPath`). "
    "Alternativa: ejecuta la orden sin ello y corrige lo que indique el hook."
)
PUSH_REASON = (
    "la subida forzada puede borrar trabajo remoto. "
    "Alternativa: integra los cambios remotos o usa `git push --force-with-lease`."
)

SHELLS = {"sh", "bash", "zsh", "dash"}
# Words that may precede the real command.
KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time"}
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "timeout", "nice", "xargs", "stdbuf", "uv"}
# Commands whose arguments can set an environment variable for what runs next.
ENV_SETTERS = {"env", "export", "declare", "typeset", "readonly"}
LEFTHOOK_OFF = re.compile(r"LEFTHOOK=(0|(?i:false))")
HOOKS_PATH = "core.hookspath"  # git config keys ignore case.
# git options before the subcommand that take the next word.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
# `git commit` long options that take the next word, which is therefore not an option.
COMMIT_VALUE_OPTIONS = {
    "--message",
    "--file",
    "--reuse-message",
    "--reedit-message",
    "--template",
    "--author",
    "--date",
    "--fixup",
    "--squash",
    "--trailer",
    "--cleanup",
    "--pathspec-from-file",
}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\+?=")
# One backslash escape of the ANSI-C quoting `$'...'`.
ANSI_ESCAPE = re.compile(r"\\(x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|[0-7]{1,3}|.)", re.DOTALL)
ANSI_NAMES = {"n": "\n", "t": "\t", "r": "\r"}


class Scanner:
    """Split a shell line into simple commands, without expanding anything.

    Quoted text stays inside its word, so an option named in a message is not an option.
    Command substitutions are commands too. Heredoc bodies are data, not commands.
    """

    def __init__(self, text: str) -> None:
        self.text = text.replace("\\\n", "")
        self.position = 0
        self.commands: list[list[str]] = []
        # Heredoc bodies, with the command that reads each one.
        self.heredocs: list[tuple[list[str], str]] = []

    def scan(self, closing: str = "") -> None:
        words: list[str] = []
        word: list[str] | None = None
        pending: list[tuple[str, list[str]]] = []
        redirect = ""

        def end_word() -> None:
            nonlocal word, redirect
            if word is None:
                return
            value = "".join(word)
            if redirect in ("<<", "<<-"):
                pending.append((value, words))
            elif not redirect:
                words.append(value)
            word, redirect = None, ""

        def end_command() -> None:
            nonlocal words
            end_word()
            if words:
                self.commands.append(words)
            words = []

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
                    self.heredocs.append((reader, self._heredoc(delimiter)))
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
                end_command()
                if char == "(":
                    self.scan(")")
            else:
                word = [] if word is None else word
                self._word_part(char, word)
        end_command()

    def _word_part(self, char: str, word: list[str]) -> None:
        text = self.text
        if char == "\\":
            word.append(text[self.position : self.position + 1])
            self.position += 1
        elif char == "$" and text[self.position : self.position + 1] == "'":
            self.position += 1
            self._ansi_quoted(word)
        elif char == "$" and text[self.position : self.position + 1] == '"':
            pass  # `$"..."` is read as `"..."`.
        elif char == "'":
            end = text.find("'", self.position)
            end = len(text) if end < 0 else end
            word.append(text[self.position : end])
            self.position = end + 1
        elif char == '"':
            while self.position < len(text) and text[self.position] != '"':
                inner = text[self.position]
                self.position += 1
                if inner == "\\":
                    word.append(text[self.position : self.position + 1])
                    self.position += 1
                elif inner == "`" or (
                    inner == "$" and text[self.position : self.position + 1] == "("
                ):
                    self._substitution(inner)
                else:
                    word.append(inner)
            self.position += 1
        elif char == "`" or (char == "$" and text[self.position : self.position + 1] == "("):
            self._substitution(char)
        else:
            word.append(char)

    def _ansi_quoted(self, word: list[str]) -> None:
        """`$'...'`, where a backslash also escapes the closing quote."""
        text = self.text
        while self.position < len(text) and text[self.position] != "'":
            escape = ANSI_ESCAPE.match(text, self.position)
            if escape:
                word.append(unescape(escape.group(1)))
                self.position = escape.end()
            else:
                word.append(text[self.position])
                self.position += 1
        self.position += 1

    def _substitution(self, opening: str) -> None:
        if opening == "$":
            self.position += 1
            self.scan(")")
        else:
            self.scan("`")

    def _heredoc(self, delimiter: str) -> str:
        body: list[str] = []
        while self.position < len(self.text):
            end = self.text.find("\n", self.position)
            end = len(self.text) if end < 0 else end
            line = self.text[self.position : end]
            self.position = end + 1
            if line.lstrip("\t") == delimiter:
                break
            body.append(line)
        return "\n".join(body)


def unescape(escape: str) -> str:
    if escape[0] in "xu" and len(escape) > 1:
        return chr(int(escape[1:], 16))
    if escape[0] in "01234567":
        return chr(int(escape, 8))
    return ANSI_NAMES.get(escape, escape)


def name(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def program(words: list[str]) -> list[str]:
    """The command without assignments, keywords and wrappers."""
    start = 0
    while start < len(words) and (words[start] in KEYWORDS or ASSIGNMENT.match(words[start])):
        start += 1
    words = words[start:]
    if words and name(words[0]) in WRAPPERS:
        for position, word in enumerate(words[1:], 1):
            if name(word) in SHELLS | {"git", "eval"}:
                return words[position:]
    return words


def short_options(word: str) -> str:
    return word[1:] if word.startswith("-") and not word.startswith("--") else ""


def abbreviates(word: str, option: str, shortest: str) -> bool:
    """git accepts any unambiguous prefix of a long option."""
    return word.startswith(shortest) and option.startswith(word)


def commit_skips_hooks(arguments: list[str]) -> bool:
    position = 0
    while position < len(arguments):
        word = arguments[position]
        position += 1
        if word == "--":
            break
        if abbreviates(word, "--no-verify", "--no-veri"):
            return True
        if word in COMMIT_VALUE_OPTIONS:
            position += 1
        for index, letter in enumerate(short_options(word)):
            if letter == "n":
                return True
            if letter in "mFCctuS":
                # The rest of the word, or else the next word, is its value.
                if letter in "mFCct" and index + 2 == len(word):
                    position += 1
                break
    return False


def sets_hooks_path(option: str, value: str) -> bool:
    """A `-c` or `--config-env` global option, in either spelling, that moves the hooks."""
    if option.startswith("--config-env="):
        value = option.partition("=")[2]
    elif option not in ("-c", "--config-env"):
        return False
    return value.partition("=")[0].lower() == HOOKS_PATH


def git_problem(arguments: list[str]) -> str | None:
    position = 0
    while position < len(arguments) and arguments[position].startswith("-"):
        option = arguments[position]
        if sets_hooks_path(option, "".join(arguments[position + 1 : position + 2])):
            return HOOKS_REASON
        position += 2 if option in GIT_VALUE_OPTIONS else 1
    if position >= len(arguments):
        return None
    subcommand, rest = arguments[position], arguments[position + 1 :]
    options = rest[: rest.index("--")] if "--" in rest else rest
    if subcommand == "config":
        return HOOKS_REASON if HOOKS_PATH in (word.lower() for word in rest) else None
    if subcommand == "commit":
        return VERIFY_REASON if commit_skips_hooks(rest) else None
    if subcommand in ("add", "stage"):
        forced = any(
            "f" in short_options(word) or abbreviates(word, "--force", "--f") for word in options
        )
        return ADD_REASON if forced else None
    if any(abbreviates(word, "--no-verify", "--no-veri") for word in options):
        return VERIFY_REASON
    if subcommand == "am" and any("n" in short_options(word) for word in options):
        return VERIFY_REASON
    if subcommand == "push":
        for word in rest:
            # `-o` takes a value, so the letters after it are not options.
            if word == "--force" or "f" in short_options(word).split("o")[0]:
                return PUSH_REASON
            # A `+refspec` forces that ref.
            if word.startswith("+"):
                return PUSH_REASON
            # `--mirror` forces every ref and deletes the ones that only the remote has.
            if abbreviates(word, "--mirror", "--m"):
                return PUSH_REASON
    return None


def find_problem(command: str) -> str | None:
    scanner = Scanner(command)
    scanner.scan()
    for command_words in scanner.commands:
        words = program(command_words)
        # Assignments and wrapper arguments before the program, and those of `export` or `env`.
        settings = command_words[: len(command_words) - len(words)]
        if words and name(words[0]) in ENV_SETTERS:
            settings += words[1:]
        if any(LEFTHOOK_OFF.fullmatch(word) for word in settings):
            return HOOKS_REASON
        if not words:
            continue
        head, arguments = name(words[0]), words[1:]
        problem = None
        if head == "git":
            problem = git_problem(arguments)
        elif head == "eval":
            problem = find_problem(" ".join(arguments))
        elif head in SHELLS:
            for position, word in enumerate(arguments[:-1]):
                if "c" in short_options(word):
                    problem = find_problem(arguments[position + 1])
                    break
        if problem:
            return problem
    for reader, body in scanner.heredocs:
        words = program(reader)
        if words and name(words[0]) in SHELLS:
            problem = find_problem(body)
            if problem:
                return problem
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name", "Bash") != "Bash":
            return 0
        command = event["tool_input"]["command"]
        problem = find_problem(command)
    except Exception as error:
        # Any other exit code would let the command run.
        print(f"git-guard: no se puede revisar la orden: {error!r}", file=sys.stderr)
        return BLOCK
    if problem:
        print(f"git-guard: orden bloqueada: {problem}", file=sys.stderr)
        return BLOCK
    return 0


if __name__ == "__main__":
    sys.exit(main())
