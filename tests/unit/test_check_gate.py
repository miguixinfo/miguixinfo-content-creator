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


OPTIONAL = ["python", "studio", "contracts", "docs", "dashboard", "dashboard-e2e"]
# The output of `changes` that decides each one.
OUTPUT = {job: "dashboard" if job == "dashboard-e2e" else job for job in OPTIONAL}
ALWAYS = ["changes", "media-guard", "security", "pr-policy"]
JOBS = [*ALWAYS, *OPTIONAL]


def run_of(
    results: dict[str, str] | None = None, outputs: object = None
) -> dict[str, dict[str, object]]:
    """A `needs` context: every job succeeded unless `results` says otherwise."""
    needs: dict[str, dict[str, object]] = {job: {"result": "success"} for job in JOBS}
    for job, result in (results or {}).items():
        needs[job] = {"result": result}
    needs["changes"]["outputs"] = outputs
    return needs


def nothing_needed(**changed: str) -> dict[str, str]:
    return {**dict.fromkeys(OUTPUT.values(), "false"), **changed}


@pytest.mark.parametrize("job", OPTIONAL)
def test_a_job_that_changes_found_unnecessary_may_be_skipped(job: str) -> None:
    other = "python" if job == "docs" else "docs"
    needs = run_of({job: "skipped"}, nothing_needed(**{other: "true"}))

    assert job in check_gate.SKIPPABLE

    assert check_gate.failures(needs, JOBS) == []


def test_a_documentation_pull_request_passes() -> None:
    skipped = dict.fromkeys([job for job in OPTIONAL if job != "docs"], "skipped")

    assert check_gate.failures(run_of(skipped, nothing_needed(docs="true")), JOBS) == []


@pytest.mark.parametrize("job", OPTIONAL)
@pytest.mark.parametrize("output", ["true", "", "False", "FALSE", False, None])
def test_a_skip_needs_an_exact_false(job: str, output: object) -> None:
    outputs: dict[str, object] = {**nothing_needed(), OUTPUT[job]: output}

    assert f"{job}: skipped" in check_gate.failures(run_of({job: "skipped"}, outputs), JOBS)


@pytest.mark.parametrize("job", OPTIONAL)
@pytest.mark.parametrize("outputs", [None, {}, "false", [], {"other": "false"}])
def test_a_skip_without_outputs_fails(job: str, outputs: object) -> None:
    assert f"{job}: skipped" in check_gate.failures(run_of({job: "skipped"}, outputs), JOBS)


@pytest.mark.parametrize("changes", ["failure", "cancelled", "skipped"])
def test_nothing_may_be_skipped_unless_changes_succeeded(changes: str) -> None:
    results = {"changes": changes, **dict.fromkeys(OPTIONAL, "skipped")}

    problems = check_gate.failures(run_of(results, nothing_needed()), JOBS)

    assert {f"{job}: skipped" for job in OPTIONAL} <= set(problems)
    assert f"changes: {changes}" in problems


@pytest.mark.parametrize("job", ALWAYS)
def test_the_guards_may_never_be_skipped(job: str) -> None:
    outputs = {**nothing_needed(docs="true"), job: "false"}

    assert f"{job}: skipped" in check_gate.failures(run_of({job: "skipped"}, outputs), JOBS)


@pytest.mark.parametrize("job", OPTIONAL)
@pytest.mark.parametrize("result", ["failure", "cancelled"])
def test_an_unnecessary_job_that_ran_and_did_not_succeed_fails(job: str, result: str) -> None:
    needs = run_of({job: result}, nothing_needed())

    assert check_gate.failures(needs, JOBS) == [f"{job}: {result}"]


def test_the_browser_tests_of_the_panel_are_not_skipped_by_an_output_of_their_own() -> None:
    needs = run_of(
        {"dashboard-e2e": "skipped"},
        nothing_needed(dashboard="true", **{"dashboard-e2e": "false"}),
    )

    assert check_gate.failures(needs, JOBS) == ["dashboard-e2e: skipped"]


def test_python_and_the_documentation_tests_are_never_both_skipped() -> None:
    needs = run_of({"python": "skipped", "docs": "skipped"}, nothing_needed())

    assert check_gate.failures(needs, JOBS) != []


def test_without_the_changes_job_nothing_may_be_skipped() -> None:
    needs = run_of({"studio": "skipped"}, nothing_needed())
    del needs["changes"]

    assert check_gate.failures(needs, JOBS) == ["changes: no se ha ejecutado", "studio: skipped"]


def test_a_manual_run_does_not_report_the_required_check() -> None:
    # It does not check the pull request, so it must not replace its `gate`.
    gate = load_workflow()["jobs"]["gate"]

    assert gate["name"] == (
        "${{ github.event_name == 'workflow_dispatch' && 'gate-manual' || 'gate' }}"
    )
    assert set(gate["needs"]) == set(JOBS)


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


def test_gate_runs_exactly_the_program() -> None:
    gate = load_workflow()["jobs"]["gate"]
    checkout, step = gate["steps"]

    assert gate["if"] == "${{ always() }}"
    assert "continue-on-error" not in gate
    assert checkout == {"uses": "actions/checkout@v5"}
    # The whole step: no `||`, `;`, `if:`, `continue-on-error` or another shell.
    assert step == {
        "run": "python3 scripts/check_gate.py"
        " changes docs python studio contracts dashboard dashboard-e2e"
        " media-guard security pr-policy",
        "env": {"NEEDS_JSON": "${{ toJSON(needs) }}"},
    }


def test_workflow_triggers_permissions_and_concurrency() -> None:
    workflow = load_workflow()
    # YAML 1.1 reads the `on` key as the boolean True.
    triggers = workflow[True]  # type: ignore[index]

    assert triggers == {
        # `edited` so that changing the title or the body checks `pr-policy` again.
        "pull_request": {"types": ["opened", "edited", "synchronize", "reopened"]},
        # By hand, never on a merge (BUG-01 and BUG-03 of bug-ci-cost.md).
        "workflow_dispatch": None,
    }
    assert workflow["permissions"] == {"contents": "read"}
    # Only a newer push to a pull request cancels a run. A manual run has the ref of its
    # branch, not the `refs/pull/...` of a pull request, so it is in a group of its own.
    assert workflow["concurrency"] == {
        "group": "ci-${{ github.ref }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }
