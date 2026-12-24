"""`voice/review.json`: its schema, its bytes and how it is read back."""

import json
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mcc.shared.api import MANIFEST_INVALID, CommandError, SchemaDocument
from mcc.voice.domain.review import MAX_TAKES, Finding, Review

SCHEMA_NAME: Final = "take-review.schema.json"


class FindingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    phrase: int = Field(ge=0)
    text: str = Field(min_length=1)
    kind: Literal["mismatch", "slow_word"]
    at_s: float = Field(ge=0)
    heard: list[str] = Field(min_length=1)
    word: str | None


class TakeReviewModel(BaseModel):
    """`voice/review.json` of a video."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Literal[1]
    take: int = Field(ge=1, le=MAX_TAKES)
    seed: int | None = Field(ge=0, le=2**32 - 1)
    verdict: Literal["clean", "review"]
    findings: list[FindingModel]
    reviewer: str = Field(min_length=1)
    model_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def review_bytes(review: Review) -> bytes:
    model = TakeReviewModel.model_validate(
        {
            "schema_version": 1,
            "take": review.take,
            "seed": review.seed,
            "verdict": review.verdict,
            "findings": [
                {
                    "phrase": finding.phrase,
                    "text": finding.text,
                    "kind": finding.kind,
                    "at_s": finding.at_s,
                    "heard": list(finding.heard),
                    "word": finding.word,
                }
                for finding in review.findings
            ],
            "reviewer": review.reviewer,
            "model_sha256": review.model_sha256,
        }
    )
    text = json.dumps(model.model_dump(), ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def read_review(path: str, content: bytes) -> Review:
    try:
        model = TakeReviewModel.model_validate_json(content)
    except ValidationError:
        # The validation error would repeat what was heard.
        raise CommandError(
            MANIFEST_INVALID,
            f"La revisión guardada «{path}» no es válida.",
            "Apártala a mano y repite la orden.",
            details={"path": path},
        ) from None
    findings = tuple(
        Finding(
            found.phrase,
            found.text,
            found.kind,
            found.at_s,
            tuple(found.heard),
            found.word,
        )
        for found in model.findings
    )
    return Review(model.take, model.seed, findings, model.reviewer, model.model_sha256)


def review_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **TakeReviewModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))
