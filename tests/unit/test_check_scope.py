import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OWN_CODE = ["src", "tests", "scripts", "integrations"]


def makefile_check() -> list[str]:
    lines = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    start = lines.index("check:") + 1
    return [line.strip() for line in lines[start:] if line.startswith("\t")]


def test_the_python_job_runs_make_check() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    commands = [step["run"] for step in workflow["jobs"]["python"]["steps"] if "run" in step]

    # Story 4.4: ffmpeg is installed for the tests of `mcc.media`, and nothing else is run.
    assert commands == [
        "sudo apt-get update && sudo apt-get install -y --no-install-recommends ffmpeg",
        "make check",
    ]


def test_make_check_runs_every_python_check() -> None:
    paths = " ".join([*OWN_CODE, ".claude/hooks"])

    assert makefile_check() == [
        "uv sync --locked --inexact",
        "$(MAKE) gitleaks",
        "uv run --locked lint-imports --no-cache",
        f"uv run --locked ruff format --check {paths}",
        f"uv run --locked ruff check {paths}",
        "uv run --locked mypy",
        "$(MAKE) contracts",
        "$(MAKE) media-guard",
        "uv run --locked pytest -n auto --dist worksteal --cov --cov-report=term-missing"
        " --cov-report=json:coverage/coverage.json",
        "uv run --locked python scripts/check_coverage.py coverage/coverage.json",
    ]


def test_every_tool_is_limited_to_own_code() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]

    hooks = [".claude/hooks/git_guard.py", ".claude/hooks/paid_guard.py"]
    assert config["mypy"]["files"] == [*OWN_CODE, *hooks]
    assert config["mypy"]["strict"] is True
    assert config["pytest"]["ini_options"]["testpaths"] == ["tests", "integrations"]
    assert config["coverage"]["run"]["source"] == ["src", "scripts"]
    assert config["coverage"]["report"]["fail_under"] == 80
    # Without it the JSON report has no branch figures.
    assert config["coverage"]["run"]["branch"] is True


def test_the_contracts_job_runs_the_contracts_target() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    commands = [step["run"] for step in workflow["jobs"]["contracts"]["steps"] if "run" in step]

    assert commands == ["make contracts"]


def test_the_media_guard_job_gets_the_range_of_the_pull_request() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    checkout, guard = workflow["jobs"]["media-guard"]["steps"]

    assert checkout["with"] == {"fetch-depth": 0}
    assert guard["run"] == "python3 scripts/media_guard.py"
    assert guard["env"] == {
        # Run by hand there is no pull request: it checks origin/main..HEAD.
        "MEDIA_GUARD_EVENT": (
            "${{ github.event_name != 'workflow_dispatch' && github.event_name || '' }}"
        ),
        "MEDIA_GUARD_BASE": "${{ github.event.pull_request.base.sha }}",
        "MEDIA_GUARD_HEAD": "${{ github.event.pull_request.head.sha }}",
    }
    # `gate` never accepts it skipped.
    assert "if" not in workflow["jobs"]["media-guard"]


def test_the_python_job_has_the_history_that_make_check_reads() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))

    assert workflow["jobs"]["python"]["steps"][0]["with"] == {"fetch-depth": 0}


def test_the_security_job_calls_the_factory_workflow() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))

    assert workflow["jobs"]["security"] == {
        "uses": "miguixinfo/miguixinfo-software-factory/.github/workflows/security.yml@v1"
    }
