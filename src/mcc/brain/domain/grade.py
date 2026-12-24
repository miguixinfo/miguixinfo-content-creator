"""When a learning may change its grade, and when its grade counts (E03-REQ-10; AD-21).

A grade other than `hipotesis` counts only if the last proof of the card holds it: same
project, network and niche, is complete and possible, and its figures still meet the
threshold. That its videos are still there is looked at by whoever can read them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from mcc.brain.domain.compare import METRICS, MINIMUM, UNNOTED

UNTRIED: Final = "hipotesis"
INDICIO: Final = "indicio"
PROVEN: Final = "probado"
DISCARDED: Final = "descartado"
# Where each grade may go.
TARGETS: Final[Mapping[str, tuple[str, ...]]] = {
    UNTRIED: (INDICIO, DISCARDED),
    INDICIO: (PROVEN, DISCARDED, UNTRIED),
    PROVEN: (DISCARDED, UNTRIED),
    DISCARDED: (UNTRIED,),
}
# Videos per option: of one batch and, for `probado`, in total.
BATCH: Final = MINIMUM
TOTAL: Final = 10
RATIO: Final = Decimal("1.5")
# What must not change between the proof of a grade and the next one.
COMPARED: Final = ("field", "metric", "length_class")
_KNOWN: Final = (("format", "hook"), METRICS, ("short", "largo"))
_SIDES: Final = ("better", "than")
_SCOPE: Final = ("project_id", "platform", "niche")


@dataclass(frozen=True)
class Side:
    """One option of a comparison; a median of no videos is never looked at."""

    count: int
    median: float


@dataclass(frozen=True)
class Shortfall:
    """Why the threshold is not met."""

    # `too_few_videos`, `no_advantage` or `advantage_holds`.
    reason: str
    # Videos missing of the defended option and of the other.
    missing: tuple[int, int] | None = None


Pair = tuple[Side, Side]


def has_advantage(best: float, other: float) -> bool:
    """With nothing to beat, anything above zero does."""
    if other <= 0:
        return best > 0
    # As written, not as binary fractions: 3.3 is 1.5 times 2.2.
    return Decimal(str(best)) >= RATIO * Decimal(str(other))


def shortfall(target: str, total: Pair, new: Pair | None = None) -> Shortfall | None:
    """None if the figures allow `target`; `new` is the batch that `probado` asks for."""
    if target == PROVEN:
        assert new is not None
        needed = [(total, TOTAL), (new, BATCH)]
    else:
        needed = [(total, BATCH)]
    first, second = (
        max(0, *(minimum - pair[side].count for pair, minimum in needed)) for side in (0, 1)
    )
    if first or second:
        return Shortfall("too_few_videos", (first, second))
    ahead = [has_advantage(pair[0].median, pair[1].median) for pair, _ in needed]
    if target == DISCARDED:
        return Shortfall("advantage_holds") if ahead[0] else None
    return None if all(ahead) else Shortfall("no_advantage")


def effective_status(
    declared: str,
    scope: Mapping[str, str | None],
    evidence: Sequence[Mapping[str, Any]],
) -> str:
    """E03-REQ-10.9: the declared grade if the last proof holds it, or `hipotesis`."""
    if declared == UNTRIED or not evidence:
        return UNTRIED
    last = evidence[-1]
    if last["to"] != declared or any(last.get(key) != scope.get(key) for key in _SCOPE):
        return UNTRIED
    if broken_proof(evidence) is not None:
        return UNTRIED
    new = _pair(last["new"]) if declared == PROVEN else None
    return UNTRIED if shortfall(declared, _pair(last), new) else declared


def broken_proof(evidence: Sequence[Mapping[str, Any]]) -> tuple[int, str] | None:
    """The first field, by proof and name, that no accepted change could have written.

    Looks at the last proof and at those it comes from, back to `hipotesis`.
    """
    first = len(evidence) - 1
    while first > 0 and UNTRIED not in (evidence[first].get("from"), evidence[first]["to"]):
        first -= 1
    # Oldest first: what is wrong is named where it is, not where it shows.
    for index in range(max(first, 0), len(evidence)):
        if field := _problem(evidence, index):
            return index, field
    return None


def backing_videos(evidence: Sequence[Mapping[str, Any]]) -> set[str]:
    """The videos of the proofs that hold the grade; only for proofs that are not broken."""
    found: set[str] = set()
    for entry in reversed(evidence):
        if entry["to"] == UNTRIED:
            break
        found |= _videos(entry)
        if entry["from"] == UNTRIED:
            break
    return found


def swaps_a_discarded(
    evidence: Sequence[Mapping[str, Any]], field: str, better: str, than: str
) -> bool:
    """Whether a claim is one already discarded, told the other way round."""
    return any(
        entry["to"] == DISCARDED
        and entry.get("field") == field
        and _values(entry) == (than, better)
        for entry in evidence
    )


def _problem(evidence: Sequence[Mapping[str, Any]], index: int) -> str | None:
    """The field of one proof that is missing or cannot be."""
    entry = evidence[index]
    start, target = entry.get("from"), entry["to"]
    if target == UNTRIED:
        # A grade written by hand is put right from `hipotesis` itself.
        return None if start == UNTRIED or target in TARGETS.get(str(start), ()) else "from"
    if target not in TARGETS.get(str(start), ()):
        return "from"
    for key, known in zip(COMPARED, _KNOWN, strict=True):
        if entry.get(key) not in known:
            return key
    if field := _side_problem(entry):
        return field
    better, than = _values(entry)
    if better == than:
        return "than.value"
    if set(entry["better"]["videos"]) & set(entry["than"]["videos"]):
        return "than.videos"
    if swaps_a_discarded(evidence[:index], entry["field"], str(better), str(than)):
        return "better.value"
    previous: Mapping[str, Any] = {}
    if start != UNTRIED:
        if index == 0 or evidence[index - 1]["to"] != start:
            return "from"
        previous = evidence[index - 1]
        # Its own fields are looked at next; here, that it is about the same.
        if target in (PROVEN, DISCARDED):
            for key in (*COMPARED, *_SCOPE):
                if previous.get(key) != entry.get(key):
                    return key
            if _values(previous) != (better, than):
                return "better.value"
    return _new_problem(entry, previous) if target == PROVEN else None


def _new_problem(entry: Mapping[str, Any], previous: Mapping[str, Any]) -> str | None:
    """The new batch of `probado`: videos of the total that the `indicio` did not have."""
    new = entry.get("new") or {}
    if field := _side_problem(new):
        return f"new.{field}"
    used = _videos(previous)
    for name in _SIDES:
        if new[name]["value"] != entry[name]["value"]:
            return f"new.{name}.value"
        videos = set(new[name]["videos"])
        if videos & used or not videos <= set(entry[name]["videos"]):
            return f"new.{name}.videos"
    return None


def _side_problem(sides: Mapping[str, Any]) -> str | None:
    for name in _SIDES:
        side = sides.get(name)
        if not side:
            return name
        value = side.get("value")
        if not isinstance(value, str) or not value.strip() or value == UNNOTED:
            return f"{name}.value"
        videos = side.get("videos")
        if not videos or not side.get("count") == len(videos) == len(set(videos)):
            return f"{name}.videos"
        if side.get("median") is None:
            return f"{name}.median"
    return None


def _values(entry: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple((entry.get(name) or {}).get("value") for name in _SIDES)


def _videos(entry: Mapping[str, Any]) -> set[str]:
    return {v for name in _SIDES for v in (entry.get(name) or {}).get("videos", ())}


def _pair(found: Mapping[str, Any]) -> Pair:
    better, than = (Side(found[name]["count"], found[name]["median"]) for name in _SIDES)
    return better, than
