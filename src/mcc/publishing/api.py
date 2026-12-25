"""Public facade of mcc.publishing."""

from mcc.publishing.domain.adoption import Adopted, Legacy
from mcc.publishing.domain.publication import Status, can_move, may_have_gone_out, text_problem
from mcc.publishing.wiring import adopt_publication, broken_limits, recorded_files

__all__ = [
    "Adopted",
    "Legacy",
    "Status",
    "adopt_publication",
    "broken_limits",
    "can_move",
    "may_have_gone_out",
    "recorded_files",
    "text_problem",
]
