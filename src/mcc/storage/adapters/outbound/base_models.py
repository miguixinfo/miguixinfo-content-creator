"""`.mcc/sync/<project_id>.json` and `.mcc/sync/_common.json`, the base of a synchronization."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from mcc.shared.api import SchemaDocument


class _Model(BaseModel):
    # As the manifests: unknown fields are accepted.
    model_config = ConfigDict(extra="allow", strict=True)


class BaseFileModel(_Model):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)


class SyncBaseModel(_Model):
    """What the last synchronization of this copy of the store saw, by path."""

    schema_version: Literal[1]
    revision: int = Field(ge=1)
    remote: str = Field(min_length=1)
    files: dict[str, BaseFileModel]


def sync_base_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **SyncBaseModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("sync-base.schema.json", text.encode("utf-8"))
