"""Write the generated contracts, only when they differ."""

from collections.abc import Sequence
from typing import Protocol

from mcc.shared.domain.envelope import CommandResult
from mcc.shared.domain.schema import SchemaDocument


class SchemaStore(Protocol):
    directory: str

    def read(self, name: str) -> bytes | None: ...

    def write(self, name: str, content: bytes) -> None: ...


def export_schemas(documents: Sequence[SchemaDocument], store: SchemaStore) -> CommandResult:
    changed = False
    for document in documents:
        if store.read(document.name) != document.content:
            store.write(document.name, document.content)
            changed = True
    text = (
        f"Esquemas actualizados en {store.directory}."
        if changed
        else f"Los esquemas de {store.directory} ya estaban al día."
    )
    files = [document.name for document in documents]
    return CommandResult(
        data={"changed": changed, "directory": store.directory, "files": files}, text=text
    )
