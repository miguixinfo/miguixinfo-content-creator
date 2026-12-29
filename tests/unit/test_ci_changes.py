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
ALL = {"python": True, "studio": True, "contracts": True, "docs": True, "dashboard": True}
DOC_TESTS = ["tests/unit/test_governance.py", "tests/unit/test_check_pr.py"]


def jobs(python: bool, studio: bool, contracts: bool, dashboard: bool = False) -> dict[str, bool]:
    return {
        "python": python,
        "studio": studio,
        "contracts": contracts,
        "docs": not python,
        "dashboard": dashboard,
    }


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
    # The panel launches `mcc` and its types come from the schemas.
    dashboard = path.startswith(("src/", "schemas/"))

    assert ci_changes.decide([path]) == jobs(True, studio, contracts, dashboard)


@pytest.mark.parametrize(
    "path",
    [
        "dashboard/src/server/app.ts",
        "dashboard/AGENTS.md",
        "dashboard/package-lock.json",
        "Makefile",
        "pyproject.toml",
        "uv.lock",
        ".github/workflows/ci.yml",
        "scripts/ci_changes.py",
        "scripts/check_gate.py",
        "schemas/video.schema.json",
        "src/mcc/cli/wiring.py",
        "a/new/path",
    ],
)
def test_the_panel_is_checked_when_it_may_have_changed(path: str) -> None:
    assert ci_changes.decide([path, "docs/a.md"])["dashboard"] is True


@pytest.mark.parametrize(
    "path",
    [
        "docs/decisions.md",
        "README.md",
        "brain/templates/tool.md",
        "studio/engine/v1/motor.js",
        "tests/unit/test_media_guard.py",
        "integrations/elevenlabs/integration.yaml",
        "scripts/check_pr.py",
        ".agents/skills/mcc-x/SKILL.md",
        "skills-lock.json",
    ],
)
def test_the_panel_is_not_checked_for_what_it_does_not_use(path: str) -> None:
    assert ci_changes.decide([path])["dashboard"] is False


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
    assert ci_changes.decide([path]) == jobs(True, True, True, True)


def test_one_path_of_code_among_documentation_counts() -> None:
    assert ci_changes.decide(["README.md", "src/mcc/a.py", "docs/a.md"]) == jobs(
        True, True, True, True
    )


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


def run(
    repo: Path, event: str = "pull_request", base_ref: str = "main", base: str = "", head: str = ""
) -> dict[str, bool]:
    output = repo.parent / "output"
    output.unlink(missing_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "CI_EVENT": event,
        "CI_BASE_REF": base_ref,
        # The script reads neither: what it compares is the checked out commit.
        "CI_BASE": base,
        "CI_HEAD": head,
        "GITHUB_OUTPUT": str(output),
    }
    subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=env, check=True, timeout=30)
    lines = output.read_text("utf-8").splitlines()
    assert all(line.partition("=")[2] in ("true", "false") for line in lines)
    return {line.partition("=")[0]: line.endswith("=true") for line in lines}


def merge_for_test(repo: Path, branch: str = "work") -> None:
    """Leave checked out what `actions/checkout` does for a pull request: base merged with head."""
    git(repo, "switch", "-q", "--detach", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "test merge", branch)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    commit(folder, "src/code.py", "print()\n" * 20)
    return folder


def documentation_branch(repo: Path) -> str:
    git(repo, "switch", "-q", "-c", "work")
    return commit(repo, "docs/a.md")


def test_only_what_the_pull_request_changes_counts(repo: Path) -> None:
    documentation_branch(repo)
    git(repo, "switch", "-q", "main")
    # Main moved on: its changes are not the changes of the pull request.
    commit(repo, "src/other.py")
    merge_for_test(repo)

    assert run(repo) == jobs(False, False, False)


def test_code_of_main_that_the_merge_would_drop_counts(repo: Path) -> None:
    stale = git(repo, "rev-parse", "HEAD")
    documentation_branch(repo)
    git(repo, "switch", "-q", "main")
    commit(repo, "src/m.py")
    git(repo, "switch", "-q", "work")
    # The branch brings main in and, resolving, loses the file.
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "main")
    git(repo, "rm", "-q", "-f", "src/m.py")
    git(repo, "commit", "-q", "-m", "merge main")
    head = git(repo, "rev-parse", "HEAD")
    merge_for_test(repo)

    assert run(repo, base=stale, head=head) == jobs(True, True, True, True)


def test_moving_code_into_the_documentation_counts_the_old_path(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "work")
    (repo / "docs").mkdir()
    git(repo, "mv", "src/code.py", "docs/code.md")
    git(repo, "commit", "-q", "-m", "move")
    merge_for_test(repo)

    assert run(repo) == jobs(True, True, True, True)


@pytest.mark.parametrize("base_ref", ["", "develop", "Main", "main2", "refs/heads/main"])
def test_a_base_that_is_not_main_runs_everything(repo: Path, base_ref: str) -> None:
    # A green `gate` is kept by the commit: it would count later against main.
    head = documentation_branch(repo)
    base = git(repo, "rev-parse", "main")
    merge_for_test(repo)

    assert run(repo, base_ref=base_ref, base=base, head=head) == ALL


@pytest.mark.parametrize("event", ["workflow_dispatch", "push", "", "pull_request_target"])
def test_any_other_event_runs_everything(repo: Path, event: str) -> None:
    documentation_branch(repo)
    merge_for_test(repo)

    assert run(repo, event) == ALL


def test_a_commit_with_one_parent_runs_everything(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    head = documentation_branch(repo)

    assert run(repo, base=base, head=head) == ALL


def test_a_commit_without_parents_runs_everything(repo: Path) -> None:
    assert run(repo) == ALL


def test_a_commit_with_three_parents_runs_everything(repo: Path) -> None:
    for branch in ("one", "two"):
        git(repo, "switch", "-q", "-c", branch, "main")
        commit(repo, f"docs/{branch}.md")
    git(repo, "switch", "-q", "--detach", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "octopus", "one", "two")

    assert run(repo) == ALL


def test_a_folder_that_is_not_a_repository_runs_everything(tmp_path: Path) -> None:
    folder = tmp_path / "empty"
    folder.mkdir()

    assert run(folder) == ALL


def test_a_merge_without_changes_runs_everything(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "work")
    git(repo, "commit", "-q", "--allow-empty", "-m", "empty")
    merge_for_test(repo)

    assert run(repo) == ALL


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
        "CI_BASE_REF": "${{ github.event.pull_request.base.ref }}",
    }
    assert job["outputs"] == {
        name: "${{ steps.changes.outputs." + name + " }}" for name in ci_changes.OUTPUTS
    }


@pytest.mark.parametrize(
    ("name", "output"),
    [*((name, name) for name in ci_changes.OUTPUTS), ("dashboard-e2e", "dashboard")],
)
def test_each_optional_job_runs_unless_changes_says_false(name: str, output: str) -> None:
    job = ci()["jobs"][name]

    assert job["needs"] == "changes"
    assert job["if"] == "${{ needs.changes.outputs." + output + " != 'false' }}"


def test_the_panel_has_its_two_jobs() -> None:
    frontend = ci()["jobs"]["dashboard"]
    e2e = ci()["jobs"]["dashboard-e2e"]
    studio = ci()["jobs"]["studio"]

    assert frontend["uses"] == (
        "miguixinfo/miguixinfo-software-factory/.github/workflows/frontend-ci.yml@v1"
    )
    assert frontend["with"] == {"working-directory": "dashboard", "node-version": "22"}
    # The same runner, actions and Node as the studio job, its ffmpeg and the Chrome of its
    # image for the browser tests, and nothing else.
    assert e2e["runs-on"] == studio["runs-on"]
    assert e2e["steps"][:3] == studio["steps"][:3]
    ffmpeg = next(step for step in studio["steps"] if "ffmpeg" in step.get("run", ""))
    chrome = next(step for step in studio["steps"] if step.get("run") == "make studio")
    assert e2e["steps"][3:] == [
        ffmpeg,
        {"run": "make dashboard", "env": {"MCC_E2E_CHROME": chrome["env"]["MCC_CHROME_PATH"]}},
    ]


@pytest.mark.parametrize("name", ["changes", "media-guard", "security", "pr-policy"])
def test_the_guards_always_run(name: str) -> None:
    job = ci()["jobs"][name]

    assert "if" not in job and "needs" not in job


def test_the_documentation_job_runs_the_tests_that_read_the_documentation() -> None:
    commands = [step["run"] for step in ci()["jobs"]["docs"]["steps"] if "run" in step]

    # The contracts cost little and also read documentation, such as the skills.
    assert commands == ["uv run --locked pytest " + " ".join(DOC_TESTS), "make contracts"]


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
