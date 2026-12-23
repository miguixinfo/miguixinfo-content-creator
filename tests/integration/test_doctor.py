"""E01-REQ-12: `mcc doctor` as a real process.

The tools are stubs in a PATH of their own, so no result depends on what the machine has.
Only the hooks cases use the real git of the checkout and the locked lefthook.
"""

import json
import os
import shutil
import socket
import subprocess
import sysconfig
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]
MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
TOOLS = ("uv", "git", "lefthook", "gitleaks")


def stub_path(tmp_path: Path, *tools: str) -> str:
    folder = tmp_path / "stubs"
    folder.mkdir(exist_ok=True)
    for tool in tools:
        (folder / tool).write_text("#!/bin/sh\necho stub 1.0\n", encoding="utf-8")
        (folder / tool).chmod(0o755)
    return str(folder)


def doctor(cwd: Path, path: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {"PATH": path, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        [MCC, "doctor", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def envelope(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(result.stdout)
    assert_contract(document, result.returncode)
    assert document["command"] == "doctor"
    return document


def statuses(document: dict[str, Any]) -> dict[str, str]:
    return {check["name"]: check["status"] for check in document["data"]["checks"]}


def test_without_gitleaks_it_exits_7_and_says_how_to_install_it(tmp_path: Path) -> None:
    result = doctor(tmp_path, stub_path(tmp_path, "uv", "git", "lefthook"))
    document = envelope(result)

    assert result.returncode == 7
    assert document["ok"] is False
    assert document["error"]["code"] == "TOOL_MISSING"
    assert document["error"]["details"]["missing"] == ["gitleaks"]
    assert "make gitleaks" in document["error"]["hint"]
    assert statuses(document)["gitleaks"] == "missing"
    assert statuses(document)["uv"] == "ok"


def test_with_every_tool_it_exits_0(tmp_path: Path) -> None:
    result = doctor(tmp_path, stub_path(tmp_path, *TOOLS))

    assert result.returncode == 0
    assert statuses(envelope(result))["gitleaks"] == "ok"


@pytest.mark.parametrize("tools", [TOOLS, ("uv",)])
def test_human_lists_every_check(tmp_path: Path, tools: tuple[str, ...]) -> None:
    result = doctor(tmp_path, stub_path(tmp_path, *tools), "--human")

    for name in (*TOOLS, "python", "git-hooks"):
        assert name in result.stdout
    assert ("Error [TOOL_MISSING]" in result.stdout) is (result.returncode == 7)


def test_profile_core_runs_and_an_unknown_one_is_wrong_usage(tmp_path: Path) -> None:
    path = stub_path(tmp_path, *TOOLS)

    core = doctor(tmp_path, path, "--profile", "core")
    unknown = doctor(tmp_path, path, "--profile", "no-existe")

    assert core.returncode == 0
    assert envelope(core)["data"]["profile"] == "core"
    assert unknown.returncode == 2
    assert envelope(unknown)["error"]["code"] == "USAGE_ERROR"


def test_without_network_the_result_is_the_same(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", stub_path(tmp_path, *TOOLS))

    def report() -> tuple[int, Any]:
        code = execute(create_app(), ["doctor"])
        return code, json.loads(capsys.readouterr().out)["data"]

    online = report()

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("doctor tried to use the network")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    assert report() == online
    assert online[0] == 0


@pytest.mark.parametrize("folder", [".", "docs/deep"])
def test_the_pinned_tools_of_the_repository_are_found_from_any_folder(
    tmp_path: Path, folder: str
) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    local = repo / ".venv" / "bin"
    local.mkdir(parents=True)
    for tool in ("lefthook", "gitleaks"):
        (local / tool).write_text("#!/bin/sh\necho local 1.0\n", encoding="utf-8")
        (local / tool).chmod(0o755)
    cwd = repo / folder
    cwd.mkdir(parents=True, exist_ok=True)

    result = doctor(cwd, stub_path(tmp_path, "uv", "git"))

    found = statuses(envelope(result))
    assert (found["lefthook"], found["gitleaks"]) == ("ok", "ok")


def test_a_repository_without_hooks_warns_with_make_hooks(tmp_path: Path) -> None:
    git = shutil.which("git")
    lefthook = shutil.which("lefthook")
    assert git and lefthook, "ejecuta `uv sync --locked`"
    path = stub_path(tmp_path, "uv", "gitleaks")
    for name, real in (("git", git), ("lefthook", lefthook)):
        (Path(path) / name).symlink_to(real)
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(ROOT / "lefthook.yml", repo)
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run([git, "init", "--quiet"], cwd=repo, env=env, check=True)

    before = doctor(repo, path)
    subprocess.run([lefthook, "install"], cwd=repo, env=env, check=True, capture_output=True)
    after = doctor(repo, path)

    assert before.returncode == 0
    [hooks] = [c for c in envelope(before)["data"]["checks"] if c["name"] == "git-hooks"]
    assert (hooks["status"], hooks["install"]) == ("warning", "make hooks")
    assert statuses(envelope(after))["git-hooks"] == "ok"
