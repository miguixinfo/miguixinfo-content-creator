"""Loads the adapter of an integration from its folder of the repository (AD-23), and reads
the text of a request. Never from the store."""

import importlib.util
import os
import stat
import sys
from pathlib import Path
from typing import Final

from mcc.integrations.adapters.outbound.declarations import FOLDER
from mcc.integrations.application.generation import MediaGenerator
from mcc.integrations.domain.declaration import Declaration
from mcc.shared.api import INTEGRATION_NOT_RUNNABLE, MANIFEST_INVALID, CommandError

# Far above the longest prompt.
MAX_PROMPT_BYTES: Final = 64 * 1024


def load_generator(repository: Path, declaration: Declaration) -> MediaGenerator:
    """The declaration was read from that folder, which is neither a link nor in the store."""
    name, adapter = declaration.declared["id"], declaration.declared["adapter"]
    if adapter is None:
        raise _unusable("no tiene adaptador")
    file_name, factory = adapter.split(":")
    path = repository / FOLDER / name / file_name
    if path.is_symlink() or not path.is_file():
        raise _unusable("falta el archivo de su adaptador (no vale un enlace)")
    module_name = f"mcc_integration_{name.replace('-', '_')}"
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        generator: MediaGenerator = getattr(module, factory)()
    except Exception:
        sys.modules.pop(module_name, None)
        raise _unusable("su adaptador no se puede cargar") from None
    return generator


def read_prompt(path: str) -> str:
    """The whole text of a regular file; a pipe never blocks the order."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise OSError("not a file")
            content = os.read(handle, MAX_PROMPT_BYTES + 1)
        finally:
            os.close(handle)
        if len(content) > MAX_PROMPT_BYTES:
            raise OSError("too long")
        return content.decode("utf-8")
    except (OSError, ValueError):
        raise CommandError(
            MANIFEST_INVALID,
            "No se puede leer el texto de la petición.",
            "`--prompt-file` es un archivo de texto UTF-8 de hasta 64 KiB.",
            details={"field": "prompt_file"},
        ) from None


def _unusable(why: str) -> CommandError:
    return CommandError(
        INTEGRATION_NOT_RUNNABLE,
        f"Esa integración no se puede usar: {why}.",
        "Revisa su carpeta en `integrations/`.",
    )
