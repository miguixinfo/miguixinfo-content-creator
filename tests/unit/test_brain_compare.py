"""E03-REQ-07.1, 08.1, 09 and 09.1: the arithmetic of `brain compare`."""

import random
from datetime import UTC, datetime
from typing import Any

import pytest

from mcc.brain.domain.compare import Measurement, Sample, compare, day_seven, measurement
from tests.support.legacy import card
from tests.support.legacy_compare import comparar

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)


def row(**changes: Any) -> dict[str, Any]:
    return {
        "source": "inventada",
        "fetched_at": "2026-03-10T00:00:00+01:00",
        "age_days": 7,
        "views": 100,
    } | changes


@pytest.mark.parametrize(
    ("ages", "chosen"),
    [
        ((4, 5, 6, 8, 10, 11), 6),
        ((8, 6), 8),
        ((4, 11), None),
        ((5,), 5),
        ((10,), 10),
        ((10, 5, 7), 7),
    ],
)
def test_the_measurement_nearest_to_day_seven(ages: tuple[int, ...], chosen: int | None) -> None:
    assert day_seven([Measurement(age, age) for age in ages]) == chosen


def test_a_measurement_without_the_metric_is_passed_over() -> None:
    assert day_seven([Measurement(7, None), Measurement(9, 3)]) == 3


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"source": None}, "missing_source"),
        ({"source": "  "}, "missing_source"),
        ({"fetched_at": None}, "missing_date"),
        ({"fetched_at": "2026-03-10"}, "invalid_date"),
        ({"fetched_at": "2026-99-10T00:00:00Z"}, "invalid_date"),
        ({"fetched_at": "2027-01-01T00:00:00Z"}, "invalid_date"),
        ({"age_days": None}, "invalid_age"),
        ({"age_days": -1}, "invalid_age"),
        ({"views": "100"}, "invalid_value"),
        ({"views": True}, "invalid_value"),
        ({"views": -1}, "invalid_value"),
        ({"views": float("nan")}, "invalid_value"),
        ({"views": float("inf")}, "invalid_value"),
        ({"views": 10**400}, "invalid_value"),
    ],
)
def test_what_is_no_fact_is_left_out(changes: dict[str, Any], reason: str) -> None:
    assert measurement(row(**changes), "views", NOW) == reason


def test_a_zero_is_a_value_and_a_null_is_none() -> None:
    assert measurement(row(views=0), "views", NOW) == Measurement(7, 0)
    assert measurement(row(views=None), "views", NOW) == Measurement(7, None)
    assert measurement([1], "views", NOW) == "unreadable_line"


def samples(option: str, values: list[float], start: int = 0) -> list[Sample]:
    return [
        Sample(f"{option}{n}", "instagram", "short", option, v) for n, v in enumerate(values, start)
    ]


@pytest.mark.parametrize(
    ("sizes", "result"),
    [
        ((5, 5), "suficiente"),
        ((5, 4), "insuficiente"),
        ((4, 5), "insuficiente"),
        ((9,), "insuficiente"),
        ((6, 5, 4), "insuficiente"),
    ],
)
def test_five_videos_per_option_and_two_options(sizes: tuple[int, ...], result: str) -> None:
    found = [s for number, size in enumerate(sizes) for s in samples(str(number), [1] * size)]

    (group,) = compare(found, "faros")

    assert group["result"] == result
    assert [row["insufficient"] for row in group["options"]] == [size < 5 for size in sizes]
    assert not {"winner", "best"} & set(group)


def test_the_median_of_an_even_number_is_the_mean_of_the_two_middle_ones() -> None:
    (group,) = compare(samples("a", [1, 2, 7, 100]), "faros")

    assert (group["options"][0]["median"], group["options"][0]["min"]) == (4.5, 1)


def random_cards(chance: random.Random) -> list[dict[str, Any]]:
    cards = []
    for number in range(chance.randint(0, 40)):
        measured = []
        for _ in range(chance.randint(0, 5)):
            item: dict[str, Any] = {"dia": chance.randint(0, 14)}
            for name in ("vistas", "me_gusta"):
                value = chance.choice([None, 0, 1, 2, 3, 3, chance.randint(0, 9999), 2.5])
                if value is not None or chance.random() < 0.5:
                    item[name] = value
            measured.append(item)
        cards.append(
            card(
                f"v{number}",
                formato=chance.choice(["a", "b", "c", ""]),
                gancho=chance.choice(["x", "y"]),
                tipo=chance.choice(["short", "largo"]),
                mediciones=measured,
            )
        )
    return cards


def test_parity_with_the_legacy_over_many_random_datasets() -> None:
    chance = random.Random(34)
    for _ in range(600):
        cards = random_cards(chance)
        _field, theirs = chance.choice([("format", "formato"), ("hook", "gancho")])
        metric, metrica = chance.choice([("views", "vistas"), ("likes", "me_gusta")])
        found = []
        for number, data in enumerate(cards):
            lines = [
                row(age_days=m["dia"], views=m.get("vistas"), likes=m.get("me_gusta"))
                for m in data["mediciones"]
            ]
            usable = [measurement(line, metric, NOW) for line in lines]
            value = day_seven([m for m in usable if isinstance(m, Measurement)])
            option = data[theirs] or "(sin anotar)"
            found.append(Sample(f"v{number}", "instagram", data["tipo"], option, value))
        groups = {g["length_class"]: g for g in compare(found, "faros")}
        for length_class in ("short", "largo"):
            expected, unmeasured = comparar(cards, theirs, metrica, "instagram", length_class)
            group = groups.get(length_class, {"options": [], "unmeasured": 0})
            keys = ("value", "median", "count", "min", "max")
            assert [tuple(r[k] for k in keys) for r in group["options"]] == expected
            assert group["unmeasured"] == unmeasured
