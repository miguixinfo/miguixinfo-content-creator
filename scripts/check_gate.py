"""Fail closed: `gate` passes only when every CI job ran and succeeded.

Usage: check_gate.py JOB [JOB ...], with the `needs` context as JSON in NEEDS_JSON.
It runs with the runner's Python and the standard library only.
"""

import json
import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

GATE = "gate"


def failures(needs: Mapping[str, Any], required: Sequence[str]) -> list[str]:
    problems = [f"{job}: no se ha ejecutado" for job in required if job not in needs]
    for job, info in needs.items():
        result = info.get("result") if isinstance(info, Mapping) else None
        if result != "success":
            problems.append(f"{job}: {result}")
    return problems


def undeclared_jobs(workflow: Mapping[str, Any]) -> list[str]:
    """Jobs of the workflow that `gate` does not both wait for and require."""
    jobs = workflow["jobs"]
    gate = jobs[GATE]
    needs = gate.get("needs", [])
    needed = {needs} if isinstance(needs, str) else set(needs)
    required: set[str] = set()
    for step in gate.get("steps", []):
        words = step.get("run", "").split()
        for position, word in enumerate(words):
            if word.endswith("check_gate.py"):
                required.update(words[position + 1 :])
    return [job for job in jobs if job != GATE and job not in needed & required]


def main(required: Sequence[str]) -> int:
    try:
        needs = json.loads(os.environ.get("NEEDS_JSON", ""))
    except json.JSONDecodeError:
        needs = None
    if not required or not isinstance(needs, dict):
        print("gate: faltan los trabajos obligatorios o sus resultados", file=sys.stderr)
        return 1
    problems = failures(needs, required)
    for problem in problems:
        print(f"gate: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
