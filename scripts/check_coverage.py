"""Require the minimum coverage for lines and for branches, each on its own.

Usage: check_coverage.py REPORT, where REPORT is the JSON report of coverage.py.
"""

import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

MINIMUM = 80
FIGURES = (
    ("líneas", "covered_lines", "num_statements"),
    ("ramas", "covered_branches", "num_branches"),
)


def failures(report: Mapping[str, Any]) -> list[str]:
    totals = report["totals"]
    problems = []
    for name, covered_key, total_key in FIGURES:
        covered, total = totals[covered_key], totals[total_key]
        # Integers, so that exactly the minimum passes.
        if covered * 100 < MINIMUM * total:
            percent = 100 * covered / total
            problems.append(f"cobertura de {name} {percent:.1f} %, mínimo {MINIMUM} %")
    return problems


def main(arguments: Sequence[str]) -> int:
    try:
        (path,) = arguments
        problems = failures(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"coverage: no se puede leer el informe: {error!r}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"coverage: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
