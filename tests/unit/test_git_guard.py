"""E01-REQ-09: the agent hook denies the shortcuts that skip the guards, and nothing else."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".claude/hooks/git_guard.py"


def load() -> Any:
    spec = importlib.util.spec_from_file_location("git_guard", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load()

DENIED = [
    "git add -f clip.mp4",
    "git add --force .",
    "git add --forc .",
    "git add -Af",
    "git add . -f",
    "git stage -f x",
    "git commit -n -m x",
    "git commit --no-verify",
    "git commit --no-veri -m x",
    "git commit -anm 'feat: x'",
    "git commit -m 'feat: x' --no-verify",
    "cd x && git commit --no-verify",
    "ls; git add -f a",
    "true || git push -f",
    "echo a | git push --force",
    "echo a\ngit push --force origin main",
    "git push -f",
    "git push -uf origin x",
    "git push --force",
    "git push origin +main",
    "git push --force-with-lease --force",
    "git push --no-verify",
    "git merge --no-verify x",
    "git am -n patch",
    "git -C repo -c a=b add -f x",
    "/usr/bin/git add -f x",
    "A=1 git add -f x",
    "sudo -u me git push -f",
    "timeout 30 git push --force",
    "(cd x; git push -f)",
    "echo $(git add -f x)",
    'echo "$(git push -f)"',
    "echo `git push -f`",
    "bash -c 'git push -f'",
    'bash -lc "cd x && git add -f y"',
    "eval 'git push -f'",
    "bash <<EOF\ngit push -f\nEOF",
    "if true; then git add -f x; fi",
    "git push 2>&1 --force",
    "git push \\\n  --force",
    "ls # it's fine\ngit push -f",
    "LEFTHOOK=0 git commit -m x",
    "LEFTHOOK=false git push",
    "A=1 LEFTHOOK=False git commit -m x",
    "export LEFTHOOK=0 && git commit -m x",
    "export LEFTHOOK='false'",
    "LEFTHOOK=0; git commit -m x",
    "env LEFTHOOK=0 git commit -m x",
    "env -i LEFTHOOK=0 make check",
    "LEFTHOOK=0 uv run git commit -m x",
    "LEFTHOOK=0 bash -c 'git commit -m x'",
    "bash -c 'export LEFTHOOK=0; git commit -m x'",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -C repo -c core.hookspath= push",
    "git --config-env=core.hooksPath=EMPTY commit -m x",
    "git --config-env core.hooksPath=EMPTY commit -m x",
    "git config core.hooksPath /dev/null",
    "git config --global core.hooksPath x",
    "git config set core.hooksPath x",
    "git push --mirror",
    "git push --mirr origin",
    "uv run git push -f",
    "uv run --locked git commit --no-verify",
    "git commit $'-n' -m x",
    "git push $'\\x2d-force'",
    'git commit $"--no-verify"',
    "git commit -m $'it\\'s' -n",
]

ALLOWED = [
    "git add archivo.md",
    "git add -- -f",
    "git add -A",
    'git commit -m "docs: usa --force"',
    "git commit -m 'docs: no uses --no-verify ni git add -f'",
    "git commit --message --no-verify",
    "git commit -m -n",
    "git commit -mn",
    "git commit --amend --no-edit",
    "git commit -uno -m x",
    'git commit -m "$(cat <<\'EOF\'\ndocs: x\n\ngit push --force, "--no-verify" (\nEOF\n)"',
    "cat > notes <<EOF\ngit add -f x\nEOF\ngit status",
    "git push",
    "git push -n",
    "git push -u origin feat/x",
    "git push --force-with-lease",
    "git push -o ci.skip-if origin x",
    "git log -n 3",
    "git log --grep=--no-verify",
    "git rm -f x",
    "git checkout -f main",
    "echo 'git add -f x'",
    "grep -rn -- --no-verify .",
    "ls > git && rm -f x",
    "git commit -m $'it\\'s -n'",
    "git commit -m $'feat: x\\n\\ngit push --force'",
    'git commit -m "text with -n"',
    "git add -p",
    "git push --force-with-lease origin feat/x",
    "LEFTHOOK=1 git commit -m x",
    "echo LEFTHOOK=0",
    "git commit -m 'docs: LEFTHOOK=0 y core.hooksPath'",
    "git -c user.name=x commit -m x",
    "git config user.name x",
    "git log --grep=core.hooksPath",
    "uv run pytest -n 4",
    "",
]


def hook(stdin: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


def event(command: str, tool: str = "Bash") -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"command": command}})


@pytest.mark.parametrize("command", DENIED)
def test_shortcuts_are_denied(command: str) -> None:
    assert guard.find_problem(command) is not None


@pytest.mark.parametrize("command", ALLOWED)
def test_legitimate_commands_are_allowed(command: str) -> None:
    assert guard.find_problem(command) is None


@pytest.mark.parametrize(
    ("command", "reason", "alternative"),
    [
        ("git add -f x", "git add -f", "Alternativa: `git add <archivo>`"),
        ("git commit --no-verify", "--no-verify", "Alternativa: ejecuta"),
        ("git push -f", "forzada", "Alternativa: integra"),
        ("git push --mirror", "forzada", "Alternativa: integra"),
        ("LEFTHOOK=0 git commit -m x", "desactiva los hooks", "Alternativa: ejecuta"),
        ("git config core.hooksPath x", "desactiva los hooks", "Alternativa: ejecuta"),
    ],
)
def test_the_hook_exits_2_with_reason_and_alternative(
    command: str, reason: str, alternative: str
) -> None:
    done = hook(event(command))

    assert done.returncode == 2
    assert reason in done.stderr
    assert alternative in done.stderr


def test_the_hook_allows_the_rest() -> None:
    assert hook(event("git status")).returncode == 0
    assert hook(event("git push -f", tool="Write")).returncode == 0


@pytest.mark.parametrize("stdin", ["", "not json", "{}", '{"tool_input": {"command": 3}}'])
def test_an_unreadable_event_is_denied(stdin: str) -> None:
    assert hook(stdin).returncode == 2


def test_claude_code_runs_the_hook_before_bash() -> None:
    settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    mine = 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/git_guard.py'
    other = 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/paid_guard.py'

    registered = [
        (entry["matcher"], one["command"])
        for entry in settings["hooks"]["PreToolUse"]
        for one in entry["hooks"]
    ]

    # The whole list: nothing else runs before a tool, and nothing is missing.
    assert registered == [("Bash", mine), ("Bash", other), ("mcp__.*", other)]
    assert all(
        one["type"] == "command" for e in settings["hooks"]["PreToolUse"] for one in e["hooks"]
    )
