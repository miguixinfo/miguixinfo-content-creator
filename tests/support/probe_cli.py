"""Run `mcc` with extra test-only commands, in a real process."""

import logging
import sys
import warnings

from mcc.cli.api import create_app, execute
from mcc.shared.api import CommandResult

app = create_app()


@app.command()
def boom() -> None:
    raise RuntimeError("fallo provocado")


@app.command()
def warn() -> CommandResult:
    logging.getLogger("probe").warning("aviso de prueba")
    print("texto suelto")
    return CommandResult(data={}, text="")


@app.command()
def pywarn() -> CommandResult:
    warnings.warn("aviso de Python", stacklevel=1)
    return CommandResult(data={}, text="")


@app.command()
def unserializable() -> object:
    return CommandResult(data={"value": object()}, text="x")


@app.command()
def need(name: str) -> None:
    raise AssertionError(name)


sys.exit(execute(app, sys.argv[1:]))
