"""When a learning may change its grade, and when its grade counts (E03-REQ-10; AD-21).

A grade other than `hipotesis` counts only if the last proof of the card holds it: same
project, network and niche, and figures that still meet the threshold.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from mcc.brain.domain.compare import MINIMUM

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
RATIO: Final = 1.5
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
    return best >= RATIO * other if other > 0 else best > 0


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
    total = _pair(last)
    new = _pair(last.get("new"))
    if total is None or (declared == PROVEN and new is None):
        return UNTRIED
    return UNTRIED if shortfall(declared, total, new) else declared


def _pair(found: Mapping[str, Any] | None) -> Pair | None:
    """The two sides of a proof, or None if a count is not that of its videos."""
    if not found:
        return None
    sides = []
    for name in ("better", "than"):
        side = found.get(name)
        if not side or not side["count"] == len(side["videos"]) == len(set(side["videos"])):
            return None
        sides.append(Side(side["count"], side["median"]))
    return sides[0], sides[1]
