"""A protected path changes only if the story of the pull request names it."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import protected_paths_guard as guard

ROOT = Path(__file__).resolve().parents[2]
STORY = "docs/tickets/story-probe.md"
FACTORY = """agents:
  max_parallel_stories: 2
  protected_paths:
    - .github/workflows/
    # a comment between items
    - factory.yml  # why
    - pyproject.toml
other: 1
"""
PYPROJECT = '[project]\nversion = "1"\n[tool.importlinter]\nroot_package = "mcc"\n'


def git(root: Path, *args: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    subprocess.run(["git", *identity, "-C", str(root), *args], check=True, capture_output=True)


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")


def merge(root: Path, changes: dict[str, str]) -> Path:
    """A repository whose HEAD is the test merge of a branch with these changes."""
    git(root, "init", "-q", "-b", "main")
    write(root, "factory.yml", FACTORY)
    write(root, "pyproject.toml", PYPROJECT)
    write(root, STORY, "Cambia `.github/workflows/`.\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    git(root, "switch", "-qc", "branch")
    for name, text in changes.items():
        write(root, name, text)
    git(root, "add", ".")
    git(root, "commit", "-qm", "change")
    git(root, "switch", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "-m", "merge", "branch")
    return root


def event(body: str = f"## Historia\n\n`{STORY}`", branch: str = "feat/x") -> dict[str, Any]:
    head = {"ref": branch}
    return {"pull_request": {"body": body, "head": head, "user": {"login": "dependabot[bot]"}}}


def test_the_list_of_the_repository_is_read_like_yaml_does() -> None:
    text = (ROOT / "factory.yml").read_text("utf-8")

    assert guard.protected_paths(text) == yaml.safe_load(text)["agents"]["protected_paths"]
    assert guard.protected_paths(FACTORY) == yaml.safe_load(FACTORY)["agents"]["protected_paths"]


def test_a_path_the_story_names_can_change(tmp_path: Path) -> None:
    root = merge(tmp_path, {".github/workflows/ci.yml": "x", "src/a.py": "x"})

    assert guard.problems(event(), root) == []


@pytest.mark.parametrize("body", [f"`{STORY}`", None, "sin historia", f"<!-- {STORY} -->"])
def test_a_path_no_story_names_is_rejected(tmp_path: Path, body: str | None) -> None:
    root = merge(tmp_path, {"factory.yml": FACTORY + "more: 1\n"})

    [problem] = guard.problems(event(body), root)  # type: ignore[arg-type]
    assert "factory.yml" in problem


def test_freeing_the_path_in_the_same_change_does_not_help(tmp_path: Path) -> None:
    free = FACTORY.replace("    - factory.yml  # why\n", "")

    assert guard.problems(event(), merge(tmp_path, {"factory.yml": free})) != []


@pytest.mark.parametrize(("old", "new", "allowed"), [('"1"', '"2"', True), ("mcc", "x", False)])
def test_only_the_linter_contracts_of_pyproject_are_protected(
    tmp_path: Path, old: str, new: str, allowed: bool
) -> None:
    root = merge(tmp_path, {"pyproject.toml": PYPROJECT.replace(old, new)})

    assert (guard.problems(event(), root) == []) is allowed


def test_a_similar_name_is_not_protected() -> None:
    assert guard.touched(["factory.yml.bak", "docs/factory.yml"], ["factory.yml"]) == []


def test_dependency_robots_are_exempt(tmp_path: Path) -> None:
    root = merge(tmp_path, {"factory.yml": "agents: {}\n"})

    assert guard.problems(event("", "dependabot/uv/x"), root) == []


def test_what_cannot_be_checked_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_EVENT_PATH", "/no/existe")

    assert guard.main() == 1


def test_ci_runs_the_guard_with_the_base_at_hand() -> None:
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text("utf-8"))["jobs"]
    checkout, *rest = jobs["pr-policy"]["steps"]

    assert checkout["with"]["fetch-depth"] == 2
    assert {"run": "python3 -m scripts.protected_paths_guard"} in rest
