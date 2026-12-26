"""Story 9.3: what makes `gate` go red is `make contracts`, on the repository as it is."""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit.test_check_contracts import ROOT, make_contracts


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for folder in ("src", "scripts", "schemas", "integrations", "tests/support", ".agents"):
        shutil.copytree(
            ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copytree(ROOT / ".claude/skills", tmp_path / ".claude/skills", symlinks=True)
    for file in ("Makefile", "skills-lock.json"):
        shutil.copy(ROOT / file, tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def test_the_repository_as_it_is_passes(copy: Path) -> None:
    completed = make_contracts(copy)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Integraciones revisadas: 1." in completed.stdout


def test_an_integration_without_cost_fails_and_is_named(copy: Path) -> None:
    file = copy / "integrations/elevenlabs/integration.yaml"
    lines = file.read_text("utf-8").splitlines(keepends=True)
    file.write_text("".join(x for x in lines if not x.startswith("cost:")), "utf-8")

    completed = make_contracts(copy)

    assert completed.returncode != 0
    assert "integrations/elevenlabs (cost): falta" in completed.stdout
