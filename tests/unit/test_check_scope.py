import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OWN_CODE = ["src", "tests", "scripts"]


def makefile_check() -> list[str]:
    lines = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    start = lines.index("check:") + 1
    return [line.strip() for line in lines[start:] if line.startswith("\t")]


def test_the_python_job_runs_make_check() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    commands = [step["run"] for step in workflow["jobs"]["python"]["steps"] if "run" in step]

    assert commands == ["make check"]


def test_make_check_runs_every_python_check() -> None:
    paths = " ".join(OWN_CODE)

    assert makefile_check() == [
        "uv sync --locked",
        "uv run --locked lint-imports --no-cache",
        f"uv run --locked ruff format --check {paths}",
        f"uv run --locked ruff check {paths}",
        "uv run --locked mypy",
        "$(MAKE) contracts",
        "uv run --locked pytest --cov --cov-report=term-missing"
        " --cov-report=json:coverage/coverage.json",
        "uv run --locked python scripts/check_coverage.py coverage/coverage.json",
    ]


def test_every_tool_is_limited_to_own_code() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]

    assert config["mypy"]["files"] == OWN_CODE
    assert config["mypy"]["strict"] is True
    assert config["pytest"]["ini_options"]["testpaths"] == ["tests"]
    assert config["coverage"]["run"]["source"] == ["src", "scripts"]
    assert config["coverage"]["report"]["fail_under"] == 80
    # Without it the JSON report has no branch figures.
    assert config["coverage"]["run"]["branch"] is True


def test_the_contracts_job_runs_the_contracts_target() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    commands = [step["run"] for step in workflow["jobs"]["contracts"]["steps"] if "run" in step]

    assert commands == ["make contracts"]
