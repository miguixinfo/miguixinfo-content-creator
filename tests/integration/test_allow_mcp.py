"""Story 9.6, second part: `mcc integrations allow-mcp` (INV-5.18).

The cap is counted as spent before the permit exists. Nothing is sent to anyone.
"""

import json
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.integration import test_budget as budgets
from tests.support.elevenlabs import refuse_the_network

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude/hooks/paid_guard.py"

Machine = budgets.Machine
machine = budgets.machine
clock = budgets.clock
tree = budgets.tree
Clock = budgets.Clock


@pytest.fixture
def repo(machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    refuse_the_network(monkeypatch)
    folder = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    for part in ("integrations/elevenlabs", ".claude/hooks"):
        shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.chdir(folder)
    machine.create()
    return folder


def allow(
    *extra: str, service: str = "elevenlabs", tool: str = "text_to_speech", cost: str = "1"
) -> tuple[str, ...]:
    return (
        *("integrations", "allow-mcp", service, "--project", "uno"),
        *("--tool", tool, "--max-cost", cost, *extra),
    )


def permits(m: Machine) -> list[Path]:
    return sorted(Path(m.state).glob("mcp-permits/*/*.json"))


def spent(m: Machine) -> float:
    items = m.ok("budget", "status", "--project", "uno")["data"]["items"]
    return float(items[0]["day"]["spent"]) if items else 0


def failed(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    status, document = m.run(*args)
    assert (status, document["error"]["code"]) == (exit_code, code), document
    return document


def test_without_a_cap_nothing_is_permitted(machine: Machine, repo: Path) -> None:
    document = failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))

    assert document["error"]["details"]["quote_id"].startswith("quo_")
    assert permits(machine) == [] and spent(machine) == 0


def test_with_a_cap_it_counts_it_whole_and_then_permits(
    machine: Machine, repo: Path, clock: Clock
) -> None:
    budgets.budget(machine)

    document = machine.ok(*allow("--execute"))

    assert spent(machine) == 1
    (file,) = permits(machine)
    assert file.parent.name == "elevenlabs"
    written = json.loads(file.read_text("utf-8"))
    assert (written["integration"], written["tool"]) == ("elevenlabs", "text_to_speech")
    assert written["created_at"] == clock.now.isoformat()
    assert file.stat().st_mode & 0o077 == 0
    data = document["data"]
    assert data["changed"] is True
    assert data["permit"]["expires_at"] == (clock.now + timedelta(minutes=15)).isoformat()
    assert (data["permit"]["counted"], data["permit"]["unit"]) == (1, "credits")
    item = machine.ok("budget", "status", "--project", "uno")["data"]["items"][0]
    assert (item["assumed"], item["day"]["reserved"]) == (1, 0)


def test_without_execute_it_only_says_the_plan(machine: Machine, repo: Path) -> None:
    budgets.budget(machine)
    before = budgets.tree(machine.store)

    document = machine.ok(*allow())

    plan = document["data"]["plan"]
    assert (plan["max_cost"], plan["unit"], plan["fits"], plan["reason"]) == (
        1,
        "credits",
        True,
        None,
    )
    assert document["data"]["changed"] is False and document["meta"]["executed"] is False
    assert budgets.tree(machine.store) == before and permits(machine) == []


def test_a_cap_that_does_not_fit_permits_nothing(machine: Machine, repo: Path) -> None:
    budgets.budget(machine, daily=1)

    assert machine.ok(*allow(cost="2"))["data"]["plan"]["reason"] == "daily"
    failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute", cost="2"))
    assert permits(machine) == [] and spent(machine) == 0


def test_an_approved_quote_permits_it_once(machine: Machine, repo: Path) -> None:
    quote = failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))["error"]["details"]
    machine.ok("budget", "approve", quote["quote_id"], "--project", "uno", "--source", "msg-2")

    machine.ok(*allow("--execute"))
    failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))

    assert len(permits(machine)) == 1


def test_a_paused_project_is_not_permitted(machine: Machine, repo: Path) -> None:
    budgets.budget(machine)
    machine.ok("project", "pause", "uno")

    failed(machine, 6, "SPENDING_BLOCKED", *allow("--execute"))

    assert permits(machine) == []


def test_the_hook_takes_the_permit_of_mcc_once(machine: Machine, repo: Path) -> None:
    budgets.budget(machine)
    machine.ok(*allow("--execute"))
    event = json.dumps({"tool_name": "mcp__elevenlabs__text_to_speech", "tool_input": {}})

    def hook() -> int:
        return subprocess.run(
            [sys.executable, str(repo / ".claude/hooks/paid_guard.py")],
            input=event,
            text=True,
            capture_output=True,
            env=machine.env,
            timeout=30,
        ).returncode

    assert (hook(), hook()) == (0, 2)


@pytest.mark.parametrize(
    ("args", "exit_code", "code"),
    [
        (allow("--execute", service="nada"), 4, "INTEGRATION_NOT_FOUND"),
        (allow("--execute", tool="mcp__elevenlabs__x"), 2, "USAGE_ERROR"),
        (allow("--execute", tool="una herramienta"), 2, "USAGE_ERROR"),
        (allow("--execute", tool="sk_" + "4b7d9f1a3c5e8024" * 2), 2, "USAGE_ERROR"),
        (allow("--execute", cost="0"), 2, "USAGE_ERROR"),
        (allow("--execute", cost="nan"), 2, "USAGE_ERROR"),
    ],
)
def test_an_order_that_makes_no_sense_spends_nothing(
    machine: Machine, repo: Path, args: tuple[str, ...], exit_code: int, code: str
) -> None:
    budgets.budget(machine)

    document = failed(machine, exit_code, code, *args)

    assert "4b7d9f1a" not in json.dumps(document)
    assert permits(machine) == [] and spent(machine) == 0


@pytest.mark.parametrize(
    "change",
    ["missing", "broken", "free_tool", "other_unit_free"],
)
def test_a_list_that_does_not_serve_permits_nothing(
    machine: Machine, repo: Path, change: str
) -> None:
    budgets.budget(machine)
    file = repo / "integrations/elevenlabs/guard.json"
    if change == "missing":
        file.unlink()
    elif change == "broken":
        file.write_text("{", "utf-8")
    else:
        document = json.loads(file.read_text("utf-8"))
        if change == "free_tool":
            document["free_tools"] = ["text_to_speech"]
        else:
            document["paid_hosts"] = []
        file.write_text(json.dumps(document), "utf-8")

    failed(machine, 3, "INTEGRATION_INVALID", *allow("--execute"))

    assert permits(machine) == [] and spent(machine) == 0


def test_a_state_folder_that_the_hook_would_not_find_is_refused(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    budgets.budget(machine)
    monkeypatch.setenv("MCC_STATE_DIR", "../estado")

    failed(machine, 3, "WORK_DIR_NOT_USABLE", *allow("--execute"))

    monkeypatch.setenv("MCC_STATE_DIR", machine.env["MCC_STATE_DIR"])
    assert spent(machine) == 0
