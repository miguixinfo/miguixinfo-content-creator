"""The lines of `metrics/<account_id>.jsonl` and their schema (story 5.6)."""

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from pydantic import ValidationError

from mcc.metrics.adapters.outbound.measurement_file import JsonLines, MeasurementModel
from tests.support.legacy import card
from tests.unit.test_migration_measurements import lines_of

SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "metric-snapshot.schema.json"
LINE: dict[str, Any] = {
    "publication_id": "pub_1",
    "window_day": 2,
    "age_days": 2,
    "fetched_at": "2027-01-15T11:00:00+00:00",
    "views": 0,
    "reach": 1,
    "likes": 1,
    "comments": 0,
    "shares": 0,
    "saves": 0,
    "avg_watch_s": 2.4,
    "retention_pct": 8.5,
    "followers": None,
    "missing": {"followers": "not_returned"},
    "source": "instagram",
}


@pytest.mark.parametrize("age", [2, 15])
def test_an_imported_line_meets_the_contract(age: int) -> None:
    data = card("Un faro", mediciones=[{"dia": age, "vistas": 5, "retencion_pct": 40.5}])
    (line,) = lines_of(data).rows

    MeasurementModel.model_validate(line)
    jsonschema.validate(line, json.loads(SCHEMA.read_text()))


@pytest.mark.parametrize(
    "wrong",
    [
        {"views": None},
        {"missing": {}},
        {"missing": {"followers": "not_returned", "views": "x"}},
        {"window_day": 3},
        {"views": -1},
        {"source": ""},
        {"fetched_at": "2027-01-15"},
        {"extra": 1},
    ],
)
def test_a_line_that_does_not_meet_it_is_not_written(wrong: dict[str, Any]) -> None:
    JsonLines().appended(None, LINE)
    with pytest.raises(ValidationError):
        JsonLines().appended(None, LINE | wrong)
