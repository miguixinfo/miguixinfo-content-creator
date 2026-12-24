"""AD-2: the `import-linter` contracts of pyproject.toml reject each forbidden import.

Each case runs the real contracts on a temporary copy of the code with one violation.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

LAYERS = "Capas entre módulos"
INNER = "Capas dentro de cada módulo"
DOMAIN = "Dominio puro"
APPLICATION = "Aplicación sin adaptadores"
INBOUND = "Adaptadores de entrada sin adaptadores de salida"
OUTBOUND = "Adaptadores de salida sin adaptadores de entrada"
ADOPTION = "Solo la migración adopta"


def lint(tmp_path: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    shutil.copytree(ROOT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for name, content in files.items():
        file = tmp_path / "src" / "mcc" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        for package in file.parents:
            if package == tmp_path / "src":
                break
            (package / "__init__.py").touch()
        file.write_text(content, encoding="utf-8")
    # The temporary `mcc` must win over the installed one.
    path = os.pathsep.join([str(tmp_path / "src"), str(ROOT)])
    return subprocess.run(
        [str(Path(sys.executable).parent / "lint-imports"), "--no-cache", "--no-logo"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": path, "COLUMNS": "200"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def broken(output: str) -> set[str]:
    return {
        line.removesuffix(" BROKEN").strip()
        for line in output.splitlines()
        if line.endswith(" BROKEN")
    }


def test_the_current_code_keeps_every_contract(tmp_path: Path) -> None:
    completed = lint(tmp_path, {})

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "7 kept, 0 broken" in completed.stdout


@pytest.mark.parametrize(
    ("file", "statement", "contract"),
    [
        # E01-REQ-04.4: a lower or equal row.
        ("shared/probe.py", "import mcc.cli.api", LAYERS),
        # Order inside a module.
        ("shared/domain/probe.py", "from mcc.shared import wiring", INNER),
        ("shared/application/probe.py", "import mcc.shared.api", INNER),
        # E01-REQ-04.6
        ("shared/domain/probe.py", "import httpx", DOMAIN),
        ("shared/domain/probe.py", "from typer import Typer", DOMAIN),
        ("cli/domain/probe.py", "import mcc.shared.api", DOMAIN),
        ("workspace/domain/probe.py", "import yaml", DOMAIN),
        # E01-REQ-04.7
        ("shared/application/probe.py", "import subprocess", APPLICATION),
        ("shared/application/probe.py", "import httpx", APPLICATION),
        ("cli/application/probe.py", "import typer", APPLICATION),
        ("cli/application/probe.py", "import mcc.cli.adapters.outbound", APPLICATION),
        # E01-REQ-04.8
        ("cli/adapters/inbound/probe.py", "import mcc.cli.adapters.outbound", INBOUND),
        ("cli/adapters/outbound/probe.py", "import mcc.cli.adapters.inbound", OUTBOUND),
        # INV-6: only the migration may grant a permission or approve without review.
        ("cli/probe.py", "import mcc.workspace.adoption_api", ADOPTION),
        ("publishing/probe.py", "from mcc.workspace import adoption_api", ADOPTION),
        ("workspace/api.py", "from mcc.workspace import adoption_api", INNER),
    ],
)
def test_a_forbidden_import_breaks_its_contract(
    tmp_path: Path, file: str, statement: str, contract: str
) -> None:
    completed = lint(tmp_path, {file: f"{statement}\n"})

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert contract in broken(completed.stdout), completed.stdout


def test_modules_of_the_same_row_cannot_import_each_other(tmp_path: Path) -> None:
    completed = lint(tmp_path, {"studio/probe.py": "import mcc.editing", "editing/probe.py": ""})

    assert broken(completed.stdout) == {LAYERS}, completed.stdout


def test_a_module_outside_the_rows_breaks_the_layers(tmp_path: Path) -> None:
    completed = lint(tmp_path, {"helpers/probe.py": ""})

    assert LAYERS in broken(completed.stdout), completed.stdout
    assert "mcc.helpers" in completed.stdout


def test_a_pure_domain_passes(tmp_path: Path) -> None:
    content = (
        "import os.path\n"
        "from dataclasses import dataclass\n"
        "from mcc.shared.domain import errors\n"
        "from . import other\n"
    )

    completed = lint(
        tmp_path, {"workspace/domain/probe.py": content, "workspace/domain/other.py": ""}
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
