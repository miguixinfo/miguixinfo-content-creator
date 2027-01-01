"""`metrics/<account_id>.jsonl`: the model of a line, the source of its schema, and its codec.

A line is checked when written. Those already there are only read, and never rewritten (AD-22).
"""

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from mcc.shared.api import MANIFEST_INVALID, CommandError, SchemaDocument

# A longer file comes cut from `TextStore.read`: written back, it would lose its end.
MAX_BYTES: Final = 1024 * 1024
_INSTANT = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"


def _exists(value: str) -> str:
    datetime.fromisoformat(value)
    return value


Instant = Annotated[str, Field(pattern=_INSTANT), AfterValidator(_exists)]
Text = Annotated[str, Field(min_length=1)]
# Another system may have kept a count with decimals.
Figure = Annotated[int | float, Field(ge=0, allow_inf_nan=False)]


class MeasurementModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    # Null in what was brought from the old system, which did not keep it.
    publication_id: Text | None
    # Null in what was brought and falls outside the windows.
    window_day: Literal[2, 7, 28] | None
    age_days: int = Field(ge=0)
    fetched_at: Instant
    views: Figure | None
    reach: Figure | None
    likes: Figure | None
    comments: Figure | None
    shares: Figure | None
    saves: Figure | None
    avg_watch_s: Figure | None
    retention_pct: Figure | None
    followers: Figure | None
    # Why each null is null, by the name of its field.
    missing: dict[str, Text]
    source: Text

    @model_validator(mode="after")
    def every_gap_is_explained(self) -> "MeasurementModel":
        given = self.model_dump(exclude={"missing"})
        if {name for name, value in given.items() if value is None} != set(self.missing):
            raise ValueError("`missing` no es la lista de los datos que faltan")
        return self


def measurement_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **MeasurementModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("metric-snapshot.schema.json", text.encode("utf-8"))


class JsonLines:
    """The `MeasurementCodec` of the application."""

    def lines(self, path: str, content: bytes | None) -> list[dict[str, Any]]:
        found = []
        if content is not None and len(content) > MAX_BYTES:
            raise _unreadable(path, f"ocupa más de {MAX_BYTES} bytes")
        try:
            for line in (content or b"").decode("utf-8").split("\n"):
                if line.strip():
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("not an object")
                    found.append(row)
        except (ValueError, RecursionError):
            raise _unreadable(path, "tiene una línea rota") from None
        return found

    def appended(self, content: bytes | None, line: Mapping[str, Any]) -> bytes:
        MeasurementModel.model_validate(dict(line))
        before = content or b""
        if before and not before.endswith(b"\n"):
            before += b"\n"
        after = before + (json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8")
        if len(after) > MAX_BYTES:
            # Nobody could read it from then on.
            raise _unreadable("metrics", f"no caben más en {MAX_BYTES} bytes")
        return after


def _unreadable(path: str, reason: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"No se pueden leer las mediciones «{path}»: {reason}; no se le añade nada.",
        "Corrígelo a mano; mcc no lo ha cambiado.",
        details={"path": path},
    )
