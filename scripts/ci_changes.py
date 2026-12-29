"""Decide which CI jobs a pull request needs (BUG-04 and BUG-05 of bug-ci-cost.md).

Usage: ci_changes.py, with CI_EVENT and CI_BASE_REF in the environment, in the checkout of the
test merge of a pull request. It writes one `name=true|false` line per output to GITHUB_OUTPUT.

What it compares is what would be merged: the test merge against its first parent, the base.
It fails towards running: a path no rule knows, a base other than `main`, a commit that is not
a merge of two parents, a git error, no changes at all or an event other than a pull request
make every output true.
It runs with the runner's Python and the standard library only.
"""

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

# `docs` is the cheap job with the tests that read the documentation. `python` runs them too.
OUTPUTS = ("python", "studio", "contracts", "docs", "dashboard")
CODE = frozenset({"python", "studio", "contracts", "dashboard"})

# Documentation: only these. Any other Markdown file, such as a card of `brain/`, is not.
DOCUMENTS = ("README.md", "AGENTS.md", "CLAUDE.md")
DOCUMENT_SUFFIXES = (".md", ".toml")

# What decides what runs is never narrowed by its own rules.
DECIDERS = ("scripts/ci_changes.py", "scripts/check_gate.py")

# The first prefix that matches wins. A path that none matches runs everything: workflows,
# `Makefile`, `pyproject.toml`, `uv.lock` and whatever is new.
RULES: tuple[tuple[str, frozenset[str]], ...] = (
    ("brain/", frozenset({"python"})),
    ("studio/", frozenset({"python", "studio"})),
    # The chrome and render tests import helpers from the other test folders.
    ("tests/", frozenset({"python", "studio"})),
    ("src/", CODE),
    # The panel generates its types from them.
    ("schemas/", frozenset({"python", "contracts", "dashboard"})),
    ("integrations/", frozenset({"python", "contracts"})),
    ("scripts/", frozenset({"python", "contracts"})),
    (".agents/", frozenset({"python", "contracts"})),
    (".claude/skills/", frozenset({"python", "contracts"})),
    ("skills-lock.json", frozenset({"python", "contracts"})),
)


def needed(path: str) -> frozenset[str]:
    """The code jobs that a change to this path asks for."""
    if path in DOCUMENTS or (path.startswith("docs/") and path.endswith(DOCUMENT_SUFFIXES)):
        return frozenset()
    if path in DECIDERS:
        return CODE
    return next((jobs for prefix, jobs in RULES if path.startswith(prefix)), CODE)


def everything() -> dict[str, bool]:
    return dict.fromkeys(OUTPUTS, True)


def decide(paths: Sequence[str]) -> dict[str, bool]:
    if not paths:
        return everything()
    jobs = frozenset[str]().union(*(needed(path) for path in paths))
    return {name: name in jobs for name in CODE} | {"docs": "python" not in jobs}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def changed_paths() -> list[str]:
    """What merging changes in the base. A rename lists both paths.

    Empty, so that everything runs, if HEAD is not a merge of exactly two parents.
    """
    # The commit and then its parents.
    if len(git("rev-list", "--parents", "-n", "1", "HEAD").split()) != 3:
        print("ci-changes: HEAD no es una fusión de dos padres, se ejecuta todo")
        return []
    diff = git("diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD", "--")
    return [path.decode("utf-8", "surrogateescape") for path in diff.split(b"\x00") if path]


def outputs() -> dict[str, bool]:
    # The checks stay with the commit, but what they skip depends on the base.
    if os.environ.get("CI_EVENT") != "pull_request" or os.environ.get("CI_BASE_REF") != "main":
        return everything()
    try:
        return decide(changed_paths())
    except (OSError, subprocess.SubprocessError) as error:
        print(f"ci-changes: no se pueden leer los cambios, se ejecuta todo: {error}")
        return everything()


def main() -> int:
    target = os.environ.get("GITHUB_OUTPUT", "")
    if not target:
        print("ci-changes: falta GITHUB_OUTPUT", file=sys.stderr)
        return 1
    lines = [f"{name}={'true' if value else 'false'}" for name, value in outputs().items()]
    with Path(target).open("a", encoding="utf-8") as file:
        file.write("".join(f"{line}\n" for line in lines))
    print("ci-changes: " + ", ".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
