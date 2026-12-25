"""`library/ingest/<batch>.json`: its model and the source of its schema (AD-8).

Strict: an unknown field is refused, so that no place, serial number or absolute path slips
into it (E07-REQ-01.10).
"""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcc.shared.api import SchemaDocument

# Relative, with `/`, and no part of it is `.` or `..`.
_PATH = r"^(?!\.{0,2}(/|$))[^/]+(/(?!\.{0,2}(/|$))[^/]+)*$"

RelativePath = Annotated[str, Field(pattern=_PATH)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Batch = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
Size = Annotated[int, Field(ge=0)]
Seconds = Annotated[float, Field(ge=0)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, regex_engine="python-re")


class TrackModel(_Model):
    index: int
    kind: str
    codec: str | None
    tag: str | None
    profile: str | None
    width: int | None
    height: int | None
    pix_fmt: str | None
    bits: int | None
    color_range: str | None
    color_space: str | None
    color_transfer: str | None
    color_primaries: str | None
    rate_nominal: str | None
    rate_average: str | None
    rotation: int | None
    channels: int | None
    sample_rate: int | None
    duration_s: float | None


class ProbeModel(_Model):
    start_s: float | None
    tracks: list[TrackModel]


class FileModel(_Model):
    path: RelativePath
    sha256: Sha256
    size_bytes: Size
    start_s: Seconds
    duration_s: Seconds
    # Where the copy is below `library/raw/<batch>/`, when that name was taken.
    stored_as: RelativePath | None = None


class AssetModel(_Model):
    asset_id: Annotated[str, Field(pattern=r"^ast_[0-9A-HJKMNP-TV-Z]{26}$")]
    storage: Literal["copied", "referenced"]
    volume: str | None
    # Of the file, or of the hashes of its files, one per line and in order.
    sha256: Sha256
    files: Annotated[list[FileModel], Field(min_length=1)]
    size_bytes: Size
    duration_s: Seconds
    recorded_at: str | None
    clock: Literal["claimed"] | None
    device: str | None
    has_location: bool | Literal["unknown"]
    completeness: Literal["complete", "truncated", "unverified"]
    probe: ProbeModel
    warnings: list[Literal["CHAPTER_MISSING"]]


class SkippedModel(_Model):
    path: RelativePath
    reason: str
    duplicate_of: str | None = None


class InventoryModel(_Model):
    schema_version: Literal[1]
    revision: Annotated[int, Field(ge=1)]
    batch_id: Batch
    assets: list[AssetModel]
    skipped: list[SkippedModel]


def inventory_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **InventoryModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("ingest.schema.json", text.encode("utf-8"))
