"""E06-REQ-01, 02 and 05: `mcc sync status` end to end, with a folder as the cloud."""

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.integration.test_project import MCC, create, manifest, snapshot, store
from tests.support.contracts import assert_contract
from tests.support.rclone import FakeRclone

__all__ = ["store"]

REMOTE = "mccdrive:contenido"
# In two pieces, so that no scanner takes it for a real one.
KEY = "sk_" + "a1b2c3d4e5f6a7b8c9d0e1f2"


class Cloud:
    """The store, the fake remote and the process that sees both."""

    def __init__(self, store: Path) -> None:
        self.store = store
        base = store.parent
        self.fake = FakeRclone(base / "bin", base / "drive")
        self.home = base / "home"
        self.home.mkdir(exist_ok=True)
        self.path = f"{self.fake.folder}{os.pathsep}{os.environ['PATH']}"
        # What the machine of a test adds to the environment of `mcc`.
        self.extra: dict[str, str] = {}

    def mcc(self, *args: str, store_variable: bool = True) -> subprocess.CompletedProcess[str]:
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("MCC_", "XDG_", "RCLONE_"))
        }
        env |= {
            "HOME": str(self.home),
            "TMPDIR": str(self.home),
            "PATH": self.path,
            "MCC_CONTENT_ROOT": str(self.store),
            "MCC_SECRET_X": "value",
            "RCLONE_EXCLUDE": "*",
        } | self.extra
        if not store_variable:
            del env["MCC_CONTENT_ROOT"]
        return subprocess.run(
            [MCC, *args],
            cwd=self.home,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )

    def run(self, *args: str) -> tuple[int, dict[str, Any]]:
        result = self.mcc(*args)
        document: dict[str, Any] = json.loads(result.stdout)
        assert_contract(document, result.returncode)
        return result.returncode, document

    def status(self, project_id: str = "viajes", *args: str) -> tuple[int, dict[str, Any]]:
        return self.run("sync", "status", "--project", project_id, *args)

    def data(self, project_id: str = "viajes", *args: str) -> dict[str, Any]:
        exit_code, document = self.status(project_id, *args)
        assert exit_code == 0, document
        data: dict[str, Any] = document["data"]
        return data

    def connect(self, project_id: str = "viajes") -> None:
        create(self.store, project_id)
        exit_code, document = self.run("project", "set-sync", project_id, "--remote", REMOTE)
        assert exit_code == 0, document

    def local(self, path: str, content: str | bytes, project_id: str = "viajes") -> Path:
        return write(self.store / "projects" / project_id / path, content)

    def remote(self, path: str, content: str | bytes, project_id: str = "viajes") -> Path:
        return write(self.fake.root / "contenido" / "projects" / project_id / path, content)

    def both(self, path: str, content: str | bytes) -> None:
        self.local(path, content)
        self.remote(path, content)

    def manifest_copied(self, project_id: str = "viajes") -> None:
        """What connecting wrote, the manifest and its history, is already in the cloud."""
        project = self.store / "projects" / project_id
        for file in [project / "project.yaml", *project.glob("events/*.jsonl")]:
            self.remote(file.relative_to(project).as_posix(), file.read_bytes(), project_id)


def write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


@pytest.fixture
def cloud(store: Path) -> Cloud:
    return Cloud(store)


def paths(data: dict[str, Any], group: str) -> dict[str, str]:
    return {item["path"]: item["change"] for item in data[group]}


def excluded(data: dict[str, Any]) -> dict[str, str]:
    return {item["path"]: item["reason"] for item in data["excluded"]}


def codes(document: dict[str, Any]) -> list[str]:
    return [warning["code"] for warning in document["warnings"]]


def test_without_a_remote_nothing_is_asked_of_rclone(cloud: Cloud) -> None:
    create(cloud.store, "viajes")
    # No rclone anywhere: every other order works as before.
    cloud.path = os.environ["PATH"]
    orders: tuple[tuple[str, ...], ...] = (
        ("video", "create", "uno", "--project", "viajes"),
        ("project", "validate", "viajes"),
        ("project", "show", "viajes"),
    )
    for order in orders:
        assert cloud.run(*order)[0] == 0, order
    before = snapshot(cloud.store.parent)

    for args in ((), ("--common",)):
        assert cloud.data("viajes", *args)["configured"] is False
    assert cloud.fake.calls() == []
    assert snapshot(cloud.store.parent) == before


def test_one_case_of_each_kind_and_nothing_is_written(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    cloud.both("same.txt", "equal")
    cloud.local("new-here.txt", "abc")
    cloud.remote("new-there.txt", "abcd")
    cloud.local("changed.txt", "one")
    cloud.remote("changed.txt", "two")
    cloud.local("spend/log.jsonl", "a\nb\n")
    cloud.remote("spend/log.jsonl", "a\n")
    cloud.local("seen-here.txt", "old")
    cloud.remote("seen-here.txt", "new")
    cloud.local("gone-there.txt", "kept")
    base = {
        name: {"sha256": hashlib.sha256(text).hexdigest(), "size_bytes": len(text)}
        for name, text in (("seen-here.txt", b"old"), ("gone-there.txt", b"kept"))
    }
    document = {"schema_version": 1, "revision": 1, "remote": REMOTE, "files": base}
    write(cloud.store / ".mcc" / "sync" / "viajes.json", json.dumps(document))
    state = cloud.home / ".local" / "state"
    state.mkdir(parents=True, exist_ok=True)
    before = snapshot(cloud.store), snapshot(cloud.fake.root), snapshot(cloud.home)

    data = cloud.data()

    assert data["configured"] is True
    assert paths(data, "local_only") == {"new-here.txt": "push", "gone-there.txt": "deleted_remote"}
    assert paths(data, "remote_only") == {"new-there.txt": "pull"}
    assert paths(data, "differs") == {
        "changed.txt": "conflict",
        "seen-here.txt": "pull",
        "spend/log.jsonl": "push",
    }
    assert data["local_only"][1]["local"]["size_bytes"] == 3
    assert data["summary"]["differences"]["push"] == {"files": 2, "bytes": 7}
    assert data["summary"]["excluded"] == {}
    assert (snapshot(cloud.store), snapshot(cloud.fake.root), snapshot(cloud.home)) == before
    assert {call[0] for call in cloud.fake.calls()} <= {"listremotes", "lsjson", "cat"}
    again = cloud.data()
    assert again == data


def test_the_same_output_for_a_person(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("new-here.txt", "abc")

    result = cloud.mcc("sync", "status", "--project", "viajes", "--human")

    assert result.returncode == 0
    assert "new-here.txt" in result.stdout


def test_contents_decide_and_dates_do_not(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    cloud.both("same.txt", "equal")
    os.utime(cloud.local("same.txt", "equal"), (1, 1))
    cloud.local("other.txt", "aaaa")
    other = cloud.remote("other.txt", "bbbb")
    os.utime(other, (1, 1))
    os.utime(cloud.local("other.txt", "aaaa"), (1, 1))

    data = cloud.data()

    assert paths(data, "differs") == {"other.txt": "conflict"}


def test_a_file_without_a_hash_is_read_and_a_repeated_one_is_a_conflict(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    cloud.both("same.bin", "equal")
    cloud.local("other.bin", "aaaa")
    cloud.remote("other.bin", "bbbb")
    cloud.both("twice.bin", "x")
    cloud.fake.configure(no_hash=["same.bin", "other.bin"], twice=["twice.bin"])

    data = cloud.data()

    assert paths(data, "differs") == {
        "other.bin": "conflict",
        "twice.bin": "remote_duplicate",
    }
    assert data["local_only"] == []
    read = [call[-1] for call in cloud.fake.calls() if call[0] == "cat"]
    assert sorted(read) == [f"{REMOTE}/projects/viajes/{n}" for n in ("other.bin", "same.bin")]


def test_a_folder_that_the_cloud_does_not_have_yet(cloud: Cloud) -> None:
    cloud.connect()

    exit_code, document = cloud.status()

    assert exit_code == 0, document
    assert paths(document["data"], "local_only")["project.yaml"] == "push"
    assert "REMOTE_FOLDER_ABSENT" in codes(document)


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        ({"code": 1, "partial": True}, "PROVIDER_UNAVAILABLE"),
        ({"code": 1, "match": "projects/viajes", "stderr": f"oops {KEY}"}, "PROVIDER_UNAVAILABLE"),
        # "Not found" for a folder that its parent does list is a failure, not an empty one.
        ({"code": 3, "match": "projects/viajes"}, "PROVIDER_UNAVAILABLE"),
        ({"code": 3}, "PROVIDER_UNAVAILABLE"),
        ({"code": 1, "stderr": f"invalid_grant {KEY}"}, "AUTH_REJECTED"),
    ],
)
def test_a_listing_that_fails_gives_no_differences(
    cloud: Cloud, failure: dict[str, Any], code: str
) -> None:
    cloud.connect()
    cloud.manifest_copied()
    cloud.fake.configure(fail={"lsjson": failure})

    result = cloud.mcc("sync", "status", "--project", "viajes")

    document = json.loads(result.stdout)
    assert_contract(document, result.returncode)
    assert (result.returncode, document["error"]["code"]) == (8, code), document
    assert document["data"] is None
    assert KEY not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "output",
    [
        "",
        "[",
        "{}",
        "[1]",
        '[{"Path":"a","IsDir":false}]',
        '[{"Path":"a","Size":-1,"IsDir":false}]',
        '[{"Path":1,"Size":1,"IsDir":false}]',
        '[{"Path":"a","Size":1,"IsDir":true}]',
    ],
)
def test_a_listing_that_is_not_understood_is_a_failure(cloud: Cloud, output: str) -> None:
    cloud.connect()
    cloud.fake.configure(output=output)

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE"), document


def test_a_file_that_cannot_be_read_from_the_cloud(cloud: Cloud) -> None:
    cloud.connect()
    cloud.remote("a.bin", "x")
    cloud.fake.configure(no_hash=["a.bin"], fail={"cat": {"code": 1}})

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE")


@pytest.mark.parametrize("kind", ["local", "crypt", "alias", None])
def test_only_drive(cloud: Cloud, kind: str | None) -> None:
    cloud.connect()
    remotes = {"mccdrive": {"type": kind, "root": str(cloud.fake.root)}} if kind else {}
    cloud.fake.configure(remotes=remotes)

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID")
    assert [call[0] for call in cloud.fake.calls()] == ["listremotes"]


@pytest.mark.parametrize("remote", [f"n:{KEY}", ":drive,token=abc:x", "n:a/projects/other"])
def test_a_remote_edited_by_hand_is_checked_again(cloud: Cloud, remote: str) -> None:
    cloud.connect()
    path = manifest(cloud.store, "viajes")
    path.write_text(path.read_text("utf-8").replace(REMOTE, f"'{remote}'"), "utf-8")

    result = cloud.mcc("sync", "status", "--project", "viajes")

    assert result.returncode == 3
    assert json.loads(result.stdout)["error"]["code"] == "SYNC_REMOTE_INVALID"
    assert KEY not in result.stdout + result.stderr
    assert cloud.fake.calls() == []


def test_without_rclone(cloud: Cloud) -> None:
    cloud.connect()
    empty = cloud.store.parent / "empty"
    empty.mkdir()
    cloud.path = str(empty)

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (7, "TOOL_MISSING")


def test_what_is_left_out_on_both_sides(cloud: Cloud, tmp_path: Path) -> None:
    cloud.connect()
    cloud.connect("astro")
    cloud.manifest_copied()
    names = (
        ".mcc/x",
        ".x.tmp",
        ".mcc-add.x",
        "a.sqlite",
        "rclone.conf",
        ".env",
        "library/proxies/a.mp4",
        "library/raw/a.mp4",
        f"{KEY}.txt",
        "events/log (1).jsonl",
    )
    for name in names:
        cloud.local(name, "local")
        cloud.remote(name, "remote")
    cloud.local("videos/20261225-hf-escenas-noruega/script.md", "fine")
    cloud.local("notes.md", f"api_key = {KEY}")
    cloud.remote("notes.md", "other")
    cloud.remote("cloud-notes.txt", f"token: {KEY}")
    cloud.fake.configure(no_hash=["cloud-notes.txt"])
    project = cloud.store / "projects" / "viajes"
    outside = write(tmp_path / "outside" / "secret.txt", "out of the store")
    other = cloud.local("only-astro.txt", "astro", "astro")
    (project / "linked-file").symlink_to(outside)
    (project / "linked-folder").symlink_to(outside.parent)
    (project / "other-project").symlink_to(other.parent)
    cloud.remote("linked-folder/secret.txt", "out of the store")
    cloud.fake.configure(
        extra=[
            {"Path": "../x", "Size": 1, "IsDir": False},
            {"Path": "/abs", "Size": 1, "IsDir": False},
            {"Path": "a\nb", "Size": 1, "IsDir": False},
        ]
    )
    os.mkfifo(project / "pipe")

    result = cloud.mcc("sync", "status", "--project", "viajes")

    assert result.returncode == 0, result.stdout
    data = json.loads(result.stdout)["data"]
    assert KEY not in result.stdout + result.stderr
    assert paths(data, "local_only") == {"videos/20261225-hf-escenas-noruega/script.md": "push"}
    assert (data["remote_only"], data["differs"]) == ([], [])
    reasons = excluded(data)
    assert reasons["linked-file"] == reasons["linked-folder"] == reasons["other-project"] == "link"
    assert reasons["pipe"] == "special_file"
    assert reasons["notes.md"] == reasons["cloud-notes.txt"] == "secret_content"
    assert reasons["library/raw"] == reasons["library/raw/a.mp4"] == "raw"
    assert reasons["library/proxies/a.mp4"] == "proxies"
    assert reasons["../x"] == reasons["/abs"] == reasons["a\nb"] == "unsafe_path"
    assert reasons["rclone.conf"] == "credentials_file"
    assert reasons["[oculto]"] == "secret_name"
    assert sum(data["summary"]["excluded"].values()) == len(data["excluded"])
    assert "CONFLICT_COPY" in codes(json.loads(result.stdout))
    read = [call[-1] for call in cloud.fake.calls() if call[0] == "cat"]
    assert read == [f"{REMOTE}/projects/viajes/cloud-notes.txt"]
    assert not any("astro" in arg for call in cloud.fake.calls() for arg in call)


def test_originals_take_part_when_miguel_says_so(cloud: Cloud) -> None:
    cloud.connect()
    order = ("project", "set-sync", "viajes", "--remote", REMOTE, "--include-raw")
    assert cloud.run(*order, "--source", "Miguel: sí")[0] == 0
    cloud.local("library/raw/a.mp4", "x")

    assert paths(cloud.data(), "local_only")["library/raw/a.mp4"] == "push"


def test_only_the_own_project_is_listed_and_touched(cloud: Cloud) -> None:
    cloud.connect()
    cloud.connect("astro")
    cloud.remote("mine.txt", "a")
    cloud.remote("theirs.txt", "b", "astro")
    other = snapshot(cloud.store / "projects" / "astro")

    data = cloud.data()

    assert paths(data, "remote_only") == {"mine.txt": "pull"}
    assert snapshot(cloud.store / "projects" / "astro") == other
    assert not any("astro" in arg for call in cloud.fake.calls() for arg in call)


def test_the_common_folders_and_the_warning_of_voices(cloud: Cloud) -> None:
    cloud.connect()
    write(cloud.store / "shared" / "voice-cache" / "v.json", f"token: {KEY}")
    write(cloud.store / "accounts" / "a" / "account.yaml", "x: 1")
    write(cloud.fake.root / "contenido" / "accounts" / "b" / "account.yaml", "x: 2")
    write(cloud.store / "PAUSE", "")

    exit_code, document = cloud.status()
    assert exit_code == 0, document
    assert {"COMMON_NOT_SYNCED", "PAUSE_IS_LOCAL"} <= set(codes(document))
    assert "shared/voice-cache/v.json" not in json.dumps(document["data"])

    exit_code, document = cloud.status("viajes", "--common")
    assert exit_code == 0, document
    assert paths(document["data"], "local_only") == {
        "accounts/a/account.yaml": "push",
        "shared/voice-cache/v.json": "push",
    }
    assert paths(document["data"], "remote_only") == {"accounts/b/account.yaml": "pull"}
    assert "COMMON_NOT_SYNCED" not in codes(document)

    voice = write(cloud.fake.root / "contenido" / "shared" / "voice-cache" / "v.json", "other")
    assert "COMMON_NOT_SYNCED" not in codes(cloud.status()[1])
    assert paths(cloud.data("viajes", "--common"), "differs") == {
        "shared/voice-cache/v.json": "kept_both"
    }
    assert voice.read_text() == "other"


def test_a_base_that_cannot_be_read_only_brings_more_conflicts(cloud: Cloud) -> None:
    cloud.connect()
    cloud.local("a.txt", "1")
    cloud.remote("a.txt", "2")
    write(cloud.store / ".mcc" / "sync" / "viajes.json", "{")

    exit_code, document = cloud.status()

    assert exit_code == 0
    assert paths(document["data"], "differs") == {"a.txt": "conflict"}
    assert "SYNC_BASE_IGNORED" in codes(document)


def test_long_lists_come_in_pages(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    for number in range(3):
        cloud.local(f"f{number}.txt", "x")
    cloud.local("a.tmp", "x")
    seen: list[str] = []
    cursor: list[str] = []

    while True:
        data = cloud.data("viajes", "--limit", "3", *cursor)
        seen += [item["path"] for group in ("local_only", "excluded") for item in data[group]]
        assert data["summary"]["differences"]["push"]["files"] == 3
        if data["next_cursor"] is None:
            break
        cursor = ["--cursor", data["next_cursor"]]

    assert seen == ["f0.txt", "f1.txt", "f2.txt", "a.tmp"]
    assert cloud.status("viajes", "--cursor", "x")[0] == 2


def test_rclone_gets_a_minimal_environment(cloud: Cloud) -> None:
    cloud.connect()

    cloud.data()

    for names in cloud.fake.environments():
        assert "RCLONE_EXCLUDE" not in names
        assert not [name for name in names if name.startswith("MCC_")]


def test_doctor_looks_without_touching_the_cloud(cloud: Cloud) -> None:
    cloud.connect()
    settings = write(cloud.fake.folder / "rclone-settings", "")
    settings.chmod(0o600)

    exit_code, document = cloud.run("doctor", "--profile", "sync")

    assert exit_code == 0, document
    assert {c["name"]: c["status"] for c in document["data"]["checks"]} == {
        "rclone": "ok",
        "rclone-config": "ok",
        "sync-remotes": "ok",
    }
    assert {call[0] for call in cloud.fake.calls()} == {"version", "config", "listremotes"}


@pytest.mark.parametrize(
    ("case", "failed"),
    [
        ("old", "rclone"),
        ("readable", "rclone-config"),
        ("inside", "rclone-config"),
        ("absent", "sync-remotes"),
        ("local", "sync-remotes"),
    ],
)
def test_doctor_says_what_is_wrong(cloud: Cloud, case: str, failed: str) -> None:
    cloud.connect()
    settings = write(cloud.fake.folder / "rclone-settings", "")
    settings.chmod(0o644 if case == "readable" else 0o600)
    if case == "old":
        cloud.fake.configure(version="v1.60.0")
    if case == "inside":
        inside = write(cloud.store / "rclone.conf", "")
        inside.chmod(0o600)
        cloud.fake.configure(config_file=str(inside))
    if case in ("absent", "local"):
        remote = {"mccdrive": {"type": "local", "root": str(cloud.fake.root)}}
        cloud.fake.configure(remotes=remote if case == "local" else {})

    exit_code, document = cloud.run("doctor", "--profile", "sync")

    assert (exit_code, document["error"]["code"]) == (7, "TOOL_MISSING")
    assert document["error"]["details"]["missing"] == [failed]


def test_the_totals_say_the_size_of_what_would_be_copied(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    cloud.local("seen-here.txt", "0123456789")
    cloud.remote("seen-here.txt", "x" * 5000)
    cloud.local("changed.txt", "abc")
    cloud.remote("changed.txt", "abcdefg")
    seen = {"sha256": hashlib.sha256(b"0123456789").hexdigest(), "size_bytes": 10}
    document = {"schema_version": 1, "revision": 1, "remote": REMOTE}
    base = document | {"files": {"seen-here.txt": seen}}
    write(cloud.store / ".mcc" / "sync" / "viajes.json", json.dumps(base))

    totals = cloud.data()["summary"]["differences"]

    assert totals["pull"] == {"files": 1, "bytes": 5000}
    assert totals["conflict"] == {"files": 1, "local_bytes": 3, "remote_bytes": 7}
    text = cloud.mcc("sync", "status", "--project", "viajes", "--human").stdout
    assert "3 bytes en local y 7 en la nube" in text


def test_no_name_writes_on_the_terminal(cloud: Cloud) -> None:
    cloud.connect()
    cloud.manifest_copied()
    forged = "a\x1b[2K\nSolo en local:\r\u202egpj.exe\u2028b"
    copy = "a\u202e (1).jsonl"
    cloud.remote("u\u202egpj.txt", "x")
    cloud.remote(f"spend/{copy}", "x")
    cloud.local("l\u2066.tmp", "x")
    cloud.fake.configure(extra=[{"Path": forged, "Size": 1, "IsDir": False}])

    result = cloud.mcc("sync", "status", "--project", "viajes", "--human")

    assert result.returncode == 0, result.stdout
    for char in ("\x1b", "\r", "\u202e", "\u2028", "\u2066"):
        assert char not in result.stdout
    assert result.stdout.count("\nSolo en local:") == 0
    for shown in ("u\\u202egpj.txt", "a\\x1b[2K\\nSolo", "l\\u2066.tmp", "a\\u202e (1).jsonl"):
        assert shown in result.stdout
    assert "CONFLICT_COPY" in result.stdout


def settings_in_the_store(cloud: Cloud) -> Path:
    """The store named only in `config.toml`, and the settings of rclone inside it."""
    config = cloud.home / ".config" / "mcc" / "config.toml"
    write(config, f"content_root = {json.dumps(str(cloud.store))}\n")
    inside = write(cloud.store / "rclone.conf", "")
    inside.chmod(0o600)
    cloud.fake.configure(config_file=str(inside))
    return config


def doctor_without_the_variable(cloud: Cloud) -> dict[str, Any]:
    result = cloud.mcc("doctor", "--profile", "sync", store_variable=False)
    document: dict[str, Any] = json.loads(result.stdout)
    assert_contract(document, result.returncode)
    return document


@pytest.mark.parametrize("projects", ["none", "one invalid"])
def test_doctor_finds_the_store_without_reading_projects(cloud: Cloud, projects: str) -> None:
    if projects == "one invalid":
        cloud.connect()
        manifest(cloud.store, "viajes").write_text("{", "utf-8")
    settings_in_the_store(cloud)

    document = doctor_without_the_variable(cloud)

    assert "rclone-config" in document["error"]["details"]["missing"], document


@pytest.mark.parametrize("content", ["content_root = 'relative'\n", "content_root = 3\n", "["])
def test_doctor_with_a_doubtful_store_is_not_ok(cloud: Cloud, content: str) -> None:
    config = settings_in_the_store(cloud)
    config.write_text(content, "utf-8")

    document = doctor_without_the_variable(cloud)

    error = document["error"]
    broken = error["code"] == "CONFIG_INVALID"
    assert broken or "rclone-config" in error["details"]["missing"], document


def test_doctor_does_not_repeat_what_rclone_says(cloud: Cloud) -> None:
    cloud.connect()
    cloud.fake.configure(version=f"v1.76.1-{KEY}", config_file=f"/nowhere/token={KEY}\x1b[2K")

    for args in ((), ("--human",)):
        result = cloud.mcc("doctor", "--profile", "sync", *args)
        assert KEY not in result.stdout + result.stderr
        assert "\x1b" not in result.stdout

    cloud.fake.configure(version=KEY, config_file="not-a-path " + KEY)
    result = cloud.mcc("doctor", "--profile", "sync")
    assert result.returncode == 7
    assert KEY not in result.stdout + result.stderr


def test_folders_nested_without_end_are_a_clean_failure(cloud: Cloud) -> None:
    cloud.connect()
    folder = cloud.store / "projects" / "viajes"
    made = []
    for _ in range(1100):
        folder = folder / "d"
        folder.mkdir()
        made.append(folder)

    try:
        exit_code, document = cloud.status()
    finally:
        for folder in reversed(made):
            folder.rmdir()

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_FILE_UNREADABLE"), document


def test_a_listing_nested_without_end_is_not_understood(cloud: Cloud) -> None:
    cloud.connect()
    cloud.fake.configure(output="[" * 200_000 + "]" * 200_000)

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (8, "PROVIDER_UNAVAILABLE"), document
