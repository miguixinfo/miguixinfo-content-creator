"""Public facade of mcc.integrations.

A paid adapter takes a `BudgetGrant` and calls `use_grant` right before sending. Whoever asked
for it calls `settle_grant` with the cost the provider told (None if the answer was lost or
told none), or `release_grant` only if the provider did not get the request or refused it.
"""

from mcc.integrations.application.gate import BudgetGrant
from mcc.integrations.domain.spend import estimate_credits
from mcc.integrations.wiring import release_grant, reserve_budget, settle_grant, use_grant

__all__ = [
    "BudgetGrant",
    "estimate_credits",
    "release_grant",
    "reserve_budget",
    "settle_grant",
    "use_grant",
]
