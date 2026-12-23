"""The envelope model enforces `ok` if and only if there is no error (INV-11.7)."""

from typing import Any

import jsonschema
import pytest
from pydantic import ValidationError

from mcc.shared.adapters.outbound.contract_models import EnvelopeModel
from tests.support.contracts import load

ERROR = {"code": "USAGE_ERROR", "message": "m", "hint": "h", "retryable": False, "details": {}}


def document(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema_version": 1,
        "ok": True,
        "command": "version",
        "data": {},
        "warnings": [],
        "error": None,
        "meta": {"request_id": "r", "executed": False, "duration_ms": 1, "version": "0.1.0"},
    }
    return base | changes


@pytest.mark.parametrize("changes", [{}, {"ok": False, "error": ERROR, "data": None}])
def test_consistent_documents_are_accepted(changes: dict[str, Any]) -> None:
    jsonschema.validate(document(**changes), load("cli-envelope.schema.json"))
    EnvelopeModel.model_validate(document(**changes))


@pytest.mark.parametrize("changes", [{"ok": False}, {"error": ERROR}])
def test_inconsistent_documents_are_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(document(**changes), load("cli-envelope.schema.json"))
    with pytest.raises(ValidationError):
        EnvelopeModel.model_validate(document(**changes))


@pytest.mark.parametrize("field", sorted(document()))
def test_every_envelope_field_is_required(field: str) -> None:
    incomplete = document()
    del incomplete[field]

    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(incomplete, load("cli-envelope.schema.json"))
