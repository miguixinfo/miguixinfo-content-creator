"""`library/ingest/<batch>.json` on files: checked against its model, written aside and swapped
in, and only over what was read (AD-7). No hard link is needed.
"""

import json
import os
import tempfile
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from mcc.editing.adapters.outbound.inventory_models import InventoryModel
from mcc.editing.adapters.outbound.library_files import sync_folder
from mcc.editing.application.library import Document
from mcc.shared.api import (
    CONTENT_ROOT_NOT_WRITABLE,
    MANIFEST_INVALID,
    PATH_OUTSIDE_PROJECT,
    REVISION_CONFLICT,
    CommandError,
)

# Some kilobytes per clip; what is far beyond is not an inventory.
_LARGEST: Final = 64 * 1024 * 1024


def _content(document: Document) -> bytes:
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    InventoryModel.model_validate_json(text)
    return text.encode("utf-8")


def _invalid(path: Path) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"Inventario no válido «{path}».",
        "Corrige el archivo a mano; mcc no lo ha cambiado.",
        details={"path": str(path)},
    )


class InventoryFiles:
    """`folder` is `library/`, built on the resolved path of the store."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder / "ingest"

    def read_all(self) -> dict[str, Document]:
        found = {}
        self._direct(self._folder)
        try:
            paths = sorted(self._folder.iterdir())
        except FileNotFoundError:
            return {}
        except OSError:
            # What cannot be listed must not look empty.
            raise _invalid(self._folder) from None
        for path in paths:
            if path.name.startswith(".") or path.suffix != ".json":
                continue
            document = self._read(path)
            # Another name, such as a copy left by a sync, is still read: it says what is kept.
            found[path.stem] = document
        return found

    def _read(self, path: Path) -> Document:
        self._direct(path)
        try:
            with path.open("rb") as file:
                content = file.read(_LARGEST + 1)
            if len(content) > _LARGEST:
                raise ValueError("too large")
            InventoryModel.model_validate_json(content)
            document: Document = json.loads(content)
        except (OSError, ValueError, ValidationError, RecursionError):
            raise _invalid(path) from None
        return document

    def write(self, document: Document, previous: Document | None) -> None:
        target = self._folder / f"{document['batch_id']}.json"
        content = _content(document)
        try:
            self._direct(self._folder)
            self._folder.mkdir(parents=True, exist_ok=True)
            self._direct(target)
            handle, name = tempfile.mkstemp(dir=self._folder, prefix=f".{target.name}.")
            temporary = Path(name)
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())
                temporary.chmod(0o644)
                if temporary.read_bytes() != content:
                    raise OSError("what was read back is not what was written")
                # As late as possible: another machine may have written it.
                if (self._read(target) if os.path.lexists(target) else None) != previous:
                    raise CommandError(
                        REVISION_CONFLICT,
                        f"«{target}» ha cambiado desde que se leyó; no se ha sustituido.",
                        "Repite la orden.",
                        details={"path": str(target)},
                    )
                temporary.replace(target)
                sync_folder(self._folder)
                sync_folder(self._folder.parent)
            finally:
                temporary.unlink(missing_ok=True)
        except OSError as error:
            raise CommandError(
                CONTENT_ROOT_NOT_WRITABLE,
                f"No se puede escribir «{target}».",
                "Revisa los permisos y el espacio del almacén.",
                details={"path": str(target)},
            ) from error

    def _direct(self, path: Path) -> None:
        if path.resolve() != path:
            raise CommandError(
                PATH_OUTSIDE_PROJECT,
                f"«{path}» pasa por un enlace; no se usa.",
                "Quita el enlace del almacén y repite la orden.",
                details={"path": str(path)},
            )
