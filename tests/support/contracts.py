"""Validate CLI outputs against the committed contracts in `schemas/`."""

import json
from functools import cache
from pathlib import Path
from typing import Any

import jsonschema
from jsonschema.exceptions import best_match
from jsonschema.protocols import Validator

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"


def load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
    return loaded


@cache
def _envelope() -> Validator:
    """Checked against its metaschema once per process, not on every output."""
    schema = load("cli-envelope.schema.json")
    validator = jsonschema.validators.validator_for(schema)
    validator.check_schema(schema)
    return validator(schema)


def assert_contract(document: dict[str, Any], exit_code: int) -> None:
    """INV-11.6 and INV-11.7 for one real output of `mcc`."""
    # As `jsonschema.validate`, which would check the schema itself again each time.
    if error := best_match(_envelope().iter_errors(document)):
        raise error
    assert document["ok"] is (exit_code == 0)
    if document["error"] is not None:
        errors = load("error-codes.json")["errors"]
        assert errors[document["error"]["code"]]["exit_code"] == exit_code
