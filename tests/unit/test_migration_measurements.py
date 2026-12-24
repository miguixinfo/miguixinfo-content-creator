"""E03-REQ-07.3, 07.5 and 08.1: the lines that the importer writes from a card."""

import json
import random
from datetime import date
from typing import Any

import pytest

from mcc.brain.domain.compare import Measurement, Sample, compare, day_seven, measurement
from mcc.migration.domain import legacy
from tests.support.legacy import card
from tests.support.legacy_compare import comparar
from tests.unit.test_brain_compare import NOW, random_cards

TODAY = date(2026, 6, 15)


def lines_of(data: dict[str, Any], today: date = TODAY) -> legacy.Measurements:
    return legacy.measurements(legacy.card("2026-03-01-un-faro.json", data), today)


def test_parity_holds_through_the_import() -> None:
    chance = random.Random(34)
    for _ in range(600):
        cards = random_cards(chance)
        field, theirs = chance.choice([("format", "formato"), ("hook", "gancho")])
        metric, metrica = chance.choice([("views", "vistas"), ("likes", "me_gusta")])
        found = []
        for number, data in enumerate(cards):
            parsed = legacy.card(f"2026-03-01-v{number}.json", data)
            lines = [json.loads(json.dumps(r)) for r in legacy.measurements(parsed, TODAY).rows]
            usable = [measurement(r, metric, NOW) for r in lines]
            value = day_seven([m for m in usable if isinstance(m, Measurement)])
            option = getattr(parsed, "format" if field == "format" else "hook")
            found.append(
                Sample(
                    f"v{number}",
                    "instagram",
                    parsed.length_class,
                    option or "(sin anotar)",
                    value,
                )
            )
        groups = {g["length_class"]: g for g in compare(found, "faros")}
        for length_class in ("short", "largo"):
            expected, unmeasured = comparar(cards, theirs, metrica, "instagram", length_class)
            group = groups.get(length_class, {"options": [], "unmeasured": 0})
            keys = ("value", "median", "count", "min", "max")
            assert [tuple(r[k] for k in keys) for r in group["options"]] == expected
            assert group["unmeasured"] == unmeasured


def test_the_imported_line_has_the_fields_of_the_contract() -> None:
    data = card("Un faro", mediciones=[{"dia": 8, "vistas": 5, "alcance": "mucho"}])

    (line,) = lines_of(data).rows

    assert line["fetched_at"] == "2026-03-11T00:00:00+01:00"
    assert (line["age_days"], line["window_day"], line["views"]) == (8, 7, 5)
    assert (line["reach"], line["missing"]["reach"]) == (None, "invalid_value")
    assert (line["likes"], line["missing"]["likes"]) == (None, "not_in_source")
    assert line["source"] == "cerebro/videos/2026-03-01-un-faro.json"


@pytest.mark.parametrize(
    ("age", "window"), [(1, None), (2, 2), (5, 2), (6, None), (7, 7), (10, 7), (11, None), (31, 28)]
)
def test_the_window_of_an_imported_age(age: int, window: int | None) -> None:
    data = card("Un faro", mediciones=[{"dia": age}])

    (line,) = lines_of(data).rows

    assert line["window_day"] == window


@pytest.mark.parametrize(
    ("changes", "item", "reason"),
    [
        ({"publicado": None}, {"dia": 7}, "no_publication_date"),
        ({"publicado": "ayer"}, {"dia": 7}, "no_publication_date"),
        ({}, {"vistas": 3}, "no_age"),
        ({}, {"dia": -1}, "invalid_age"),
        ({}, {"dia": True}, "invalid_age"),
        ({}, {"dia": 7.5}, "invalid_age"),
        ({}, {"dia": 10**12}, "future_date"),
    ],
)
def test_without_a_date_there_is_no_line(
    changes: dict[str, Any], item: dict[str, Any], reason: str
) -> None:
    found = lines_of(card("Un faro", mediciones=[item], **changes))

    assert (found.rows, found.excluded) == ([], [{"index": 0, "reason": reason}])


def test_a_line_dated_today_is_taken_and_one_of_tomorrow_is_not() -> None:
    data = card("Un faro", mediciones=[{"dia": 2}, {"dia": 3}])

    found = lines_of(data, today=date(2026, 3, 5))

    assert [row["age_days"] for row in found.rows] == [2]
    assert found.excluded == [{"index": 1, "reason": "future_date"}]


@pytest.mark.parametrize("value", ["5", True, -1, float("nan"), float("inf"), 10**13, [1]])
def test_what_is_no_sensible_number_is_null_with_its_reason(value: object) -> None:
    (line,) = lines_of(card("Un faro", mediciones=[{"dia": 7, "vistas": value}])).rows

    assert (line["views"], line["missing"]["views"]) == (None, "invalid_value")
