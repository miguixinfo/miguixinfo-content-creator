import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_coverage

ROOT = Path(__file__).resolve().parents[2]


def report(tmp_path: Path, lines: int, branches: int, total: int = 100) -> Path:
    totals = {
        "num_statements": total,
        "covered_lines": lines,
        "num_branches": total,
        "covered_branches": branches,
    }
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps({"totals": totals}), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("lines", "branches", "named", "not_named"),
    [(90, 70, "ramas", "líneas"), (70, 90, "líneas", "ramas")],
)
def test_each_figure_is_required_on_its_own(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    lines: int,
    branches: int,
    named: str,
    not_named: str,
) -> None:
    assert check_coverage.main([str(report(tmp_path, lines, branches))]) == 1

    error = capsys.readouterr().err
    assert named in error
    assert not_named not in error


def test_both_figures_low_are_both_named(tmp_path: Path) -> None:
    problems = check_coverage.failures(json.loads(report(tmp_path, 10, 10).read_text()))

    assert [problem.split()[2] for problem in problems] == ["líneas", "ramas"]


def test_exactly_the_minimum_passes(tmp_path: Path) -> None:
    assert check_coverage.main([str(report(tmp_path, 80, 80))]) == 0


def test_no_branches_to_cover_passes(tmp_path: Path) -> None:
    assert check_coverage.main([str(report(tmp_path, 0, 0, total=0))]) == 0


@pytest.mark.parametrize(
    "content",
    [None, "", "no es json", "[]", "{}", '{"totals": {"num_statements": 1, "covered_lines": 1}}'],
)
def test_an_unreadable_report_fails(tmp_path: Path, content: str | None) -> None:
    path = tmp_path / "coverage.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert check_coverage.main([str(path)]) == 1


def test_no_report_argument_fails() -> None:
    assert check_coverage.main([]) == 1


def test_the_program_exit_code(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_coverage.py"), str(report(tmp_path, 1, 1))],
        capture_output=True,
        timeout=30,
    )

    assert completed.returncode == 1
