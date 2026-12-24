"""E03-REQ-10 to 10.6 and 10.9: the pure rules of the grades of a learning."""

from typing import Any

import pytest

from mcc.brain.domain.grade import (
    TARGETS,
    Shortfall,
    Side,
    effective_status,
    has_advantage,
    shortfall,
)


def pair(better: int, than: int, best: float = 150, other: float = 100) -> tuple[Side, Side]:
    return Side(better, best), Side(than, other)


@pytest.mark.parametrize(
    ("best", "other", "expected"),
    [
        (150, 100, True),
        (149, 100, False),
        (100, 150, False),
        (1, 0, True),
        (0, 0, False),
    ],
)
def test_the_advantage_is_one_and_a_half_times_the_other(
    best: float, other: float, expected: bool
) -> None:
    assert has_advantage(best, other) is expected


@pytest.mark.parametrize("target", ["indicio", "descartado"])
@pytest.mark.parametrize(
    ("better", "than", "missing"), [(4, 5, (1, 0)), (5, 4, (0, 1)), (0, 0, (5, 5))]
)
def test_five_videos_per_option(
    target: str, better: int, than: int, missing: tuple[int, int]
) -> None:
    best = 150 if target == "indicio" else 100

    found = shortfall(target, pair(better, than, best))

    assert found == Shortfall("too_few_videos", missing)


@pytest.mark.parametrize(("best", "expected"), [(150, None), (149, Shortfall("no_advantage"))])
def test_indicio_takes_one_and_a_half_and_not_less(best: int, expected: Shortfall | None) -> None:
    assert shortfall("indicio", pair(5, 5, best)) == expected


@pytest.mark.parametrize(
    ("best", "expected"),
    [
        (100, None),
        (149, None),
        (150, Shortfall("advantage_holds")),
        (200, Shortfall("advantage_holds")),
    ],
)
def test_descartado_takes_less_than_one_and_a_half(best: int, expected: Shortfall | None) -> None:
    assert shortfall("descartado", pair(5, 5, best)) == expected


@pytest.mark.parametrize(
    ("total", "new", "expected"),
    [
        (pair(10, 10), pair(5, 5), None),
        (pair(9, 10), pair(5, 5), Shortfall("too_few_videos", (1, 0))),
        (pair(10, 9), pair(5, 5), Shortfall("too_few_videos", (0, 1))),
        (pair(10, 10), pair(4, 5), Shortfall("too_few_videos", (1, 0))),
        (pair(20, 20), pair(5, 4), Shortfall("too_few_videos", (0, 1))),
        (pair(7, 10), pair(4, 5), Shortfall("too_few_videos", (3, 0))),
        (pair(10, 10), pair(5, 5, 149), Shortfall("no_advantage")),
        (pair(10, 10, 149), pair(5, 5), Shortfall("no_advantage")),
    ],
)
def test_probado_takes_a_new_batch_and_ten_in_total(
    total: tuple[Side, Side], new: tuple[Side, Side], expected: Shortfall | None
) -> None:
    assert shortfall("probado", total, new) == expected


def test_the_table_of_targets() -> None:
    assert TARGETS == {
        "hipotesis": ("indicio", "descartado"),
        "indicio": ("probado", "descartado", "hipotesis"),
        "probado": ("descartado", "hipotesis"),
        "descartado": ("hipotesis",),
    }


SCOPE = {"project_id": "viajes", "platform": "instagram", "niche": "faros"}


def side(count: int, median: float) -> dict[str, Any]:
    videos = [f"vid_{median}_{n}" for n in range(count)]
    return {"value": "x", "median": median, "count": count, "videos": videos}


def proof(to: str, count: int = 5, best: float = 150, **more: Any) -> dict[str, Any]:
    return SCOPE | {"to": to, "better": side(count, best), "than": side(count, 100)} | more


def probado(count: int = 10, best: float = 150, new: int = 5, new_best: float = 150) -> Any:
    batch = {"better": side(new, new_best), "than": side(new, 100)}
    return proof("probado", count, best, new=batch)


@pytest.mark.parametrize(
    ("declared", "evidence"),
    [("indicio", [proof("indicio")]), ("probado", [probado()]), ("descartado", [])],
)
def test_a_grade_counts_only_as_the_last_proof_says(declared: str, evidence: list[Any]) -> None:
    if declared == "descartado":
        evidence = [proof("descartado", best=100)]
    assert effective_status(declared, SCOPE, evidence) == declared


@pytest.mark.parametrize(
    ("declared", "evidence"),
    [
        ("probado", []),
        ("probado", [proof("indicio")]),
        ("indicio", [proof("indicio"), {**SCOPE, "to": "hipotesis"}]),
        ("indicio", [proof("indicio", project_id="astro")]),
        ("indicio", [proof("indicio", platform="youtube")]),
        ("indicio", [proof("indicio", niche="puentes")]),
        ("indicio", [{**SCOPE, "to": "indicio"}]),
        ("indicio", [proof("indicio", count=4)]),
        ("indicio", [proof("indicio", best=149)]),
        ("descartado", [proof("descartado", best=150)]),
        ("descartado", [proof("descartado", count=4, best=100)]),
        ("probado", [probado(count=9)]),
        ("probado", [probado(best=149)]),
        ("probado", [probado(new=4)]),
        ("probado", [probado(new_best=149)]),
        ("probado", [proof("probado", 10)]),
    ],
)
def test_a_grade_without_its_proof_is_a_hypothesis(declared: str, evidence: list[Any]) -> None:
    assert effective_status(declared, SCOPE, evidence) == "hipotesis"


@pytest.mark.parametrize("change", [{"count": 6}, {"videos": ["vid_a"] * 5}])
def test_the_count_of_a_proof_is_that_of_its_videos(change: dict[str, Any]) -> None:
    entry = proof("indicio")
    entry["better"] |= change

    assert effective_status("indicio", SCOPE, [entry]) == "hipotesis"
