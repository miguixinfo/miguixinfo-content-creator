"""Run one command and write exactly one document to stdout (AD-3)."""

import io
import logging
import re
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager, redirect_stdout
from typing import Any

import typer
from typer.main import get_command

from mcc.shared.api import (
    EXIT_INTERNAL,
    EXIT_OK,
    EXIT_USAGE,
    INTERNAL_ERROR,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    Envelope,
    ErrorInfo,
    Meta,
    WarningInfo,
    exit_code_for,
)

PROGRAM = "mcc"
logger = logging.getLogger(PROGRAM)
# What bytes that are not UTF-8 become in the environment and the command line.
_SURROGATE = re.compile("[\ud800-\udfff]")


def run(
    app: typer.Typer,
    argv: Sequence[str],
    *,
    version: str,
    logging_scope: Callable[[str], AbstractContextManager[None]],
    serialize: Callable[[Envelope], str],
) -> int:
    started = time.monotonic()
    request_id = uuid.uuid4().hex
    args, human = _take_human_flag(argv)

    def document(
        command: str,
        data: Mapping[str, Any] | None = None,
        error: ErrorInfo | None = None,
        warnings: tuple[WarningInfo, ...] = (),
        executed: bool = False,
    ) -> str:
        duration_ms = round((time.monotonic() - started) * 1000)
        meta = Meta(request_id, executed=executed, duration_ms=duration_ms, version=version)
        envelope = Envelope(command, meta, data=data, error=error, warnings=warnings)
        return serialize(envelope)

    def failure(
        command: str, error: ErrorInfo, exit_code: int, partial: CommandError | None = None
    ) -> tuple[str, int]:
        data = partial.data if partial else None
        try:
            if human:
                report = [partial.text] if partial and partial.text else []
                output = "\n".join([*report, _error_text(error)])
            else:
                output = document(command, data, error)
        except Exception:
            # For instance `details` that JSON cannot hold: still answer with an envelope.
            logger.exception("Error imposible de serializar")
            error, exit_code = _internal_error(), EXIT_INTERNAL
            output = _error_text(error) if human else document(command, error=error)
        return output, exit_code

    with logging_scope(request_id):
        command = ""
        # Help and stray prints are captured so stdout only ever gets one document.
        captured = io.StringIO()
        try:
            # Built once: `app(...)` would build the whole tree of orders again.
            tree = get_command(app)
            command = _command_path(tree, args)
            with redirect_stdout(captured):
                returned = tree.main(
                    args=args,
                    prog_name=PROGRAM,
                    standalone_mode=False,
                    # Commands that keep a record of what they do read it from here.
                    obj=request_id,
                )
            result, stray = _result_of(returned, captured.getvalue())
            if stray:
                logger.warning("Salida inesperada en stdout: %s", stray)
            if human:
                notes = [f"Aviso [{w.code}]: {w.message}" for w in result.warnings]
                output = "\n".join([result.text, *notes])
            else:
                output = document(
                    command, result.data, warnings=result.warnings, executed=result.executed
                )
            exit_code = EXIT_OK
        except CommandError as exception:
            partial: CommandError | None = exception
            try:
                exit_code = exit_code_for(exception.code)
                error = ErrorInfo(
                    code=exception.code,
                    message=exception.message,
                    hint=exception.hint,
                    retryable=exception.retryable,
                    details=exception.details,
                )
            except LookupError:
                logger.exception("Error sin catalogar")
                error, exit_code, partial = _internal_error(), EXIT_INTERNAL, None
            output, exit_code = failure(command, error, exit_code, partial)
        except typer.TyperException as exception:
            if exception.exit_code == EXIT_USAGE:
                error = ErrorInfo(
                    code=USAGE_ERROR,
                    message="Uso incorrecto de la orden.",
                    hint="Consulta las órdenes y opciones con `mcc --help`.",
                    details={"reason": _usage_reason(exception)},
                )
                exit_code = EXIT_USAGE
            else:
                logger.exception("Error interno")
                error, exit_code = _internal_error(), EXIT_INTERNAL
            output, exit_code = failure(command, error, exit_code)
        except (Exception, SystemExit):
            # Typer reports --help and usage errors without `SystemExit` in this mode, so
            # one can only come from a command that skips the envelope.
            logger.exception("Error interno")
            output, exit_code = failure(command, _internal_error(), EXIT_INTERNAL)

        sys.stdout.write(_escape_surrogates(output, human) + "\n")
    return exit_code


def _escape_surrogates(output: str, human: bool) -> str:
    """Show them as `\\udcff`, so that any value can be written as UTF-8."""
    # They only appear inside JSON strings, where the backslash itself is escaped: a lone
    # `\udcff` escape would not be text for a strict parser.
    backslash = "\\" if human else "\\\\"
    return _SURROGATE.sub(lambda found: f"{backslash}u{ord(found[0]):04x}", output)


def _usage_reason(error: typer.TyperException) -> str:
    """What is wrong, without any value of the command line: one could be a secret.

    Only names that belong to the application are repeated.
    """
    kind = type(error).__name__
    # These name the options and arguments of the application, never what was typed.
    if kind in ("MissingParameter", "BadOptionUsage", "BadArgumentUsage"):
        return error.format_message()
    if kind == "NoSuchOption":
        possible = ", ".join(sorted(getattr(error, "possibilities", None) or ()))
        return f"No such option. (Possible options: {possible})" if possible else "No such option."
    if isinstance(error, typer.BadParameter):
        hint: Any = error.param_hint
        if hint is None and error.param is not None:
            hint = error.param.get_error_hint()
        if hint is None:
            # Raised by `mcc` itself, with a text of its own.
            return error.format_message()
        name = hint if isinstance(hint, str) else " / ".join(map(repr, hint))
        choices = getattr(getattr(error.param, "type_descriptor", None), "choices", None)
        valid = f" Valid values: {', '.join(map(str, choices))}." if choices else ""
        return f"Invalid value for {name}.{valid}"
    message = error.format_message()
    for known in ("Got unexpected extra argument", "No such command", "Missing command"):
        if message.startswith(known):
            return f"{known}."
    return "Invalid command line."


def _take_human_flag(argv: Sequence[str]) -> tuple[list[str], bool]:
    """`--human` is accepted anywhere before `--`, also when parsing fails."""
    end = list(argv).index("--") if "--" in argv else len(argv)
    options = [arg for arg in argv[:end] if arg != "--human"]
    return options + list(argv[end:]), len(options) < end


def _command_path(tree: object, args: Sequence[str]) -> str:
    node = tree
    path: list[str] = []
    for arg in args:
        if arg.startswith("-"):
            continue
        child = getattr(node, "commands", {}).get(arg)
        if child is None:
            break
        path.append(arg)
        node = child
    if not path and "--version" in args:
        return "version"
    return " ".join(path)


def _result_of(returned: object, printed: str) -> tuple[CommandResult, str]:
    """Return the command result and any text printed besides it."""
    printed = printed.strip()
    if isinstance(returned, CommandResult):
        return returned, printed
    if returned == EXIT_OK and printed:
        return CommandResult(data={"help": printed}, text=printed), ""
    raise TypeError(f"the command returned {returned!r} instead of a CommandResult")


def _internal_error() -> ErrorInfo:
    return ErrorInfo(
        code=INTERNAL_ERROR,
        message="Error interno de mcc.",
        hint="Es un fallo del programa; la traza está en stderr.",
    )


def _error_text(error: ErrorInfo) -> str:
    lines = [f"Error [{error.code}]: {error.message}"]
    if reason := error.details.get("reason"):
        lines.append(str(reason))
    lines.append(error.hint)
    return "\n".join(lines)
