"""E01-REQ-08: real commits, in a temporary repository with the hooks installed.

`lefthook` comes with the dev dependencies and `gitleaks` from `make gitleaks`.
"""

import os
import random
import shutil
import string
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GITLEAKS = ROOT / ".venv/bin/gitleaks"
TOOLS = ("git", "uv", "sh", "uname", "tr", "sed", "env", "cat", "head", "grep")


@pytest.fixture
def environment(tmp_path: Path) -> dict[str, str]:
    """A PATH with only what the hooks need, and no gitleaks."""
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in TOOLS:
        found = shutil.which(tool)
        assert found, tool
        (tools / tool).symlink_to(found)
    env = {
        name: value
        for name, value in os.environ.items()
        # VIRTUAL_ENV would let `uv run` find the gitleaks of this repository.
        if not name.startswith(("GIT_", "LEFTHOOK", "VIRTUAL_ENV"))
    }
    env |= {"PATH": str(tools), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    for role in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{role}_NAME": "test", f"GIT_{role}_EMAIL": "test@example.invalid"}
    return env


def run(repo: Path, env: dict[str, str], *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120
    )


@pytest.fixture
def repo(tmp_path: Path, environment: dict[str, str]) -> Path:
    path = tmp_path / "repo"
    shutil.copytree(ROOT / "scripts", path / "scripts", ignore=shutil.ignore_patterns("__py*"))
    for name in ("lefthook.yml", ".python-version"):
        shutil.copy(ROOT / name, path)
    (path / ".gitignore").write_text("__pycache__/\n.venv/\n", encoding="utf-8")
    for command in (
        ("git", "init", "--quiet", "--initial-branch=main"),
        ("git", "add", "."),
        ("git", "commit", "--quiet", "-m", "chore: base"),
    ):
        run(path, environment, *command).check_returncode()
    lefthook = shutil.which("lefthook")
    assert lefthook, "ejecuta `uv sync --locked`"
    run(path, environment, lefthook, "install").check_returncode()
    return path


@pytest.fixture
def with_gitleaks(environment: dict[str, str]) -> dict[str, str]:
    assert GITLEAKS.is_file(), "ejecuta `make gitleaks`"
    (Path(environment["PATH"]) / "gitleaks").symlink_to(GITLEAKS)
    return environment


def commit(
    repo: Path, env: dict[str, str], name: str, content: bytes, message: str = "docs: nota"
) -> tuple[bool, str]:
    (repo / name).write_bytes(content)
    run(repo, env, "git", "add", name).check_returncode()
    done = run(repo, env, "git", "commit", "-m", message)
    count = run(repo, env, "git", "rev-list", "--count", "HEAD").stdout.strip()
    assert (done.returncode == 0) == (count == "2")
    return done.returncode == 0, done.stdout + done.stderr


def test_a_clean_commit_is_accepted(repo: Path, with_gitleaks: dict[str, str]) -> None:
    accepted, output = commit(repo, with_gitleaks, "nota.md", b"hola\n")

    assert accepted, output


def test_a_renamed_image_is_rejected_by_name(repo: Path, with_gitleaks: dict[str, str]) -> None:
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    accepted, output = commit(repo, with_gitleaks, "foto.md", png)

    assert not accepted
    assert "foto.md" in output


def test_a_secret_is_rejected_by_name(repo: Path, with_gitleaks: dict[str, str]) -> None:
    # Built here, so that no secret is ever written in the repository.
    letters = random.Random(6).choices(string.ascii_letters + string.digits, k=36)
    token = "ghp_" + "".join(letters)

    accepted, output = commit(repo, with_gitleaks, "clave.md", f"token = {token}\n".encode())

    assert not accepted
    assert "clave.md" in output
    assert token not in output


def test_without_gitleaks_the_commit_is_rejected(repo: Path, environment: dict[str, str]) -> None:
    accepted, output = commit(repo, environment, "nota.md", b"hola\n")

    assert not accepted
    assert "make hooks" in output


def test_a_message_out_of_convention_is_rejected(repo: Path, with_gitleaks: dict[str, str]) -> None:
    accepted, output = commit(repo, with_gitleaks, "nota.md", b"hola\n", message="cambios")

    assert not accepted
    assert "Ejemplo: feat(cli): " in output


def test_the_merge_message_of_git_is_accepted(repo: Path, with_gitleaks: dict[str, str]) -> None:
    def git(*args: str) -> None:
        done = run(repo, with_gitleaks, "git", *args)
        assert done.returncode == 0, done.stdout + done.stderr

    for branch, name in (("other", "a.md"), ("main", "b.md")):
        git("switch", "--quiet", *(["-c"] if branch == "other" else []), branch)
        (repo / name).write_text("x\n", encoding="utf-8")
        git("add", name)
        git("commit", "--quiet", "-m", "docs: x")

    git("merge", "--no-edit", "other")
