"""E01-REQ-12.7 and 12.8: the bootstrap script and the weekly macOS workflow."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "bootstrap.sh"
WORKFLOWS = ROOT / ".github" / "workflows"


def run_bootstrap(
    tmp_path: Path, doctor_exit: int, tools_present: tuple[str, ...] = ("uv", "make", "git", "npm")
) -> tuple[int, list[str]]:
    """Run the script with every tool replaced by a stub that records its call."""
    tools = tmp_path / "tools"
    tools.mkdir()
    calls = tmp_path / "calls"
    for name in tools_present:
        code = f'case "$*" in *doctor*) exit {doctor_exit} ;; esac\n' if name == "uv" else ""
        stub = f'#!/bin/sh\necho "{name} $*" >> "{calls}"\n{code}exit 0\n'
        (tools / name).write_text(stub, encoding="utf-8")
        (tools / name).chmod(0o755)
    dirname = shutil.which("dirname")
    assert dirname
    (tools / "dirname").symlink_to(dirname)
    done = subprocess.run(
        ["/bin/bash", str(SCRIPT)],
        cwd=tmp_path,
        env={"PATH": str(tools), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.returncode, calls.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("doctor_exit", [0, 7])
def test_bootstrap_sets_up_the_hooks_and_ends_with_the_doctor(
    tmp_path: Path, doctor_exit: int
) -> None:
    code, calls = run_bootstrap(tmp_path, doctor_exit)

    assert calls == [
        "make hooks",
        "npm ci --ignore-scripts --prefix studio",
        "uv sync --locked --extra review",
        "uv run --locked python -m scripts.review_model",
        "uv run --locked mcc doctor",
    ]
    assert code == doctor_exit


UV_VERSION = "0.11.32"


def test_without_uv_it_stops_with_pinned_options_and_downloads_nothing(tmp_path: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    calls = tmp_path / "calls"
    for name in ("make", "git", "curl", "wget", "sh"):
        stub = f'#!/bin/sh\necho "{name} $*" >> "{calls}"\nexit 0\n'
        (tools / name).write_text(stub, encoding="utf-8")
        (tools / name).chmod(0o755)
    dirname = shutil.which("dirname")
    assert dirname
    (tools / "dirname").symlink_to(dirname)

    done = subprocess.run(
        ["/bin/bash", str(SCRIPT)],
        cwd=tmp_path,
        env={"PATH": str(tools), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 7
    assert done.stdout == ""
    assert "falta uv" in done.stderr
    assert "brew install uv" in done.stderr
    assert f"pipx install uv=={UV_VERSION}" in done.stderr
    assert f"https://astral.sh/uv/{UV_VERSION}/install.sh" in done.stderr
    assert not calls.exists()


@pytest.mark.parametrize("file", ["scripts/bootstrap.sh", "src/mcc/shared/wiring.py"])
def test_no_remote_code_is_piped_into_a_shell(file: str) -> None:
    text = (ROOT / file).read_text(encoding="utf-8")

    assert not re.search(r"\|\s*(ba|z)?sh\b", text)
    assert "astral.sh/uv/install.sh" not in text


def test_bootstrap_is_executable() -> None:
    assert os.access(SCRIPT, os.X_OK)


def workflow(name: str) -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return loaded


def test_the_macos_suite_runs_weekly_and_by_hand() -> None:
    macos = workflow("macos-weekly.yml")
    # YAML 1.1 reads the key `on` as True.
    triggers = macos[True]
    [job] = macos["jobs"].values()
    orders = [step.get("run", "") for step in job["steps"]]

    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert job["runs-on"].startswith("macos-")
    assert "make gitleaks" in orders
    assert any("pytest" in order for order in orders)
    assert job["timeout-minutes"] == 20


def test_gate_does_not_wait_for_macos() -> None:
    ci = workflow("ci.yml")

    assert "macos" not in yaml.safe_dump(ci["jobs"])


def test_without_npm_the_bootstrap_warns_and_goes_on(tmp_path: Path) -> None:
    code, calls = run_bootstrap(tmp_path, 0, tools_present=("uv", "make", "git"))

    assert code == 0
    assert not any(call.startswith("npm") for call in calls)
