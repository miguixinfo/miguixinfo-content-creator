"""A store with two projects and a repository with `brain/`, for in-process tests."""

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Sandbox:
    store: Path
    repo: Path
    capsys: pytest.CaptureFixture[str]

    def run(self, *args: str) -> tuple[int, dict[str, Any]]:
        self.capsys.readouterr()
        exit_code = execute(create_app(), args)
        document: dict[str, Any] = json.loads(self.capsys.readouterr().out)
        assert_contract(document, exit_code)
        return exit_code, document

    def brain(self, project_id: str) -> Path:
        return self.store / "projects" / project_id / "brain"


def sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    base = tmp_path.resolve()
    store, repo, home = base / "store", base / "repo", base / "home"
    for folder in (store, repo / ".git", home):
        folder.mkdir(parents=True)
    if (ROOT / "brain").is_dir():
        shutil.copytree(ROOT / "brain", repo / "brain")
    else:
        (repo / "brain").mkdir()
    for name in ("MCC_STATE_DIR", "MCC_CACHE_DIR", "MCC_SCRATCH_DIR", "MCC_HOST_ID"):
        monkeypatch.delenv(name, raising=False)
    for name in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TMPDIR", str(home))
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(store))
    monkeypatch.chdir(repo)
    box = Sandbox(store, repo, capsys)
    for project_id in ("viajes", "astro"):
        assert box.run("project", "create", project_id, "--kind", "generated")[0] == 0
    return box


def snapshot(folder: Path) -> dict[str, str]:
    """Every path with the hash of its content, links not followed."""
    return {
        path.relative_to(folder).as_posix(): (
            f"-> {path.readlink()}"
            if path.is_symlink()
            else hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file()
            else ""
        )
        for path in folder.rglob("*")
    }
