"""What is asked of a paid service and what it says it costs (story 9.4). Pure."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

# Past this age a declared price is said to be old.
PRICE_DAYS: Final = 90


@dataclass(frozen=True)
class GenerationRequest:
    integration: str
    # The capability asked for, such as `video.generate`.
    capability: str
    model: str
    prompt: str
    params: Mapping[str, str]

    def fingerprint(self) -> str:
        """The same for the same request, whatever the order of its parameters."""
        content = [self.integration, self.capability, self.model, self.prompt, dict(self.params)]
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class Estimate:
    """What an adapter expects to be charged: by excess, in the unit of its declaration."""

    # None when nobody can tell before asking.
    amount: Decimal | None
    # The day the price behind `amount` was read; needed with it.
    priced_on: date | None = None


@dataclass(frozen=True)
class OutboundRequest:
    """One paid request as an adapter builds it; the core connects and sends it."""

    method: str
    url: str
    # Kept out of `repr`: the headers carry the credential and the body the request.
    headers: Mapping[str, str] = field(repr=False)
    body: bytes = field(repr=False)


@dataclass(frozen=True)
class Answer:
    """What came back, whole and within the limits; its status is for the caller to judge."""

    status: int
    headers: Mapping[str, str]
    body: bytes


@dataclass(frozen=True)
class Progress:
    """What a provider says of an accepted job, as its adapter understands it."""

    # `running`, `succeeded` or `failed`.
    state: str
    # None only when the answer names no cost; one it cannot understand is not None.
    cost: Decimal | None = None


def price_is_old(priced_on: date, today: date) -> bool:
    return (today - priced_on).days > PRICE_DAYS
