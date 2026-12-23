"""E01-REQ-04.13: `make contracts` fails when `schemas/` differs from the code."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_contracts

ROOT = Path(__file__).resolve().parents[2]
MODELS = "src/mcc/shared/adapters/outbound/contract_models.py"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for folder in ("src", "scripts", "schemas"):
        shutil.copytree(
            ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copy(ROOT / "Makefile", tmp_path)
    return tmp_path


def make_contracts(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["make", "contracts", f"PYTHON={sys.executable}"],
        cwd=repo,
        # The copied `mcc` must win over the installed one.
        env={**os.environ, "PYTHONPATH": str(repo / "src")},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_an_unchanged_copy_passes(repo: Path) -> None:
    completed = make_contracts(repo)

    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_a_new_envelope_field_without_export_fails(repo: Path) -> None:
    models = repo / MODELS
    source = models.read_text(encoding="utf-8")
    assert "    command: str\n" in source
    models.write_text(
        source.replace("    command: str\n", "    command: str\n    extra: str\n"),
        encoding="utf-8",
    )

    completed = make_contracts(repo)

    assert completed.returncode != 0
    assert "cli-envelope.schema.json" in completed.stderr


def test_a_broken_own_skill_fails(repo: Path) -> None:
    # Only in the temporary copy: the real `.agents/skills` is never written.
    skill = repo / ".agents" / "skills" / "mcc-rota"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: mcc-rota\n---\n", encoding="utf-8")

    completed = make_contracts(repo)

    assert completed.returncode != 0
    assert "mcc-rota (description)" in completed.stdout


def test_the_committed_schemas_are_up_to_date() -> None:
    assert check_contracts.main([str(ROOT / "schemas")]) == 0


@pytest.mark.parametrize("damage", ["missing", "edited", "leftover"])
def test_every_kind_of_difference_is_named(
    repo: Path, damage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    name = "old.schema.json" if damage == "leftover" else "error-codes.json"
    file = repo / "schemas" / name
    if damage == "missing":
        file.unlink()
    else:
        file.write_text("{}\n", encoding="utf-8")

    assert check_contracts.main([str(repo / "schemas")]) == 1
    assert name in capsys.readouterr().err


def test_wrong_arguments_fail() -> None:
    assert check_contracts.main([]) == 1
