"""Turn domain objects and pydantic models into the published JSON."""

import json
from typing import Any

from mcc.shared.adapters.outbound.contract_models import (
    EnvelopeModel,
    ErrorCatalogModel,
    ErrorCodeModel,
)
from mcc.shared.domain.envelope import SCHEMA_VERSION, Envelope
from mcc.shared.domain.errors import CATALOG, EXIT_MEANINGS
from mcc.shared.domain.schema import SchemaDocument

ENVELOPE_SCHEMA = "cli-envelope.schema.json"
ERROR_CODES = "error-codes.json"


def serialize_envelope(envelope: Envelope) -> str:
    """One line of JSON, checked against the model that defines the contract."""
    model = EnvelopeModel.model_validate(envelope.to_dict())
    return json.dumps(model.model_dump(), ensure_ascii=False)


def contract_documents() -> tuple[SchemaDocument, ...]:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **EnvelopeModel.model_json_schema(),
    }
    catalog = ErrorCatalogModel(
        schema_version=SCHEMA_VERSION,
        exit_codes=dict(EXIT_MEANINGS),
        errors={entry.code: ErrorCodeModel(exit_code=entry.exit_code) for entry in CATALOG},
    )
    return (
        _document(ENVELOPE_SCHEMA, schema),
        _document(ERROR_CODES, catalog.model_dump(mode="json")),
    )


def _document(name: str, value: dict[str, Any]) -> SchemaDocument:
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(name, text.encode("utf-8"))
