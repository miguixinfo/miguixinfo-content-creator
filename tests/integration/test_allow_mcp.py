"""Story 9.6, second part: `mcc integrations allow-mcp` (INV-5.18).

The cap is counted as spent before the permit exists. Nothing is sent to anyone.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.wiring import create_app, execute
from mcc.storage.api import holds_secret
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


def test_an_order_whose_id_begins_like_a_meta_token_is_answered_as_any_other(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The id of each order is random hexadecimal: one in 4096 begins with «eaa».
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID("eaa" + "0" * 9 + "4000" + "8" + "0" * 15))

    failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))


def test_the_ledger_of_a_permit_with_such_an_id_is_not_held_back(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    budgets.budget(machine)
    chosen = uuid.UUID("eaa" + "0" * 9 + "4000" + "8" + "0" * 15)
    monkeypatch.setattr(uuid, "uuid4", lambda: chosen)

    machine.ok(*allow("--execute"))

    assert len(permits(machine)) == 1
    folder = machine.folder("uno")
    books = list(folder.glob("spend/*.jsonl"))
    assert chosen.hex in "".join(book.read_text("utf-8") for book in books)
    for book in books:
        assert not holds_secret(book.read_bytes(), book.relative_to(folder).as_posix())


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
        (allow("--execute", cost="0.000001"), 2, "USAGE_ERROR"),
        (allow("--execute", cost="0.999"), 2, "USAGE_ERROR"),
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


def unknown_cost(repo: Path) -> None:
    file = repo / "integrations/elevenlabs/integration.yaml"
    text = file.read_text("utf-8")
    assert "estimate: per_unit" in text
    file.write_text(text.replace("estimate: per_unit", "estimate: unknown"), "utf-8")


def test_a_cost_nobody_can_estimate_needs_a_yes_even_if_it_fits(
    machine: Machine, repo: Path
) -> None:
    budgets.budget(machine)
    unknown_cost(repo)

    plan = machine.ok(*allow())["data"]["plan"]
    assert (plan["fits"], plan["approval_required"]) == (True, True)
    machine.capsys.readouterr()
    assert execute(create_app(), [*allow(), "--human"]) == 0
    assert "aprobación de Miguel" in machine.capsys.readouterr().out

    refused = failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))["error"]["details"]
    assert refused["reason"] == "cost_unknown"
    assert permits(machine) == [] and spent(machine) == 0

    machine.ok("budget", "approve", refused["quote_id"], "--project", "uno", "--source", "msg-2")
    machine.ok(*allow("--execute"))
    assert len(permits(machine)) == 1


def test_a_yes_is_for_that_integration_and_tool(machine: Machine, repo: Path) -> None:
    quote = failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute"))["error"]["details"]
    approved = machine.ok(
        "budget", "approve", quote["quote_id"], "--project", "uno", "--source", "msg-2"
    )["data"]["quote"]
    assert approved["subject_id"] == "mcp:elevenlabs:text_to_speech"

    failed(machine, 6, "BUDGET_REQUIRED", *allow("--execute", tool="voice_clone"))
    assert permits(machine) == []

    machine.ok(*allow("--execute"))


def test_the_grant_is_used_before_it_is_settled(machine: Machine, repo: Path) -> None:
    budgets.budget(machine)

    machine.ok(*allow("--execute"))

    lines = [
        json.loads(line)
        for file in Path(machine.store).rglob("*.jsonl")
        if "spend" in str(file)
        for line in file.read_text("utf-8").splitlines()
    ]
    assert [line["kind"] for line in lines] == ["reserved", "used", "settled"]


def test_a_folder_that_cannot_be_written_stops_it_before_spending(
    machine: Machine, repo: Path
) -> None:
    budgets.budget(machine)
    Path(machine.state).mkdir(parents=True, exist_ok=True)
    (Path(machine.state) / "mcp-permits").write_text("", "utf-8")

    document = failed(machine, 3, "WORK_DIR_NOT_USABLE", *allow("--execute"))

    assert "No se ha gastado" in document["error"]["message"]
    assert spent(machine) == 0


def test_a_cut_after_spending_leaves_it_counted_with_no_permit(
    machine: Machine, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    budgets.budget(machine)

    def full(**_: Any) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr(tempfile, "mkstemp", full)

    document = failed(machine, 3, "WORK_DIR_NOT_USABLE", *allow("--execute"))

    assert "ya constan como gastados" in document["error"]["message"]
    assert permits(machine) == [] and spent(machine) == 1


def test_old_permits_are_deleted_when_one_is_given(
    machine: Machine, repo: Path, clock: Clock
) -> None:
    budgets.budget(machine)
    folder = Path(machine.state) / "mcp-permits/elevenlabs"
    other = Path(machine.state) / "mcp-permits/higgsfield"

    def left(where: Path, name: str, hours: int) -> Path:
        where.mkdir(parents=True, exist_ok=True)
        file = where / name
        file.write_text("{}", "utf-8")
        made = (clock.now - timedelta(hours=hours)).timestamp()
        os.utime(file, (made, made))
        return file

    old = [left(folder, "a.used", 25), left(other, "b.json", 25), left(folder, "c.tmp", 25)]
    kept = [left(folder, "d.used", 23), left(folder, "e.txt", 25)]

    machine.ok(*allow())
    assert all(file.exists() for file in old)
    machine.ok(*allow("--execute"))

    assert not any(file.exists() for file in old)
    assert all(file.exists() for file in kept)
