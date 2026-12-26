"""Public facade of mcc.integrations.

A credential is resolved by its name (`resolve_credential`), never read by the caller: the
adapter that sends it puts a `Secret` in its header, or none for `ProxyInjected`.

The `adapter.py` of a generation service implements `MediaGenerator`: it estimates with no
network, and only builds requests; the core sends them, once, against a grant.

A paid adapter takes a `BudgetGrant` and calls `use_grant` right before sending. Whoever asked
for it calls `settle_grant` with the cost the provider told (None if the answer was lost or
told none), or `release_grant` only if the provider did not get the request or refused it.
"""

from mcc.integrations.application.gate import BudgetGrant
from mcc.integrations.application.generation import MediaGenerator
from mcc.integrations.domain.credentials import Credential, ProxyInjected, Secret, variable_of
from mcc.integrations.domain.generation import (
    Answer,
    Estimate,
    GenerationRequest,
    OutboundRequest,
    Progress,
)
from mcc.integrations.domain.spend import estimate_credits
from mcc.integrations.wiring import (
    release_grant,
    reserve_budget,
    resolve_credential,
    settle_grant,
    spend_balance,
    use_grant,
)

__all__ = [
    "Answer",
    "BudgetGrant",
    "Credential",
    "Estimate",
    "GenerationRequest",
    "MediaGenerator",
    "OutboundRequest",
    "Progress",
    "ProxyInjected",
    "Secret",
    "estimate_credits",
    "release_grant",
    "reserve_budget",
    "resolve_credential",
    "settle_grant",
    "spend_balance",
    "use_grant",
    "variable_of",
]
