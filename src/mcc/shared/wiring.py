"""Builds the shared adapters. Only `cli` calls this."""

from pathlib import Path

from mcc.shared.adapters.outbound.contracts import contract_documents, serialize_envelope
from mcc.shared.adapters.outbound.ndjson_logging import ndjson_logging
from mcc.shared.adapters.outbound.schema_files import SchemaFolder
from mcc.shared.application.schema_export import export_schemas
from mcc.shared.domain.envelope import CommandResult

__all__ = [
    "contract_documents",
    "export_contracts",
    "ndjson_logging",
    "serialize_envelope",
]


def export_contracts(directory: Path) -> CommandResult:
    return export_schemas(contract_documents(), SchemaFolder(directory))
