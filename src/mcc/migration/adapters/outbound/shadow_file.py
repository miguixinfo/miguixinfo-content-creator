"""`shadow/<yyyymm>-<host_id>.jsonl` of a project: the model of a line, and its schema."""

import json
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from mcc.migration.application.shadow_report import ShadowPages
from mcc.shared.api import MANIFEST_INVALID, CommandError, SchemaDocument, looks_secret
from mcc.workspace.api import project_turn

GROUP = "shadow"
HIDDEN = "[oculto]"
# Anything else in the folder, such as a conflict copy, would count a rehearsal twice.
_NAME = re.compile(r"[0-9]{6}-[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.jsonl")


def _aware(value: str) -> str:
    if datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("sin desfase horario")
    return value


def _day(value: str) -> str:
    date.fromisoformat(value)
    return value


Instant = Annotated[str, AfterValidator(_aware)]
Day = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_day)]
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
    day: Day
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


class ExplanationModel(_Model):
    """Why a difference is fine. It never replaces the difference (E05-REQ-03.3)."""

    schema_version: Literal[1]
    type: Literal["explanation"]
    account_id: Text
    day: Day
    difference_id: str = Field(pattern=r"^dif_[0-9a-f]{16}$")
    reason: Text
    actor: Literal["agent", "owner", "schedule", "migration"]
    explained_at: Instant


_LINE: TypeAdapter[DecisionModel | ExplanationModel] = TypeAdapter(
    Annotated[DecisionModel | ExplanationModel, Field(discriminator="type")]
)


def shadow_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **_LINE.json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("shadow-entry.schema.json", text.encode("utf-8"))


def clean(line: dict[str, Any]) -> dict[str, Any]:
    """Without what looks like a key, such as a long path of this machine: with one, the file
    would stop travelling to the cloud."""

    def shown(value: str) -> str:
        return HIDDEN if looks_secret(value) else value

    if line["type"] != "decision":
        return line
    return line | {
        "impediments": [i | {"detail": shown(i["detail"])} for i in line["impediments"]],
        "left_out": [e | {"source": shown(e["source"])} for e in line["left_out"]],
    }


def _invalid(name: str, number: int | None) -> CommandError:
    where = f"shadow/{name}" if number is None else f"shadow/{name}, línea {number}"
    return CommandError(
        MANIFEST_INVALID,
        f"No se puede leer {where}.",
        "Mira ese archivo: sin él, el informe daría por bueno un día que quizá no lo es.",
        details={"file": f"shadow/{name}", "line": number},
    )


class ShadowLines:
    """The `ShadowBook` and the `ShadowReader` of the application."""

    def read(self, project_id: str) -> ShadowPages:
        lines, strange = [], []
        with project_turn(project_id, GROUP, writes=False) as turn:
            files = turn.files()
        for file in files:
            if _NAME.fullmatch(file.name) is None:
                strange.append(HIDDEN if looks_secret(file.name) else file.name)
                continue
            if file.content is None:
                raise _invalid(file.name, None)
            for number, raw in enumerate(file.content.split(b"\n"), start=1):
                if not raw.strip():
                    continue
                try:
                    line = json.loads(raw.decode("utf-8"))
                    _LINE.validate_python(line)
                except (ValueError, ValidationError, RecursionError) as error:
                    raise _invalid(file.name, number) from error
                lines.append(line)
        return ShadowPages(lines, strange)

    def append(self, project_id: str, moment: datetime, line: dict[str, Any]) -> dict[str, Any]:
        line = clean(line)
        _LINE.validate_python(line)
        content = json.dumps(line, ensure_ascii=False) + "\n"
        with project_turn(project_id, GROUP, writes=True) as turn:
            turn.append(moment.strftime("%Y%m"), content.encode("utf-8"))
        return line
