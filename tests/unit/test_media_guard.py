"""The media guard reads content, checks every commit of the range and fails closed.

No media lives in the repository: the byte fixtures are built here and committed only to
temporary repositories.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import media_guard

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "media_guard.py"
PAD = b"\x00" * 16

MEDIA = {
    "mp4": b"\x00\x00\x00\x18ftypisom" + PAD,
    "mov": b"\x00\x00\x00\x14ftypqt  " + PAD,
    "mov-without-ftyp": b"\x00\x00\x00\x08wide\x00\x00\x00\x00mdat",
    "heic": b"\x00\x00\x00\x18ftypheic" + PAD,
    "m4a": b"\x00\x00\x00\x20ftypM4A " + PAD,
    "mkv-webm": b"\x1a\x45\xdf\xa3" + PAD,
    "avi": b"RIFF\x24\x00\x00\x00AVI LIST",
    "wav": b"RIFF\x24\x00\x00\x00WAVEfmt ",
    "webp": b"RIFF\x24\x00\x00\x00WEBPVP8 ",
    "mp3-id3": b"ID3\x04\x00\x00\x00\x00\x00\x00",
    "mp3-frame": b"\xff\xfb\x90\x64" + PAD,
    "aac": b"\xff\xf1\x50\x80" + PAD,
    "flac": b"fLaC\x00\x00\x00\x22" + PAD,
    "ogg": b"OggS\x00\x02" + PAD,
    "mpeg": b"\x00\x00\x01\xba" + PAD,
    "mpeg-ts": (b"\x47" + b"\x00" * 187) * 3,
    "png": b"\x89PNG\r\n\x1a\n" + PAD,
    "jpg": b"\xff\xd8\xff\xe0" + PAD,
    "gif87": b"GIF87a\x01\x00\x01\x00",
    "gif89-ascii": b"GIF89a;;;;",
    "tiff-le": b"II*\x00" + PAD,
    "tiff-be": b"MM\x00*" + PAD,
    "bmp": b"BM\x3a\x00\x00\x00\x00\x00\x00\x00" + PAD,
    "psd": b"8BPS\x00\x01" + PAD,
    "cube": b'TITLE "x"\nLUT_3D_SIZE 2\n0.0 0.0 0.0\n1.0 1.0 1.0\n',
}
ARCHIVES = {
    "zip": b"PK\x03\x04" + PAD,
    "gzip": b"\x1f\x8b\x08\x00" + PAD,
    "tar": b"a".ljust(257, b"\x00") + b"ustar\x0000" + PAD,
    "7z": b"7z\xbc\xaf\x27\x1c" + PAD,
}
UNKNOWN_BINARY = b"\x00\x01\x02\x03unknown"
MP4 = MEDIA["mp4"]
LFS_POINTER = (
    b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 123456789\n"
)


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(("GIT_", "MEDIA_GUARD_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True, timeout=30
    )
    return done.stdout.strip()


def commit(repo: Path, files: dict[str, bytes | None]) -> str:
    for name, content in files.items():
        path = repo / name
        if content is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    git(repo, "add", "--all", "--force")
    git(repo, "commit", "--quiet", "--allow-empty", "-m", "c")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "--quiet", "--initial-branch=main")
    commit(path, {"README.md": b"base\n"})
    git(path, "switch", "--quiet", "-c", "work")
    monkeypatch.chdir(path)
    return path


def run(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = media_guard.main()
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.mark.parametrize("kind", sorted(MEDIA | ARCHIVES))
def test_each_format_is_recognised_by_content(
    kind: str, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sha = commit(repo, {"notas.txt": (MEDIA | ARCHIVES)[kind]})

    code, output = run(capsys)

    assert code == 1
    assert "notas.txt" in output
    assert sha[:12] in output
    expected = "archivo comprimido" if kind in ARCHIVES else "medio"
    assert expected in output


@pytest.mark.parametrize(
    "content",
    [
        b"# Notes\n",
        "canción\n".encode(),
        b"BM is a note\n",
        b"ID3 tags are metadata\n",
        b"the free tier\n",
        b"Set LUT_3D_SIZE in the header\n",
        b"",
    ],
)
def test_text_passes(content: bytes, repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, {"notes.md": content})

    assert run(capsys)[0] == 0


@pytest.mark.parametrize("content", [UNKNOWN_BINARY, b"latin-1: \xf3\n"])
def test_unknown_binary_outside_the_closed_list_fails(
    content: bytes, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {"data.bin": content})

    code, output = run(capsys)

    assert code == 1
    assert "data.bin" in output
    assert "binario" in output


def test_a_listed_binary_passes(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(media_guard, "ALLOWED_BINARIES", frozenset({"fonts/a.woff2"}))
    commit(repo, {"fonts/a.woff2": UNKNOWN_BINARY})

    assert run(capsys)[0] == 0


def test_the_list_does_not_admit_media(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(media_guard, "ALLOWED_BINARIES", frozenset({"clip.mp4"}))
    commit(repo, {"clip.mp4": MP4})

    assert run(capsys)[0] == 1


@pytest.mark.parametrize(
    ("size", "code"), [(media_guard.MAX_BYTES, 0), (media_guard.MAX_BYTES + 1, 1)]
)
def test_the_size_limit(
    size: int, code: int, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {"big.txt": b"a" * size})

    result, output = run(capsys)

    assert result == code
    assert ("1 MB" in output) == bool(code)


def test_small_media_in_the_fixtures_folder_passes(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {"tests/fixtures/media/clip.mp4": MP4})

    assert run(capsys)[0] == 0


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("tests/fixtures/media/big.mp4", MP4 + b"\x00" * media_guard.MAX_BYTES),
        ("tests/fixtures/media/a.zip", ARCHIVES["zip"]),
        ("tests/fixtures/media/a.bin", UNKNOWN_BINARY),
        ("tests/fixtures/media-other/clip.mp4", MP4),
        ("src/tests/fixtures/media/clip.mp4", MP4),
    ],
)
def test_the_fixtures_exception_is_narrow(
    path: str, content: bytes, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {path: content})

    assert run(capsys)[0] == 1


def test_a_copy_of_a_fixture_elsewhere_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "switch", "--quiet", "main")
    commit(repo, {"tests/fixtures/media/clip.mp4": MP4})
    git(repo, "switch", "--quiet", "-C", "work")
    commit(repo, {"copy.txt": MP4})

    code, output = run(capsys)

    assert code == 1
    assert "copy.txt" in output


@pytest.mark.parametrize(
    "path", ["clip.mp4", "notas.txt", "tests/fixtures/media/clip.mp4", "fonts/a.woff2"]
)
def test_a_git_lfs_pointer_fails_everywhere(
    path: str,
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(media_guard, "ALLOWED_BINARIES", frozenset({"fonts/a.woff2"}))
    sha = commit(repo, {path: LFS_POINTER})

    code, output = run(capsys)

    assert code == 1
    assert path in output
    assert sha[:12] in output
    assert "puntero de Git LFS" in output


def test_a_git_lfs_pointer_added_and_later_deleted_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    added = commit(repo, {"clip.mp4": LFS_POINTER})
    commit(repo, {"clip.mp4": None})

    code, output = run(capsys)

    assert code == 1
    assert added[:12] in output
    assert "puntero de Git LFS" in output


def test_media_added_and_later_deleted_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    added = commit(repo, {"notas.txt": MP4})
    commit(repo, {"notas.txt": None})

    code, output = run(capsys)

    assert code == 1
    assert "notas.txt" in output
    assert added[:12] in output


def test_media_from_a_merged_side_branch_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "switch", "--quiet", "-c", "side")
    added = commit(repo, {"a.txt": MP4})
    commit(repo, {"a.txt": None})
    git(repo, "switch", "--quiet", "work")
    commit(repo, {"b.txt": b"b\n"})
    git(repo, "merge", "--quiet", "--no-ff", "-m", "merge", "side")

    code, output = run(capsys)

    assert code == 1
    assert added[:12] in output


def test_media_introduced_by_a_merge_commit_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "switch", "--quiet", "-c", "side")
    commit(repo, {"a.txt": b"a\n"})
    git(repo, "switch", "--quiet", "work")
    git(repo, "merge", "--quiet", "--no-ff", "--no-commit", "side")
    merged = commit(repo, {"evil.txt": MP4})

    code, output = run(capsys)

    assert code == 1
    assert merged[:12] in output


def test_submodules_fail(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},vendor")
    git(repo, "commit", "--quiet", "-m", "submodule")

    code, output = run(capsys)

    assert code == 1
    assert "submódulo" in output


def test_control_characters_in_a_path_are_escaped(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {"a\n::warning::b.txt": MP4})

    code, output = run(capsys)

    assert code == 1
    assert "\n::warning::" not in output


def test_a_push_to_main_checks_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Outside any repository: nothing at all is read.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MEDIA_GUARD_EVENT", "push")

    code, output = run(capsys)

    assert code == 0
    assert "nada que revisar" in output


def test_a_pull_request_checks_the_given_range(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, {"notas.txt": MP4})
    git(repo, "switch", "--quiet", "main")
    monkeypatch.setenv("MEDIA_GUARD_EVENT", "pull_request")
    monkeypatch.setenv("MEDIA_GUARD_BASE", base)
    monkeypatch.setenv("MEDIA_GUARD_HEAD", head)

    assert run(capsys)[0] == 1


@pytest.mark.parametrize(
    "variables",
    [
        {"MEDIA_GUARD_EVENT": "pull_request"},
        {"MEDIA_GUARD_EVENT": "pull_request", "MEDIA_GUARD_BASE": "main"},
        {"MEDIA_GUARD_EVENT": "pull_request", "MEDIA_GUARD_HEAD": "HEAD"},
        {"MEDIA_GUARD_EVENT": "workflow_dispatch"},
        {"MEDIA_GUARD_BASE": "0" * 40},
        {"MEDIA_GUARD_HEAD": "absent"},
    ],
)
def test_an_unusable_range_fails(
    variables: dict[str, str],
    repo: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    assert run(capsys)[0] == 1


def test_a_shallow_clone_fails_and_says_why(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    commit(repo, {"a.txt": b"a\n"})
    commit(repo, {"b.txt": b"b\n"})
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "--quiet", "--depth=1", "--no-single-branch", repo.as_uri(), str(clone))
    monkeypatch.chdir(clone)

    code, output = run(capsys)

    assert code == 1
    assert "historia recortada" in output


def test_a_missing_object_fails(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, {"a.txt": b"unique\n"})
    oid = git(repo, "rev-parse", "HEAD:a.txt")
    (repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()

    assert run(capsys)[0] == 1


def test_without_origin_main_or_main_it_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "branch", "--quiet", "-D", "main")

    code, output = run(capsys)

    assert code == 1
    assert "origin/main" in output


def test_the_program_runs_with_the_standard_library_only(repo: Path) -> None:
    commit(repo, {"notas.txt": MP4})

    completed = subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPT)], capture_output=True, text=True, timeout=30
    )

    assert completed.returncode == 1
    assert "notas.txt" in completed.stderr
