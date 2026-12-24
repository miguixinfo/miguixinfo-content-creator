"""E03-REQ-10 to 10.6 and 10.9: the pure rules of the grades of a learning."""

from typing import Any

import pytest

from mcc.brain.domain.grade import (
    TARGETS,
    Shortfall,
    Side,
    broken_proof,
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


def side(name: str, count: int, median: float, first: int = 0) -> dict[str, Any]:
    videos = [f"vid_{name}_{n}" for n in range(first, first + count)]
    value = "a" if name == "better" else "b"
    return {"value": value, "median": median, "count": count, "videos": videos}


def proof(to: str, count: int = 5, best: float = 150, **more: Any) -> dict[str, Any]:
    comparison = {"from": "hipotesis", "field": "hook", "metric": "views", "length_class": "short"}
    sides = {"better": side("better", count, best), "than": side("than", count, 100)}
    return SCOPE | comparison | {"to": to} | sides | more


def probado(count: int = 10, best: float = 150, new: int = 5, new_best: float = 150) -> Any:
    batch = {
        "better": side("better", new, new_best, count - new),
        "than": side("than", new, 100, count - new),
    }
    return proof("probado", count, best, new=batch) | {"from": "indicio"}


def proven(**more: Any) -> list[dict[str, Any]]:
    return [proof("indicio"), probado(**more)]


@pytest.mark.parametrize(
    ("declared", "evidence"),
    [("indicio", [proof("indicio")]), ("probado", proven()), ("descartado", [])],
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
        ("probado", proven(count=9)),
        ("probado", proven(best=149)),
        ("probado", proven(new=4)),
        ("probado", proven(new_best=149)),
        ("probado", [proof("indicio"), proof("probado", 10) | {"from": "indicio"}]),
    ],
)
def test_a_grade_without_its_proof_is_a_hypothesis(declared: str, evidence: list[Any]) -> None:
    assert effective_status(declared, SCOPE, evidence) == "hipotesis"


@pytest.mark.parametrize("change", [{"count": 6}, {"videos": ["vid_a"] * 5}])
def test_the_count_of_a_proof_is_that_of_its_videos(change: dict[str, Any]) -> None:
    entry = proof("indicio")
    entry["better"] |= change

    assert effective_status("indicio", SCOPE, [entry]) == "hipotesis"


def test_the_valid_chains_count() -> None:
    discarded = proof("descartado", best=100) | {"from": "indicio"}

    assert effective_status("probado", SCOPE, proven()) == "probado"
    assert effective_status("descartado", SCOPE, [proof("indicio"), discarded]) == "descartado"


def without(entry: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in entry.items() if k != key}


def changed(entry: dict[str, Any], name: str, **more: Any) -> dict[str, Any]:
    return entry | {name: entry[name] | more}


@pytest.mark.parametrize("key", ["from", "field", "metric", "length_class", "better", "than"])
def test_an_incomplete_proof_does_not_count(key: str) -> None:
    entry = without(proof("indicio"), key)

    assert effective_status("indicio", SCOPE, [entry]) == "hipotesis"
    broken = broken_proof([entry])
    assert broken is not None
    assert broken == (0, key)


BEFORE = proof("indicio")
TOTAL_PROOF = probado()


@pytest.mark.parametrize(
    ("evidence", "where"),
    [
        ([proof("indicio", metric="suerte")], (0, "metric")),
        ([proof("indicio", field="titulo")], (0, "field")),
        ([proof("indicio", length_class="mediano")], (0, "length_class")),
        ([changed(proof("indicio"), "than", value="a")], (0, "than.value")),
        ([changed(proof("indicio"), "better", value="(sin anotar)")], (0, "better.value")),
        ([changed(proof("indicio"), "than", value=" ")], (0, "than.value")),
        (
            [changed(proof("indicio"), "than", videos=BEFORE["better"]["videos"])],
            (0, "than.videos"),
        ),
        ([proof("indicio") | {"from": "probado"}], (0, "from")),
        ([proof("indicio") | {"from": "descartado"}], (0, "from")),
        ([probado()], (0, "from")),
        ([BEFORE, probado() | {"from": "hipotesis"}], (1, "from")),
        ([BEFORE, without(TOTAL_PROOF, "new")], (1, "new.better")),
        (
            [BEFORE, changed(TOTAL_PROOF, "new", better=side("better", 5, 150, 20))],
            (1, "new.better.videos"),
        ),
        (
            [BEFORE, changed(TOTAL_PROOF, "new", than=side("than", 5, 100))],
            (1, "new.than.videos"),
        ),
        ([BEFORE, probado() | {"metric": "likes"}], (1, "metric")),
        ([without(BEFORE, "field"), probado()], (0, "field")),
    ],
)
def test_an_impossible_proof_does_not_count(
    evidence: list[dict[str, Any]], where: tuple[int, str]
) -> None:
    declared = evidence[-1]["to"]

    assert broken_proof(evidence) == where
    assert effective_status(declared, SCOPE, evidence) == "hipotesis"


def test_a_discarded_claim_does_not_come_back_the_other_way_round() -> None:
    discarded = proof("descartado", best=100)
    swapped = proof("indicio")
    swapped["better"]["value"], swapped["than"]["value"] = "b", "a"
    back = SCOPE | {"from": "descartado", "to": "hipotesis"}

    assert effective_status("indicio", SCOPE, [discarded, back, swapped]) == "hipotesis"
    assert effective_status("indicio", SCOPE, [discarded, back, proof("indicio")]) == "indicio"


@pytest.mark.parametrize(
    ("best", "other", "expected"),
    [
        (3.3, 2.2, True),
        (0.15, 0.1, True),
        (3.29, 2.2, False),
        (3.31, 2.2, True),
        (0.1499999, 0.1, False),
        (0.1500001, 0.1, True),
    ],
)
def test_the_threshold_is_exact_with_decimals(best: float, other: float, expected: bool) -> None:
    pairs = pair(5, 5, best, other)

    assert has_advantage(best, other) is expected
    assert (shortfall("indicio", pairs) is None) is expected
    assert (shortfall("descartado", pairs) is None) is not expected
