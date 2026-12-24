"""E01-REQ-08: the programs behind the local hooks, and their configuration."""

import hashlib
import io
import os
import platform
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

from scripts import commit_msg_guard, install_gitleaks, secrets_guard, staged_media_guard

ROOT = Path(__file__).resolve().parents[2]
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for variable in list(os.environ):
        if variable.startswith("GIT_"):
            monkeypatch.delenv(variable)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "--quiet"], check=True, timeout=30)
    return tmp_path


def stage(path: str, content: bytes) -> None:
    Path(path).write_bytes(content)
    subprocess.run(["git", "add", path], check=True, timeout=30)


def test_staged_media_is_rejected_by_name(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stage("foto.md", PNG)

    assert staged_media_guard.main() == 1
    assert "foto.md (preparado): medio" in capsys.readouterr().err


def test_staged_text_passes_even_with_media_left_unstaged(repo: Path) -> None:
    stage("nota.md", b"hola\n")
    Path("foto.md").write_bytes(PNG)

    assert staged_media_guard.main() == 0


def test_a_staged_check_that_cannot_run_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "missing"))

    assert staged_media_guard.main() == 1


def test_missing_gitleaks_fails_with_instructions(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PATH", "")

    assert secrets_guard.main() == 1
    assert "make hooks" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("feat: algo\n", 0),
        ("fix(cli)!: algo\n\ncuerpo\n", 0),
        ("# comentario\n\ndocs: algo\n", 0),
        ('Revert "feat: algo"\n', 0),
        ("cambios\n", 1),
        ("feat:sin espacio\n", 1),
        ("Merge branch 'x'\n", 1),
        ("", 1),
    ],
)
def test_the_commit_message_follows_conventional_commits(
    message: str, expected: int, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Path("MSG").write_text(message, encoding="utf-8")

    assert commit_msg_guard.main(["MSG"]) == expected
    if expected:
        assert "Ejemplo: feat(cli): " in capsys.readouterr().err


def release(monkeypatch: pytest.MonkeyPatch, checksum: str | None = None) -> bytes:
    """A fake release for this platform, pinned in place of the real one."""
    script = f"#!/bin/sh\necho {install_gitleaks.VERSION}\n".encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo("gitleaks")
        info.size = len(script)
        tar.addfile(info, io.BytesIO(script))
    archive = buffer.getvalue()
    key = (platform.system(), platform.machine())
    pinned = ("fake", checksum or hashlib.sha256(archive).hexdigest())
    monkeypatch.setitem(install_gitleaks.RELEASES, key, pinned)
    return archive


def test_the_pinned_release_is_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = release(monkeypatch)
    target = tmp_path / "bin/gitleaks"
    assert not install_gitleaks.installed(target)

    install_gitleaks.install(target, lambda url: archive)

    assert install_gitleaks.installed(target)


def test_a_wrong_checksum_installs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = release(monkeypatch, checksum="0" * 64)

    with pytest.raises(install_gitleaks.InstallError, match="SHA-256"):
        install_gitleaks.install(tmp_path / "gitleaks", lambda url: archive)
    assert not (tmp_path / "gitleaks").exists()


def test_a_failed_download_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def offline(url: str) -> bytes:
        raise OSError("sin red")

    with pytest.raises(install_gitleaks.InstallError, match="sin red"):
        install_gitleaks.install(tmp_path / "gitleaks", offline)
    monkeypatch.setattr(install_gitleaks, "TARGET", tmp_path / "gitleaks")
    monkeypatch.setattr(install_gitleaks, "RELEASES", {})
    assert install_gitleaks.main() == 1
    assert "no hay versión fijada" in capsys.readouterr().err


def test_the_hooks_are_configured_to_fail_closed() -> None:
    config = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))
    commands = config["pre-commit"]["commands"]

    assert config["assert_lefthook_installed"] is True
    assert set(commands) == {"format", "media", "secrets"}
    assert "scripts.staged_media_guard" in commands["media"]["run"]
    assert "scripts.secrets_guard" in commands["secrets"]["run"]
    assert "ruff format" in commands["format"]["run"]
    assert commands["format"]["stage_fixed"] is True
    assert "scripts.commit_msg_guard" in config["commit-msg"]["commands"]["conventional"]["run"]


def test_pre_push_runs_make_check() -> None:
    config = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))

    assert config["pre-push"]["commands"]["check"]["run"].endswith("make check")


def test_make_hooks_installs_everything() -> None:
    lines = (ROOT / "Makefile").read_text(encoding="utf-8").split("\nhooks:\n")[1].split("\n\n")[0]

    assert [line.strip() for line in lines.splitlines()] == [
        "uv sync --locked --inexact",
        "$(MAKE) gitleaks",
        "uv run --locked lefthook install",
    ]
