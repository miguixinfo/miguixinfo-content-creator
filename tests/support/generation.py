"""An invented paid service (story 9.4): its folder, and the contract of the port."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from mcc.integrations.api import Estimate, GenerationRequest, MediaGenerator

SERVICE = "inventado"
# 0.10 a second, price read on 2026-12-01. `estimate: unknown` in the declaration wins.
ADAPTER = """
from datetime import date
from decimal import Decimal

from mcc.integrations.api import Estimate


class Invented:
    def estimate(self, request):
        seconds = Decimal(request.params.get("seconds", "5"))
        return Estimate(seconds * Decimal("0.10"), date(2026, 12, 1))


def create():
    return Invented()
"""


def declaration(estimate: str = "per_second", **changes: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": SERVICE,
        "name": "Inventado",
        "kind": "generation",
        "capabilities": ["video.generate"],
        "adapter": "adapter.py:create",
        "credentials": [{"ref": "INVENTADO", "required": True}],
        "domains": ["api.inventado.test"],
        "download_domains": [],
        "cost": {"kind": "metered", "unit": "usd", "estimate": estimate},
        "hosts": ["cloud", "local"],
        "enabled_by_default": False,
        "license_note": "Inventado",
        "terms_url": "https://inventado.test/terms",
    } | changes


def install(repository: Path, code: str = ADAPTER, **changes: Any) -> Path:
    folder = repository / "integrations" / SERVICE
    folder.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(declaration(**changes))
    (folder / "integration.yaml").write_text(text, encoding="utf-8")
    (folder / "adapter.py").write_text(code, encoding="utf-8")
    return folder


def assert_estimates(generator: MediaGenerator, request: GenerationRequest) -> None:
    """The contract of `estimate`: pure, the same answer twice, never a cost without its date."""
    first = generator.estimate(request)
    assert generator.estimate(request) == first
    assert isinstance(first, Estimate)
    if first.amount is not None:
        assert isinstance(first.amount, Decimal) and first.amount >= 0
        assert isinstance(first.priced_on, date)
