"""Pydantic models, the source of the files in `schemas/` (AD-8).

A new optional field keeps `schema_version`; any other change raises it.
"""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# `ok` is true if and only if there is no error.
_OK_MATCHES_ERROR: dict[str, Any] = {
    "oneOf": [
        {"properties": {"ok": {"const": True}, "error": {"type": "null"}}},
        {"properties": {"ok": {"const": False}, "error": {"type": "object"}}},
    ]
}


class WarningModel(BaseModel):
    code: str
    message: str


class ErrorModel(BaseModel):
    code: str
    message: str
    hint: str
    retryable: bool
    details: dict[str, Any]


class MetaModel(BaseModel):
    request_id: str
    executed: bool
    duration_ms: int = Field(ge=0)
    version: str


class EnvelopeModel(BaseModel):
    """The single JSON document every `mcc` command writes to stdout."""

    model_config = ConfigDict(json_schema_extra=_OK_MATCHES_ERROR)

    schema_version: Literal[1]
    ok: bool
    command: str
    data: dict[str, Any] | None
    warnings: list[WarningModel]
    error: ErrorModel | None
    meta: MetaModel

    @model_validator(mode="after")
    def ok_matches_error(self) -> Self:
        if self.ok is not (self.error is None):
            raise ValueError("ok must be true if and only if error is null")
        return self


class ErrorCodeModel(BaseModel):
    exit_code: int = Field(ge=1, le=9)


class ErrorCatalogModel(BaseModel):
    schema_version: Literal[1]
    exit_codes: dict[int, str]
    errors: dict[str, ErrorCodeModel]
