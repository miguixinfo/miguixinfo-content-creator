"""BUG-04 to BUG-07 of bug-ci-cost.md: which CI jobs a pull request needs."""

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import ci_changes

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci_changes.py"
ALL = {"python": True, "studio": True, "contracts": True, "docs": True}
DOC_TESTS = ["tests/unit/test_governance.py", "tests/unit/test_check_pr.py"]


def jobs(python: bool, studio: bool, contracts: bool) -> dict[str, bool]:
    return {"python": python, "studio": studio, "contracts": contracts, "docs": not python}


@pytest.mark.parametrize(
    "path",
    [
        "docs/decisions.md",
        "docs/constitution.md",
        "docs/initiative-x/tickets/epic-y/tickets.toml",
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
    ],
)
def test_documentation_only_runs_only_the_documentation_tests(path: str) -> None:
    assert ci_changes.decide([path]) == jobs(python=False, studio=False, contracts=False)


@pytest.mark.parametrize(
    ("path", "studio", "contracts"),
    [
        ("brain/templates/tool.md", False, False),
        ("studio/engine/v1/motor.js", True, False),
        ("studio/AGENTS.md", True, False),
        ("studio/package-lock.json", True, False),
        # The chrome and render tests import helpers from the other test folders.
        ("tests/integration/test_video.py", True, False),
        ("tests/support/studio.py", True, False),
        ("tests/conftest.py", True, False),
        ("src/mcc/studio/api.py", True, True),
        ("src/mcc/AGENTS.md", True, True),
        ("schemas/video.schema.json", False, True),
        ("integrations/elevenlabs/integration.yaml", False, True),
        (".agents/skills/mcc-x/SKILL.md", False, True),
        (".claude/skills/mcc-x", False, True),
        ("skills-lock.json", False, True),
        ("scripts/check_pr.py", False, True),
    ],
)
def test_each_part_runs_when_it_changes(path: str, studio: bool, contracts: bool) -> None:
    assert ci_changes.decide([path]) == jobs(True, studio, contracts)


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        ".github/pull_request_template.md",
        "Makefile",
        "pyproject.toml",
        "uv.lock",
        "package.json",
        "factory.yml",
        "lefthook.yml",
        ".claude/hooks/git_guard.py",
        "scripts/ci_changes.py",
        "scripts/check_gate.py",
        "docs/script.py",
        "docs",
        "docsx/a.md",
        "nuevo/archivo.md",
        "OTRO.md",
        "src",
    ],
)
def test_what_the_rules_do_not_know_runs_everything(path: str) -> None:
    assert ci_changes.decide([path]) == jobs(True, True, True)


def test_one_path_of_code_among_documentation_counts() -> None:
    assert ci_changes.decide(["README.md", "src/mcc/a.py", "docs/a.md"]) == jobs(True, True, True)


def test_an_empty_list_runs_everything() -> None:
    assert ci_changes.decide([]) == ALL


def git(repo: Path, *args: str) -> str:
    # A hook, such as `pre-push`, sets GIT_DIR: it would point these commands at this repository.
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return done.stdout.strip()


def commit(repo: Path, path: str, text: str = "x") -> str:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text, "utf-8")
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", path)
    return git(repo, "rev-parse", "HEAD")


def run(repo: Path, event: str, base: str, head: str) -> dict[str, bool]:
    output = repo.parent / "output"
    output.unlink(missing_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "CI_EVENT": event,
        "CI_BASE": base,
        "CI_HEAD": head,
        "GITHUB_OUTPUT": str(output),
    }
    subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=env, check=True, timeout=30)
    lines = output.read_text("utf-8").splitlines()
    assert all(line.partition("=")[2] in ("true", "false") for line in lines)
    return {line.partition("=")[0]: line.endswith("=true") for line in lines}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    commit(folder, "src/code.py", "print()\n" * 20)
    return folder


def test_only_what_the_pull_request_changes_counts(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "work")
    head = commit(repo, "docs/a.md")
    git(repo, "switch", "-q", "main")
    # Main moved on: its changes are not the changes of the pull request.
    base = commit(repo, "src/other.py")

    assert run(repo, "pull_request", base, head) == jobs(False, False, False)


def test_moving_code_into_the_documentation_counts_the_old_path(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    (repo / "docs").mkdir()
    git(repo, "mv", "src/code.py", "docs/code.md")
    git(repo, "commit", "-q", "-m", "move")

    assert run(repo, "pull_request", base, git(repo, "rev-parse", "HEAD")) == jobs(True, True, True)


@pytest.mark.parametrize("event", ["workflow_dispatch", "push", "", "pull_request_target"])
def test_any_other_event_runs_everything(repo: Path, event: str) -> None:
    head = git(repo, "rev-parse", "HEAD")

    assert run(repo, event, head, commit(repo, "docs/a.md")) == ALL


@pytest.mark.parametrize("base", ["", "0" * 40, "no-existe", "--output=/dev/null"])
def test_a_range_that_cannot_be_read_runs_everything(repo: Path, base: str) -> None:
    assert run(repo, "pull_request", base, git(repo, "rev-parse", "HEAD")) == ALL


def test_a_pull_request_without_changes_runs_everything(repo: Path) -> None:
    head = git(repo, "rev-parse", "HEAD")

    assert run(repo, "pull_request", head, head) == ALL


def test_without_an_output_file_the_job_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)

    assert ci_changes.main() == 1


def ci() -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    return loaded


def test_the_changes_job_publishes_what_the_script_decides() -> None:
    job = ci()["jobs"]["changes"]
    checkout, step = job["steps"]

    assert "if" not in job and "needs" not in job
    assert checkout == {"uses": "actions/checkout@v5", "with": {"fetch-depth": 0}}
    assert step["id"] == "changes"
    assert step["run"] == "python3 scripts/ci_changes.py"
    assert step["env"] == {
        "CI_EVENT": "${{ github.event_name }}",
        "CI_BASE": "${{ github.event.pull_request.base.sha }}",
        "CI_HEAD": "${{ github.event.pull_request.head.sha }}",
    }
    assert job["outputs"] == {
        name: "${{ steps.changes.outputs." + name + " }}" for name in ci_changes.OUTPUTS
    }


@pytest.mark.parametrize("name", ci_changes.OUTPUTS)
def test_each_optional_job_runs_unless_changes_says_false(name: str) -> None:
    job = ci()["jobs"][name]

    assert job["needs"] == "changes"
    assert job["if"] == "${{ needs.changes.outputs." + name + " != 'false' }}"


@pytest.mark.parametrize("name", ["changes", "media-guard", "security", "pr-policy"])
def test_the_guards_always_run(name: str) -> None:
    job = ci()["jobs"][name]

    assert "if" not in job and "needs" not in job


def test_the_documentation_job_runs_the_tests_that_read_the_documentation() -> None:
    commands = [step["run"] for step in ci()["jobs"]["docs"]["steps"] if "run" in step]

    assert commands == ["uv run --locked pytest " + " ".join(DOC_TESTS)]


def test_no_other_test_reads_the_documentation() -> None:
    # A new test that reads it must join the documentation job, or documentation changes can
    # break it unseen.
    reads = re.compile(
        r'ROOT / "(docs|README\.md|AGENTS\.md|CLAUDE\.md)|"docs/initiative-content-creator'
    )
    found = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "tests").rglob("*.py")
        if reads.search(path.read_text("utf-8"))
    }

    # `test_skills_lint` only uses `docs/` as a working directory; `test_ci_changes` is this one.
    found -= {"tests/integration/test_skills_lint.py", "tests/unit/test_ci_changes.py"}
    assert found == set(DOC_TESTS)
