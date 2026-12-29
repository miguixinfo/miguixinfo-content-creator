"""A pull request touches a protected path only if its story names it (story-common-contract.md).

Usage, in the checkout of the test merge of a pull request: python3 -m scripts.protected_paths_guard

It reads `protected_paths` of `factory.yml` as it is in the base, so a pull request cannot free a
path by editing the list. Of `pyproject.toml` only the contracts of import-linter are protected.
It stops a change nobody asked for; it does not prove who approved the story.
The body is untrusted text: it is read from the event file and never printed.
It runs with the runner's Python and the standard library only.
"""

import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.check_pr import COMMENT, EXEMPT, ROOT, STORY

PYPROJECT = "pyproject.toml"


def protected_paths(factory: str) -> list[str]:
    """The items of `protected_paths`, without a YAML parser."""
    block = re.search(r"^ +protected_paths:[^\n]*\n((?:[ \t]*(?:-|#)[^\n]*\n?)+)", factory, re.M)
    items = re.findall(r"^[ \t]*-[ \t]+([^\s#]+)", block[1], re.M) if block else []
    if not items:
        raise ValueError("factory.yml no declara protected_paths")
    return items


def touched(changed: Sequence[str], protected: Sequence[str]) -> list[str]:
    return [
        path
        for path in protected
        if any(name == path or (path.endswith("/") and name.startswith(path)) for name in changed)
    ]


def linter_contracts(pyproject: str) -> Any:
    return tomllib.loads(pyproject).get("tool", {}).get("importlinter")


def unnamed(paths: Sequence[str], stories: Sequence[str]) -> list[str]:
    """The paths that no story names between backticks."""
    return [path for path in paths if not any(f"`{path}`" in story for story in stories)]


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)
    return done.stdout.decode("utf-8", "surrogateescape")


def problems(event: Mapping[str, Any], root: Path) -> list[str]:
    pull = event["pull_request"]
    branch, author = pull["head"]["ref"], pull["user"]["login"]
    if any(branch.startswith(prefix) and author == robot for prefix, robot in EXEMPT):
        return []
    if len(git(root, "rev-list", "--parents", "-n", "1", "HEAD").split()) != 3:
        raise ValueError("HEAD no es la fusión de prueba de la PR")
    diff = git(root, "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD", "--")
    protected = protected_paths(git(root, "show", "HEAD^1:factory.yml"))
    paths = touched([name for name in diff.split("\0") if name], protected)
    if PYPROJECT in paths:
        base, head = (git(root, "show", f"{commit}:{PYPROJECT}") for commit in ("HEAD^1", "HEAD"))
        if linter_contracts(base) == linter_contracts(head):
            paths.remove(PYPROJECT)
    cited = sorted(set(STORY.findall(COMMENT.sub("", pull["body"] or ""))))
    stories = [(root / name).read_text("utf-8") for name in cited if (root / name).is_file()]
    return [
        f"cambia {path}, que está protegida, y su historia no la nombra"
        for path in unnamed(paths, stories)
    ]


def main() -> int:
    name = os.environ.get("GITHUB_EVENT_NAME", "")
    if name in ("push", "workflow_dispatch"):
        print(f"protected-paths: en un {name} no hay PR, nada que revisar")
        return 0
    try:
        if name != "pull_request":
            raise ValueError(name)
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        found = problems(event, ROOT)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        found = ["no se puede comprobar la PR, así que no se da por buena"]
    for problem in found:
        print(f"protected-paths: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
