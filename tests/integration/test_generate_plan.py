"""Story 9.4, first part: what an operation would cost and what is left, before asking.

The service is invented and nothing is ever sent: there is no `--execute` yet.
"""

import importlib.util
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from mcc.integrations import wiring
from mcc.integrations.api import GenerationRequest, reserve_budget, settle_grant, use_grant
from tests.integration import test_budget as budgets
from tests.support import generation
from tests.support.elevenlabs import refuse_the_network

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
tree = budgets.tree
Clock = budgets.Clock

# In two pieces, so that no scanner takes it for a real one.
KEY = "sk-" + "Zq7Lm2Xv9Tb4" * 4


@pytest.fixture
def repo(machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    refuse_the_network(monkeypatch)
    folder = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    generation.install(folder)
    monkeypatch.chdir(folder)
    (folder / "prompt.txt").write_text("Un faro al amanecer.", encoding="utf-8")
    machine.create()
    return folder


def cap(m: Machine, daily: float = 2, project: str = "uno") -> None:
    m.ok(
        *("project", "set-budget", project, "--provider", "inventado", "--unit", "usd"),
        *("--daily", str(daily), "--monthly", "30", "--source", "msg-1"),
    )


def spend(amount: float, request_id: str = "antes", project: str = "uno") -> None:
    grant = reserve_budget(project, "inventado", "usd", amount, "antes", request_id)
    use_grant(grant, project, "inventado", "usd", amount)
    settle_grant(grant, amount)


def generate(*extra: str, project: str = "uno") -> tuple[str, ...]:
    return (
        *("integrations", "generate", "inventado", "--project", project),
        *("--capability", "video.generate", "--model", "corto"),
        *("--prompt-file", "prompt.txt", *extra),
    )


def failed(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    status, document = m.run(*args)
    assert (status, document["error"]["code"]) == (exit_code, code), document
    return document


def test_the_plan_says_the_cost_and_what_is_left(machine: Machine, repo: Path) -> None:
    cap(machine)
    spend(0.5)
    before = tree(machine.store)

    document = machine.ok(*generate("--param", "seconds=5"))

    assert tree(machine.store) == before and document["meta"]["executed"] is False
    plan = document["data"]["plan"]
    assert (plan["estimated"], plan["unit"], plan["priced_on"]) == (0.5, "usd", "2026-12-01")
    assert plan["budget"]["day"]["remaining"] == 1.5
    assert plan["budget"]["month"]["remaining"] == 29.5
    assert (plan["fits"], plan["reason"], plan["approval_required"]) == (True, None, False)
    assert document["data"]["changed"] is False
    assert "Un faro" not in str(document)


@pytest.mark.parametrize(
    ("daily", "extra", "reason"),
    [
        (None, (), "no_budget"),
        (0.4, (), "daily"),
        (2, ("--max-cost", "0.4"), "over_max_cost"),
    ],
)
def test_a_plan_that_does_not_fit_says_why(
    machine: Machine, repo: Path, daily: float | None, extra: tuple[str, ...], reason: str
) -> None:
    if daily is not None:
        cap(machine, daily)

    plan = machine.ok(*generate(*extra))["data"]["plan"]

    assert (plan["fits"], plan["reason"]) == (False, reason)


def test_a_paused_project_is_planned_and_said_as_blocked(machine: Machine, repo: Path) -> None:
    cap(machine)
    machine.ok("project", "pause", "uno")

    plan = machine.ok(*generate())["data"]["plan"]

    assert (plan["fits"], plan["reason"]) == (False, "project_paused")
    assert plan["budget"]["blocked"] == "project_paused"
    assert plan["budget"]["day"]["remaining"] == 0


@pytest.mark.parametrize(("day", "stale"), [(28, False), (1, False), (2, True)])
def test_a_price_read_more_than_90_days_ago_is_warned(
    machine: Machine, repo: Path, clock: Clock, day: int, stale: bool
) -> None:
    # Read on 2026-12-01: 89, 90 and 91 days later.
    month = 2 if day == 28 else 3
    clock.now = datetime(2027, month, day, 12, 0, tzinfo=UTC)

    document = machine.ok(*generate())

    assert ("PRICE_STALE" in [w["code"] for w in document["warnings"]]) is stale


def test_a_cost_nobody_can_estimate_asks_for_a_cap(machine: Machine, repo: Path) -> None:
    generation.install(repo, estimate="unknown")
    cap(machine)
    before = tree(machine.store)

    refused = failed(machine, 6, "COST_CAP_REQUIRED", *generate())

    assert tree(machine.store) == before
    assert refused["data"]["plan"]["estimated"] is None
    assert refused["data"]["plan"]["budget"]["day"]["remaining"] == 2

    plan = machine.ok(*generate("--max-cost", "1"))["data"]["plan"]

    assert (plan["estimated"], plan["max_cost"]) == (None, 1)
    # Even if it fits under the cap, it needs Miguel's yes.
    assert (plan["fits"], plan["approval_required"]) == (True, True)


@pytest.mark.parametrize("cost", ["0", "-1", "nan", "inf"])
def test_a_cap_that_is_no_amount_is_refused(machine: Machine, repo: Path, cost: str) -> None:
    failed(machine, 3, "MANIFEST_INVALID", *generate("--max-cost", cost))


@pytest.mark.parametrize(
    "arrange",
    ["prompt", "param", "model"],
)
def test_a_request_with_a_credential_is_refused_without_repeating_it(
    machine: Machine, repo: Path, arrange: str
) -> None:
    cap(machine)
    extra: tuple[str, ...] = ()
    if arrange == "prompt":
        (repo / "prompt.txt").write_text(f"Usa {KEY} para esto.", encoding="utf-8")
    elif arrange == "param":
        extra = ("--param", f"seed={KEY}")
    else:
        extra = ("--model", KEY)
    before = tree(machine.store)

    refused = failed(machine, 3, "MANIFEST_INVALID", *generate(*extra))

    assert KEY not in str(refused) and tree(machine.store) == before


@pytest.mark.parametrize(
    ("extra", "code", "exit_code"),
    [
        (("--param", "seconds"), "USAGE_ERROR", 2),
        (("--param", "seconds=1", "--param", "seconds=2"), "USAGE_ERROR", 2),
        (("--capability", "image.generate"), "MANIFEST_INVALID", 3),
        (("--prompt-file", "no-existe.txt"), "MANIFEST_INVALID", 3),
        (("--execute",), "USAGE_ERROR", 2),
    ],
)
def test_a_request_that_makes_no_sense_is_refused(
    machine: Machine, repo: Path, extra: tuple[str, ...], code: str, exit_code: int
) -> None:
    failed(machine, exit_code, code, *generate(*extra))


def test_an_unknown_service_is_not_found(machine: Machine, repo: Path) -> None:
    args = list(generate())
    args[2] = "otro"

    failed(machine, 4, "INTEGRATION_NOT_FOUND", *args)


@pytest.mark.parametrize(
    "arrange",
    ["no_adapter", "free", "broken", "raises", "bad_amount", "no_date", "link"],
)
def test_a_service_that_cannot_estimate_is_not_runnable(
    machine: Machine, repo: Path, arrange: str
) -> None:
    adapters = {
        "broken": "raise RuntimeError('secreto del adaptador')",
        "raises": "def create():\n    raise RuntimeError('secreto del adaptador')",
        "bad_amount": generation.ADAPTER.replace('seconds * Decimal("0.10")', "0.5"),
        "no_date": generation.ADAPTER.replace("date(2026, 12, 1)", "None"),
    }
    variants: dict[str, dict[str, Any]] = {
        "no_adapter": {"adapter": None},
        "free": {"cost": {"kind": "free"}},
    }
    changes = variants.get(arrange, {})
    folder = generation.install(repo, adapters.get(arrange, generation.ADAPTER), **changes)
    if arrange == "link":
        (folder / "adapter.py").rename(repo / "outside.py")
        (folder / "adapter.py").symlink_to(repo / "outside.py")

    refused = failed(machine, 7, "INTEGRATION_NOT_RUNNABLE", *generate())

    assert "secreto" not in str(refused)


def test_only_the_named_project_is_looked_at(machine: Machine, repo: Path) -> None:
    machine.create("dos")
    cap(machine)
    cap(machine, 5, project="dos")
    spend(1, project="dos")
    before = tree(machine.store)

    plan = machine.ok(*generate())["data"]["plan"]

    assert plan["budget"]["day"]["remaining"] == 2 and tree(machine.store) == before


def test_the_invented_adapter_keeps_the_contract(machine: Machine, repo: Path) -> None:
    path = repo / "integrations" / "inventado" / "adapter.py"
    spec = importlib.util.spec_from_file_location("inventado_contract", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    request = GenerationRequest("inventado", "video.generate", "corto", "Un faro.", {})

    generation.assert_estimates(module.create(), request)
    assert wiring  # the adapter only needs the public facade
