"""`shadow/<yyyymm>-<host_id>.jsonl` of a project: the model of a line, and its schema."""

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from mcc.shared.api import SchemaDocument, looks_secret
from mcc.workspace.api import project_turn

GROUP = "shadow"
HIDDEN = "[oculto]"


def _aware(value: str) -> str:
    if datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("sin desfase horario")
    return value


Instant = Annotated[str, AfterValidator(_aware)]
Text = Annotated[str, Field(min_length=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ShadowPublication(_Model):
    kind: Literal["queue", "reserve"]
    project_id: Text
    publication_id: Text
    video_id: Text
    scheduled_at: Instant | None
    caption: str | None
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")


class ShadowImpediment(_Model):
    code: Text
    detail: str


class ShadowLeftOut(_Model):
    # In the old folder.
    source: str
    publication_id: Text | None
    reasons: list[Text]


class DecisionModel(_Model):
    schema_version: Literal[1]
    type: Literal["decision"]
    account_id: Text
    # Of the account, in its zone.
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    # The time of the routine that was rehearsed, and when it was.
    at: Instant
    decided_at: Instant
    late: bool
    imported: bool
    # Why the import was not whole.
    problem: Text | None
    publishes: bool
    publication: ShadowPublication | None
    impediments: list[ShadowImpediment]
    # What was left aside because it is a rehearsal.
    ignored: list[Text]
    # What the old system may publish and here is not in the queue.
    left_out: list[ShadowLeftOut]


def shadow_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **DecisionModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("shadow-entry.schema.json", text.encode("utf-8"))


def clean(line: dict[str, Any]) -> dict[str, Any]:
    """Without what looks like a key, such as a long path of this machine: with one, the file
    would stop travelling to the cloud."""

    def shown(value: str) -> str:
        return HIDDEN if looks_secret(value) else value

    return line | {
        "impediments": [i | {"detail": shown(i["detail"])} for i in line["impediments"]],
        "left_out": [e | {"source": shown(e["source"])} for e in line["left_out"]],
    }


class ShadowLines:
    """The `ShadowBook` of the application."""

    def append(self, project_id: str, moment: datetime, line: dict[str, Any]) -> dict[str, Any]:
        line = clean(line)
        DecisionModel.model_validate(line)
        content = json.dumps(line, ensure_ascii=False) + "\n"
        with project_turn(project_id, GROUP, writes=True) as turn:
            turn.append(moment.strftime("%Y%m"), content.encode("utf-8"))
        return line
