import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import check_gate

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def load_workflow() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return loaded


def test_all_required_jobs_succeeding_passes() -> None:
    assert check_gate.failures({"python": {"result": "success"}}, ["python"]) == []


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_any_other_result_fails(result: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEEDS_JSON", json.dumps({"python": {"result": result}}))

    assert check_gate.main(["python"]) == 1


def test_a_missing_job_fails() -> None:
    assert check_gate.failures({"other": {"result": "success"}}, ["python"]) == [
        "python: no se ha ejecutado"
    ]


def test_an_unlisted_needed_job_is_checked_too() -> None:
    needs = {"python": {"result": "success"}, "extra": {"result": "failure"}}

    assert check_gate.failures(needs, ["python"]) == ["extra: failure"]


@pytest.mark.parametrize("raw", [None, "", "no es json", "[]", "{}", '{"python": "success"}'])
def test_unreadable_results_fail(raw: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if raw is None:
        monkeypatch.delenv("NEEDS_JSON", raising=False)
    else:
        monkeypatch.setenv("NEEDS_JSON", raw)

    assert check_gate.main(["python"]) == 1


def test_no_required_jobs_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEEDS_JSON", json.dumps({"python": {"result": "success"}}))

    assert check_gate.main([]) == 1


@pytest.mark.parametrize(("result", "code"), [("success", 0), ("skipped", 1)])
def test_the_program_exit_code(result: str, code: int) -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_gate.py"), "python"],
        env={"NEEDS_JSON": json.dumps({"python": {"result": result}})},
        capture_output=True,
        timeout=30,
    )

    assert completed.returncode == code


def test_every_job_in_ci_is_declared_in_gate() -> None:
    missing = check_gate.undeclared_jobs(load_workflow())

    assert missing == [], f"Trabajos de ci.yml sin declarar en gate: {', '.join(missing)}"


def test_an_undeclared_job_is_named() -> None:
    workflow = yaml.safe_load(
        """
        jobs:
          python: {}
          extra: {}
          gate:
            needs: [python]
            steps:
              - run: python3 scripts/check_gate.py python
        """
    )

    assert check_gate.undeclared_jobs(workflow) == ["extra"]


def test_a_job_needed_but_not_required_by_the_program_is_named() -> None:
    workflow = yaml.safe_load(
        """
        jobs:
          python: {}
          extra: {}
          gate:
            needs: [python, extra]
            steps:
              - run: python3 scripts/check_gate.py python
        """
    )

    assert check_gate.undeclared_jobs(workflow) == ["extra"]


def test_gate_always_runs_and_reads_the_needs_results() -> None:
    gate = load_workflow()["jobs"]["gate"]

    # Without always() a failed dependency skips gate, and a skipped check does not block.
    assert gate["if"] == "${{ always() }}"
    assert gate["steps"][-1]["env"] == {"NEEDS_JSON": "${{ toJSON(needs) }}"}
    assert "continue-on-error" not in yaml.safe_dump(load_workflow())


def test_workflow_triggers_permissions_and_concurrency() -> None:
    workflow = load_workflow()
    # YAML 1.1 reads the `on` key as the boolean True.
    triggers = workflow[True]  # type: ignore[index]

    assert triggers == {
        # `edited` so that changing the title or the body checks `pr-policy` again.
        "pull_request": {"types": ["opened", "edited", "synchronize", "reopened"]},
        "push": {"branches": ["main"]},
    }
    assert workflow["permissions"] == {"contents": "read"}
    # Only a newer push to a pull request cancels a run: every commit on main is checked.
    assert workflow["concurrency"]["cancel-in-progress"] == (
        "${{ github.event_name == 'pull_request' }}"
    )
