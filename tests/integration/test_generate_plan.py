"""Story 9.4, first part: what an operation would cost and what is left, before asking.

The service is invented and nothing is sent: asking with `--execute` is in `test_generate_execute`.
"""

import importlib.util
import json
import subprocess
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import pytest

from mcc.cli.api import create_app, execute
from mcc.integrations import wiring
from mcc.integrations.api import Answer, GenerationRequest, reserve_budget, settle_grant, use_grant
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


def cap(m: Machine, daily: float = 2, project: str = "uno", monthly: float = 30) -> None:
    m.ok(
        *("project", "set-budget", project, "--provider", "inventado", "--unit", "usd"),
        *("--daily", str(daily), "--monthly", str(monthly), "--source", "msg-1"),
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

    class Contract(generation.GeneratorContract):
        domains = ("api.inventado.test",)
        request = GenerationRequest("inventado", "video.generate", "corto", "Un faro.", {})

        charged_amount = Decimal("0.3")
        answers: ClassVar = {
            name: Answer(200, {}, json.dumps(body).encode())
            for name, body in (
                ("running", {"state": "running"}),
                ("succeeded", {"state": "done"}),
                ("failed", {"state": "error"}),
                ("charged", {"state": "done", "cost": 0.3}),
                ("unreadable", {"state": "done", "cost": "mucho"}),
            )
        }

        def generator(self) -> Any:
            return module.create()

    Contract().assert_keeps_the_contract()
    assert wiring  # the adapter only needs the public facade


# The text for people says the same as the JSON.


def human(m: Machine, capsys: pytest.CaptureFixture[str], exit_code: int, *args: str) -> str:
    capsys.readouterr()
    assert execute(create_app(), [*args, "--human"]) == exit_code
    return capsys.readouterr().out


@pytest.mark.parametrize(
    ("daily", "monthly", "extra", "reasons", "says", "approval"),
    [
        (None, 30, (), ["no_budget"], ["no hay un tope confirmado"], True),
        (0.4, 30, (), ["daily"], ["tope de hoy"], True),
        (2, 0.4, (), ["monthly"], ["tope de este mes"], True),
        (2, 30, ("--max-cost", "0.1"), ["over_max_cost"], ["`--max-cost` dado (0.1 usd)"], False),
        (
            0.4,
            30,
            ("--max-cost", "0.1"),
            ["daily", "over_max_cost"],
            ["tope de hoy", "`--max-cost` dado (0.1 usd)"],
            True,
        ),
    ],
)
def test_the_text_says_why_it_does_not_fit(
    machine: Machine,
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    daily: float | None,
    monthly: float,
    extra: tuple[str, ...],
    reasons: list[str],
    says: list[str],
    approval: bool,
) -> None:
    if daily is not None:
        cap(machine, daily, monthly=monthly)

    plan = machine.ok(*generate(*extra))["data"]["plan"]
    text = human(machine, capsys, 0, *generate(*extra))

    assert (plan["fits"], plan["reason"], plan["reasons"]) == (False, reasons[0], reasons)
    assert plan["approval_required"] is approval
    assert "No cabe" in text and all(words in text for words in says), text
    assert ("Necesita el sí de Miguel" in text) is approval
    assert ("No necesita aprobación" in text) is not approval
    assert "precio del 2026-12-01" in text


def test_the_text_of_a_plan_that_fits(
    machine: Machine, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cap(machine)

    text = human(machine, capsys, 0, *generate())

    assert "Cabe." in text and "No cabe" not in text
    assert "No necesita aprobación" in text and "precio del 2026-12-01" in text


def test_the_text_of_a_paused_project_says_so(
    machine: Machine, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cap(machine)
    machine.ok("project", "pause", "uno")

    text = human(machine, capsys, 0, *generate())

    assert "No cabe" in text and "El proyecto está en pausa" in text


def test_the_text_of_a_cost_nobody_can_estimate(
    machine: Machine, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    generation.install(repo, estimate="unknown")
    cap(machine)
    machine.ok("project", "pause", "uno")

    refused = human(machine, capsys, 6, *generate())
    planned = human(machine, capsys, 0, *generate("--max-cost", "1"))

    assert "necesita el sí de Miguel" in refused and "El proyecto está en pausa" in refused
    assert "quedan 0 hoy" in refused
    assert "Coste desconocido" in planned and "Necesita el sí de Miguel" in planned


@pytest.mark.parametrize(
    ("paused", "reasons"), [(False, ["ledger_unreadable"]), (True, ["project_paused"])]
)
def test_with_a_ledger_in_doubt_the_balance_is_unknown(
    machine: Machine,
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    paused: bool,
    reasons: list[str],
) -> None:
    cap(machine)
    if paused:
        machine.ok("project", "pause", "uno")
    budgets.ledger_file(machine.folder("uno")).write_text("no\n", encoding="utf-8")

    document = machine.ok(*generate())
    text = human(machine, capsys, 0, *generate())

    plan = document["data"]["plan"]
    assert (plan["budget"], plan["fits"], plan["reasons"]) == (None, False, reasons)
    assert [w["code"] for w in document["warnings"]] == ["LEDGER_UNREADABLE"]
    assert "ledger_unreadable" in document["warnings"][0]["message"]
    assert "No cabe" in text and "saldo desconocido" in text and "quedan" not in text


def test_a_price_dated_after_today_is_refused(machine: Machine, repo: Path, clock: Clock) -> None:
    cap(machine)
    clock.now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    machine.ok(*generate())

    clock.now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

    failed(machine, 7, "INTEGRATION_NOT_RUNNABLE", *generate())
