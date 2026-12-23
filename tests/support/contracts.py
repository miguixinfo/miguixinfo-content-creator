"""Validate CLI outputs against the committed contracts in `schemas/`."""

import json
from pathlib import Path
from typing import Any

import jsonschema

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"


def load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
    return loaded


def assert_contract(document: dict[str, Any], exit_code: int) -> None:
    """INV-11.6 and INV-11.7 for one real output of `mcc`."""
    jsonschema.validate(document, load("cli-envelope.schema.json"))
    assert document["ok"] is (exit_code == 0)
    if document["error"] is not None:
        errors = load("error-codes.json")["errors"]
        assert errors[document["error"]["code"]]["exit_code"] == exit_code
