"""A card as a file: a YAML header between two `---` lines and Markdown after it.

`CardModel` is the source of `schemas/knowledge-card.schema.json` (AD-8).
"""

import json
import re
from collections.abc import Mapping
from typing import Annotated, Any, Final, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
)

from mcc.brain.application.cards import BadCard, Parsed
from mcc.brain.domain.cards import STATES
from mcc.brain.domain.compare import MAX_VALUE
from mcc.shared.api import SchemaDocument, looks_secret
from mcc.workspace.api import DuplicateKey, read_yaml, write_yaml

# A card is a few pages of text; this bounds what a hostile one can cost.
MAX_BYTES: Final = 256 * 1024
_MARK: Final = "---"
_FIELD: Final = re.compile(r"[a-z_]{1,32}")
_STATUSES: Final[list[JsonValue]] = [*sorted({s for states in STATES.values() for s in states})]


def _one_line(value: str) -> str:
    if not value.strip() or not value.isprintable():
        raise ValueError("debe ser una línea de texto")
    return value


Name = Annotated[str, Field(max_length=120), AfterValidator(_one_line)]
Summary = Annotated[str, Field(max_length=300), AfterValidator(_one_line)]


def _integer(value: object) -> object:
    # `true` and `1.0` equal 1 and would pass for it.
    if type(value) is not int:
        raise ValueError("debe ser un número entero")
    return value


class _Strict(BaseModel):
    # A misspelt field would be ignored in silence.
    model_config = ConfigDict(extra="forbid", strict=True)


class ScopeModel(_Strict):
    project_id: str
    platform: str | None = None
    niche: str | None = None


class LegacyModel(_Strict):
    """Where an imported card comes from: tells apart a source that has changed."""

    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


_Grade = Literal["hipotesis", "indicio", "probado", "descartado"]


class SideModel(_Strict):
    """What one option measured."""

    value: Summary
    median: float = Field(ge=0, le=MAX_VALUE, allow_inf_nan=False)
    count: int = Field(ge=1)
    videos: list[str]


class BatchModel(_Strict):
    """The videos that are not in the proof of `indicio`."""

    better: SideModel
    than: SideModel


class EvidenceModel(_Strict):
    """One change of the grade of a learning; one that goes back to `hipotesis` has no figures."""

    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    from_status: _Grade = Field(alias="from")
    to: _Grade
    actor: Literal["agent", "owner", "schedule", "migration"]
    reason: Summary | None = None
    project_id: str
    platform: str | None = None
    niche: str | None = None
    field: Literal["format", "hook"] | None = None
    metric: str | None = None
    length_class: Literal["short", "largo"] | None = None
    better: SideModel | None = None
    than: SideModel | None = None
    new: BatchModel | None = None


class CardModel(_Strict):
    """The header of a knowledge card."""

    schema_version: Annotated[Literal[1], BeforeValidator(_integer)]
    name: Name
    status: str = Field(json_schema_extra={"enum": _STATUSES})
    updated: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    summary: Summary
    expires_after_days: int | None = Field(default=None, ge=1)
    scope: ScopeModel | None = None
    legacy: LegacyModel | None = None
    evidence: list[EvidenceModel] | None = None


class CardFiles:
    def parse(self, content: bytes) -> Parsed:
        if len(content) > MAX_BYTES:
            raise BadCard(None, f"ocupa más de {MAX_BYTES} bytes")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise BadCard(None, "no es texto UTF-8") from error
        lines = text.split("\n")
        marks = (number for number, line in enumerate(lines) if line.rstrip() == _MARK)
        first, last = next(marks, None), next(marks, None)
        if first != 0 or last is None:
            raise BadCard(None, "falta la cabecera YAML entre dos líneas `---`")
        try:
            header = read_yaml("\n".join(lines[1:last]))
        except DuplicateKey as error:
            # Only what reads as the name of a field is said back.
            plain = _FIELD.fullmatch(error.key) and not looks_secret(error.key)
            field = error.key if plain else "header"
            raise BadCard(field, "la cabecera repite un campo") from error
        # PyYAML lets `KeyError` and `AttributeError` out for a value that belies its tag.
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            yaml.YAMLError,
        ) as error:
            raise BadCard(None, "la cabecera no es YAML válido") from error
        if not isinstance(header, dict):
            raise BadCard(None, "la cabecera no contiene campos")
        return Parsed(text, header, "\n".join(lines[last + 1 :]), last + 2)

    def check(self, header: Mapping[str, Any]) -> None:
        try:
            CardModel.model_validate(dict(header))
        except ValidationError as error:
            first = error.errors(include_url=False, include_input=False)[0]
            field = ".".join(str(part) for part in first["loc"])
            raise BadCard(field, first["msg"]) from error

    def render(self, header: Mapping[str, Any], body: str) -> bytes:
        return f"{_MARK}\n{write_yaml(header)}{_MARK}\n{body}".encode()


def card_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **CardModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("knowledge-card.schema.json", text.encode("utf-8"))
