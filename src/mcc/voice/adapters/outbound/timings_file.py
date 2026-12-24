"""`timings.json`: its schema and its bytes, the same for the same voice."""

import json
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mcc.shared.api import MANIFEST_INVALID, CommandError, SchemaDocument
from mcc.voice.domain.script import PHRASE_SPLIT
from mcc.voice.domain.timings import Phrase, Timings

SCHEMA_NAME: Final = "timings.schema.json"


class PhraseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    index: int = Field(ge=0)
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    text: str = Field(min_length=1)
    paragraph: int = Field(ge=0)
    word_offsets_s: list[float] = Field(min_length=1)


class TimingsModel(BaseModel):
    """`voice/timings.json` of a video."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Literal[1]
    phrase_split: Literal["v1"]
    duration_s: float = Field(ge=0)
    phrases: list[PhraseModel] = Field(min_length=1)


def timings_bytes(timings: Timings) -> bytes:
    model = TimingsModel.model_validate(
        {
            "schema_version": 1,
            "phrase_split": PHRASE_SPLIT,
            "duration_s": timings.duration_s,
            "phrases": [
                {
                    "index": phrase.index,
                    "start_s": phrase.start_s,
                    "end_s": phrase.end_s,
                    "text": phrase.text,
                    "paragraph": phrase.paragraph,
                    "word_offsets_s": list(phrase.word_offsets_s),
                }
                for phrase in timings.phrases
            ],
        }
    )
    text = json.dumps(model.model_dump(), ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def read_timings(path: str, content: bytes) -> Timings:
    try:
        model = TimingsModel.model_validate_json(content)
    except ValidationError:
        raise CommandError(
            MANIFEST_INVALID,
            f"Los tiempos guardados «{path}» no son válidos.",
            "Rehaz la voz con `mcc voice take --execute`; lo pagado está en la caché.",
            details={"path": path},
        ) from None
    return Timings(
        model.duration_s,
        tuple(
            Phrase(
                phrase.index,
                phrase.start_s,
                phrase.end_s,
                phrase.text,
                phrase.paragraph,
                tuple(phrase.word_offsets_s),
            )
            for phrase in model.phrases
        ),
    )


def timings_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **TimingsModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))
