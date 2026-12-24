"""The ledger on the files of a project: `spend/<yyyymm>-<host_id>.jsonl`, one per machine."""

import json
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mcc.integrations.application.ports import Cap, Ledger
from mcc.integrations.domain import spend
from mcc.integrations.domain.spend import Entry, Kind, Located, Problem
from mcc.shared.api import SchemaDocument
from mcc.workspace.api import LineFile, ProjectTurn, project_turn

SPEND = "spend"
SCHEMA_NAME = "spend-entry.schema.json"
# Anything else in the folder, such as a conflict copy, might hold spend that is not counted.
_NAME = re.compile(r"[0-9]{6}-[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.jsonl")
_ID = r"_[0-9A-HJKMNP-TV-Z]{26}$"


class SpendEntryModel(BaseModel):
    """One line of `spend/<yyyymm>-<host_id>.jsonl`."""

    # An unknown field might change what the line means.
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    entry_id: str = Field(pattern="^spn" + _ID)
    at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")
    host_id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    kind: Literal["quoted", "approved", "reserved", "used", "settled", "released"]
    amount: float = Field(ge=0, le=spend.MAX_AMOUNT, allow_inf_nan=False)
    quote_id: str | None = Field(pattern="^quo" + _ID)
    subject_id: str | None
    request_id: str | None
    reservation_id: str | None = Field(pattern="^spn" + _ID)
    assumed: bool
    actor: Literal["agent", "owner", "schedule", "migration"] | None
    authorized_by: Literal["owner"] | None
    source: str | None

    @model_validator(mode="after")
    def has_what_its_kind_needs(self) -> Self:
        closes = self.kind in ("settled", "released")
        if (closes or self.kind == "used") is (self.reservation_id is None):
            raise ValueError("solo un uso o un cierre lleva `reservation_id`, y lo necesita")
        if not closes and self.amount <= 0:
            raise ValueError("la cantidad debe ser mayor que cero")
        if self.kind in ("quoted", "approved") and self.quote_id is None:
            raise ValueError("falta `quote_id`")
        if self.kind == "reserved" and not (self.request_id and self.subject_id):
            raise ValueError("falta `request_id` o `subject_id`")
        if self.kind == "approved" and not (self.actor and self.authorized_by and self.source):
            raise ValueError("falta quién aprueba o su origen")
        return self


def _line(entry: Entry) -> bytes:
    model = SpendEntryModel(
        schema_version=1,
        entry_id=entry.entry_id,
        at=entry.at.astimezone(UTC).isoformat(timespec="seconds"),
        host_id=entry.host_id,
        provider=entry.provider,
        unit=entry.unit,
        kind=entry.kind.value,
        amount=float(entry.amount),
        quote_id=entry.quote_id,
        subject_id=entry.subject_id,
        request_id=entry.request_id,
        reservation_id=entry.reservation_id,
        assumed=entry.assumed,
        actor=entry.actor,  # type: ignore[arg-type]
        authorized_by=entry.authorized_by,  # type: ignore[arg-type]
        source=entry.source,
    )
    document = model.model_dump() | {"amount": spend.plain(entry.amount)}
    return (json.dumps(document, ensure_ascii=False) + "\n").encode("utf-8")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document = dict(pairs)
    if len(document) != len(pairs):
        raise ValueError("duplicate key")
    return document


def _entry(raw: bytes) -> Entry:
    """Raises `ValueError` (or what `json` raises) for anything but a whole, valid line."""
    document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    model = SpendEntryModel.model_validate(document)
    amount = spend.as_amount(document["amount"])
    assert amount is not None  # the model bounds it
    return Entry(
        model.entry_id,
        datetime.fromisoformat(model.at),
        model.host_id,
        model.provider,
        model.unit,
        Kind(model.kind),
        amount,
        model.quote_id,
        model.subject_id,
        model.request_id,
        model.reservation_id,
        model.assumed,
        model.actor,
        model.authorized_by,
        model.source,
    )


def parse(files: list[LineFile]) -> tuple[list[Located], list[Problem]]:
    located: list[Located] = []
    problems: list[Problem] = []
    for file in files:
        if _NAME.fullmatch(file.name) is None:
            problems.append(Problem(file.path, None, "no es un archivo del libro"))
            continue
        if file.content is None:
            problems.append(Problem(file.path, None, "no se puede leer"))
            continue
        for number, raw in enumerate(file.content.split(b"\n"), start=1):
            if not raw.strip():
                continue
            try:
                located.append(Located(file.path, number, _entry(raw)))
            except (ValueError, ValidationError, RecursionError):
                problems.append(Problem(file.path, number, "línea ilegible o no válida"))
    return located, problems


class TurnLedger:
    def __init__(self, turn: ProjectTurn) -> None:
        self._turn = turn
        self.host_id = turn.host_id
        self.archived = turn.archived
        self.budgets: Mapping[tuple[str, str], Cap] = {
            key: Cap(Decimal(str(limit.daily)), Decimal(str(limit.monthly)))
            for key, limit in turn.budgets.items()
        }

    def blocked(self) -> str | None:
        reason = self._turn.blocked()
        return None if reason is None else reason.value

    def read(self) -> tuple[list[Located], list[Problem]]:
        return parse(self._turn.files())

    def append(self, entry: Entry) -> None:
        month = entry.at.astimezone(spend.MADRID).strftime("%Y%m")
        self._turn.append(month, _line(entry))


@contextmanager
def project_ledger(project_id: str, writes: bool) -> Iterator[Ledger]:
    with project_turn(project_id, SPEND, writes=writes) as turn:
        yield TurnLedger(turn)


def spend_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **SpendEntryModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))
