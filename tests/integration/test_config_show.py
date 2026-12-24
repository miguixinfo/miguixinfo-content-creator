"""E02-REQ-04, INV-2, INV-3 and INV-11.8: `mcc` only works with a valid store outside git.

Every case runs the real `mcc` with a HOME of its own inside `tmp_path`.
"""

import json
import os
import subprocess
import sysconfig
import tempfile
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]
MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
WORK_DIRS = ("MCC_STATE_DIR", "MCC_CACHE_DIR", "MCC_SCRATCH_DIR")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


@pytest.fixture
def store(tmp_path: Path) -> Path:
    folder = tmp_path / "store"
    folder.mkdir()
    return folder


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    (folder / "media" / "deep").mkdir(parents=True)
    return folder


def mcc(home: Path, *args: str, **variables: str) -> subprocess.CompletedProcess[str]:
    return mcc_in(home, home, *args, **variables)


def mcc_in(cwd: Path, home: Path, *args: str, **variables: str) -> subprocess.CompletedProcess[str]:
    env = {
        name: value for name, value in os.environ.items() if not name.startswith(("MCC_", "XDG_"))
    }
    (home.parent / "temp").mkdir(exist_ok=True)
    env |= {"HOME": str(home), "TMPDIR": str(home.parent / "temp")} | variables
    return subprocess.run(
        [MCC, *args],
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
    return document


def show(home: Path, *args: str, **variables: str) -> tuple[int, dict[str, Any]]:
    result = mcc(home, "config", "show", *args, **variables)
    return result.returncode, envelope(result)


def tree(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*")}


def assert_rejected(tmp_path: Path, code: str, home: Path, **variables: str) -> dict[str, Any]:
    """Exit 3 with `code`, and nothing created or changed anywhere (E02-REQ-04.1)."""
    (tmp_path / "temp").mkdir(exist_ok=True)
    before = tree(tmp_path)
    exit_code, document = show(home, **variables)
    assert exit_code == 3
    assert document["error"]["code"] == code
    assert tree(tmp_path) == before
    error: dict[str, Any] = document["error"]
    return error


def test_a_valid_store_is_accepted(home: Path, store: Path) -> None:
    exit_code, document = show(home, MCC_CONTENT_ROOT=str(store))

    assert exit_code == 0
    assert document["command"] == "config show"
    assert document["data"]["settings"]["content_root"] == {
        "value": str(store),
        "source": "env",
        "variable": "MCC_CONTENT_ROOT",
    }
    assert tree(store) == set()


@pytest.mark.parametrize("variables", [{}, {"MCC_CONTENT_ROOT": ""}])
def test_without_the_variable_no_path_is_assumed(
    tmp_path: Path, home: Path, variables: dict[str, str]
) -> None:
    assert_rejected(tmp_path, "CONTENT_ROOT_MISSING", home, **variables)


def test_a_folder_that_does_not_exist(tmp_path: Path, home: Path) -> None:
    missing = tmp_path / "nowhere"

    error = assert_rejected(tmp_path, "CONTENT_ROOT_NOT_FOUND", home, MCC_CONTENT_ROOT=str(missing))

    assert error["details"]["path"] == str(missing)


def test_a_file_is_not_a_store(tmp_path: Path, home: Path) -> None:
    file = tmp_path / "file"
    file.write_text("x", encoding="utf-8")

    assert_rejected(tmp_path, "CONTENT_ROOT_NOT_FOUND", home, MCC_CONTENT_ROOT=str(file))


def test_a_read_only_folder(tmp_path: Path, home: Path, store: Path) -> None:
    store.chmod(0o555)
    try:
        assert_rejected(tmp_path, "CONTENT_ROOT_NOT_WRITABLE", home, MCC_CONTENT_ROOT=str(store))
    finally:
        store.chmod(0o755)


@pytest.mark.parametrize("path", [".", "media", "media/deep", "media/not-yet"])
def test_a_folder_of_a_repository_is_rejected_naming_the_ancestor(
    tmp_path: Path, home: Path, repo: Path, path: str
) -> None:
    error = assert_rejected(
        tmp_path, "CONTENT_ROOT_IN_GIT", home, MCC_CONTENT_ROOT=str(repo / path)
    )

    assert error["details"]["git_ancestor"] == str(repo.resolve())
    assert str(repo.resolve()) in error["message"]


def test_git_as_a_file_counts_too(tmp_path: Path, home: Path) -> None:
    worktree = tmp_path / "worktree"
    (worktree / "store").mkdir(parents=True)
    (worktree / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")

    error = assert_rejected(
        tmp_path, "CONTENT_ROOT_IN_GIT", home, MCC_CONTENT_ROOT=str(worktree / "store")
    )

    assert error["details"]["git_ancestor"] == str(worktree.resolve())


def test_a_symbolic_link_into_a_repository(tmp_path: Path, home: Path, repo: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(repo / "media")

    assert_rejected(tmp_path, "CONTENT_ROOT_IN_GIT", home, MCC_CONTENT_ROOT=str(link))


def test_a_folder_of_this_repository(home: Path) -> None:
    before = tree(ROOT / "tests" / "fixtures")

    exit_code, document = show(home, MCC_CONTENT_ROOT=str(ROOT / "tests" / "fixtures"))

    assert exit_code == 3
    assert document["error"]["code"] == "CONTENT_ROOT_IN_GIT"
    assert tree(ROOT / "tests" / "fixtures") == before


@pytest.mark.parametrize("path", [ROOT.parent, Path("/")])
def test_a_folder_that_holds_this_repository(home: Path, path: Path) -> None:
    exit_code, document = show(home, MCC_CONTENT_ROOT=str(path))

    assert exit_code == 3
    assert document["error"]["code"] == "CONTENT_ROOT_IN_GIT"


@pytest.mark.parametrize("variable", WORK_DIRS)
def test_a_work_folder_inside_git_is_rejected_naming_the_variable(
    tmp_path: Path, home: Path, store: Path, repo: Path, variable: str
) -> None:
    error = assert_rejected(
        tmp_path,
        "CONTENT_ROOT_IN_GIT",
        home,
        MCC_CONTENT_ROOT=str(store),
        **{variable: str(repo / "work")},
    )

    assert error["details"]["variable"] == variable
    assert variable in error["message"]


def test_a_home_kept_in_git_rejects_the_default_work_folders(
    tmp_path: Path, home: Path, store: Path
) -> None:
    (home / ".git").mkdir()

    error = assert_rejected(tmp_path, "CONTENT_ROOT_IN_GIT", home, MCC_CONTENT_ROOT=str(store))

    assert error["details"]["git_ancestor"] == str(home.resolve())


def test_option_beats_environment_beats_file_beats_default(
    tmp_path: Path, home: Path, store: Path
) -> None:
    folders = {name: tmp_path / name for name in ("option", "env", "file")}
    for folder in folders.values():
        folder.mkdir()
    config = home / ".config" / "mcc" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(
        f'content_root = "{folders["file"]}"\nhost_role = "cloud"\n', encoding="utf-8"
    )

    def root(*args: str, **variables: str) -> tuple[str, str]:
        exit_code, document = show(home, *args, **variables)
        assert exit_code == 0
        setting = document["data"]["settings"]["content_root"]
        return setting["value"], setting["source"]

    env = {"MCC_CONTENT_ROOT": str(folders["env"])}
    assert root("--content-root", str(folders["option"]), **env) == (
        str(folders["option"]),
        "option",
    )
    assert root(**env) == (str(folders["env"]), "env")
    assert root() == (str(folders["file"]), "file")
    settings = show(home)[1]["data"]["settings"]
    assert (settings["host_role"]["value"], settings["host_role"]["source"]) == ("cloud", "file")
    assert settings["credentials_mode"]["source"] == "default"


def test_every_setting_has_an_option(tmp_path: Path, home: Path, store: Path) -> None:
    options = {
        "content_root": str(store),
        "host_role": "cloud",
        "host_id": "mac-mini",
        "credentials_mode": "proxy",
        "state_dir": str(tmp_path / "state"),
        "cache_dir": str(tmp_path / "cache"),
        "scratch_dir": str(tmp_path / "scratch"),
        "chrome_path": "/opt/chrome",
    }
    args = [
        part for key, value in options.items() for part in (f"--{key.replace('_', '-')}", value)
    ]

    exit_code, document = show(home, *args)

    assert exit_code == 0
    settings = document["data"]["settings"]
    assert {key: entry["value"] for key, entry in settings.items()} == options
    assert {entry["source"] for entry in settings.values()} == {"option"}


def test_defaults(home: Path, store: Path) -> None:
    settings = show(home, MCC_CONTENT_ROOT=str(store))[1]["data"]["settings"]

    values = {key: entry["value"] for key, entry in settings.items()}
    assert values["host_role"] == "local"
    assert values["credentials_mode"] == "keychain"
    assert values["chrome_path"] is None
    for key in ("state_dir", "cache_dir", "scratch_dir"):
        assert settings[key]["source"] == "default"
        assert Path(values[key]).is_relative_to(home.parent)


@pytest.mark.parametrize(
    "content", ["content_root = \n", "content_root = 3\n", 'host_role = "nube"\n']
)
def test_an_invalid_config_file_is_named(
    tmp_path: Path, home: Path, store: Path, content: str
) -> None:
    config = home / ".config" / "mcc" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(content, encoding="utf-8")

    error = assert_rejected(tmp_path, "CONFIG_INVALID", home, MCC_CONTENT_ROOT=str(store))

    assert error["details"]["path"] == str(config)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("MCC_HOST_ROLE", "nube"),
        ("MCC_CREDENTIALS_MODE", "none"),
        ("MCC_HOST_ID", "../../x"),
    ],
)
def test_an_invalid_value_is_rejected_wherever_it_comes_from(
    tmp_path: Path, home: Path, store: Path, variable: str, value: str
) -> None:
    error = assert_rejected(
        tmp_path,
        "CONFIG_INVALID",
        home,
        MCC_CONTENT_ROOT=str(store),
        **{variable: value},
    )

    assert error["details"] == {"variable": variable, "source": "env"}


@pytest.mark.parametrize("args", [["config", "show"], ["config", "show", "--human"]])
def test_a_secret_is_present_but_never_shown(home: Path, store: Path, args: list[str]) -> None:
    secret = "s3cr3t-value-1234"

    for root in (str(store), ""):  # also when the command fails
        result = mcc(home, *args, MCC_CONTENT_ROOT=root, MCC_SECRET_X=secret)

        assert "MCC_SECRET_X" in result.stdout
        assert secret not in result.stdout + result.stderr


def test_secrets_are_reported_as_present(home: Path, store: Path) -> None:
    document = show(home, MCC_CONTENT_ROOT=str(store), MCC_SECRET_X="v")[1]

    assert document["data"]["secrets"] == [{"variable": "MCC_SECRET_X", "present": True}]


def test_the_host_is_identified_once(tmp_path: Path, home: Path, store: Path) -> None:
    state = tmp_path / "state"
    variables = {"MCC_CONTENT_ROOT": str(store), "MCC_STATE_DIR": str(state)}

    first = show(home, **variables)[1]["data"]
    second = show(home, **variables)[1]["data"]

    identifier = first["settings"]["host_id"]["value"]
    assert identifier
    assert second["settings"]["host_id"]["value"] == identifier
    assert (first["changed"], second["changed"]) == (True, False)
    assert (state / "host-id").read_text(encoding="utf-8").strip() == identifier


def test_a_state_folder_that_cannot_be_used(tmp_path: Path, home: Path, store: Path) -> None:
    state = tmp_path / "state"
    state.write_text("x", encoding="utf-8")

    error = assert_rejected(
        tmp_path,
        "WORK_DIR_NOT_USABLE",
        home,
        MCC_CONTENT_ROOT=str(store),
        MCC_STATE_DIR=str(state),
    )

    assert error["details"]["variable"] == "MCC_STATE_DIR"


def test_a_rejected_store_still_says_where_each_value_comes_from(home: Path, repo: Path) -> None:
    document = show(home, MCC_CONTENT_ROOT=str(repo))[1]

    assert document["data"]["settings"]["content_root"]["source"] == "env"
    assert document["data"]["changed"] is False


def test_human_names_every_value_and_its_origin(home: Path, store: Path) -> None:
    result = mcc(home, "config", "show", "--human", MCC_CONTENT_ROOT=str(store))

    assert result.returncode == 0
    assert f"content_root: {store} (env)" in result.stdout


def test_doctor_reports_the_store_without_stopping(home: Path, repo: Path, store: Path) -> None:
    def report(**variables: str) -> dict[str, dict[str, Any]]:
        document = envelope(mcc(home, "doctor", **variables))
        return {check["name"]: check for check in document["data"]["checks"]}

    before = tree(home.parent)
    without = report()
    inside = report(MCC_CONTENT_ROOT=str(repo))
    valid = report(MCC_CONTENT_ROOT=str(store))

    assert without["content-root"]["status"] == "warning"
    assert "CONTENT_ROOT_MISSING" in without["content-root"]["detail"]
    assert "CONTENT_ROOT_IN_GIT" in inside["content-root"]["detail"]
    assert valid["content-root"]["status"] == "ok"
    assert {"uv", "python", "git", "lefthook", "gitleaks", "git-hooks"} <= set(without)
    assert tree(home.parent) - before <= {"temp"}


@pytest.mark.parametrize("args", [["--version"], ["skills", "lint"], ["schema", "export"]])
def test_orders_that_do_not_use_the_store_work_without_it(home: Path, args: list[str]) -> None:
    result = mcc(home, *args)

    assert result.returncode == 0
    envelope(result)


def test_dot_dot_in_a_work_folder_writes_nothing_inside_git(
    tmp_path: Path, home: Path, store: Path, repo: Path
) -> None:
    state = f"{repo}/new/../../state"
    before = tree(repo)

    exit_code, _ = show(home, MCC_CONTENT_ROOT=str(store), MCC_STATE_DIR=state)

    assert exit_code == 0
    assert tree(repo) == before
    assert (tmp_path / "state" / "host-id").is_file()


def test_the_tilde_is_expanded_and_the_checked_path_is_returned(home: Path, repo: Path) -> None:
    (home / "s").mkdir()
    before = tree(repo)

    # From inside a repository: an unexpanded `~/s` would land in git.
    result = mcc_in(
        repo,
        home,
        "config",
        "show",
        MCC_CONTENT_ROOT="~/s",
        MCC_STATE_DIR="~/state",
        MCC_CACHE_DIR="~/cache",
        MCC_SCRATCH_DIR="~/scratch",
    )

    assert result.returncode == 0
    settings = envelope(result)["data"]["settings"]
    real = home.resolve()
    assert settings["content_root"]["value"] == str(real / "s")
    for key, name in (("state_dir", "state"), ("cache_dir", "cache"), ("scratch_dir", "scratch")):
        assert settings[key]["value"] == str(real / name)
    assert (home / "state" / "host-id").is_file()
    assert tree(repo) == before


def test_a_link_and_a_relative_path_are_returned_resolved(
    tmp_path: Path, home: Path, store: Path
) -> None:
    (tmp_path / "link").symlink_to(store)

    document = show(home, MCC_CONTENT_ROOT="../link")[1]

    assert document["data"]["settings"]["content_root"]["value"] == str(store.resolve())


@pytest.mark.parametrize("scratch", [None, "scratch"])
def test_a_temporary_folder_inside_git_is_never_touched(
    tmp_path: Path, home: Path, store: Path, repo: Path, scratch: str | None
) -> None:
    temp = repo / "tmp"
    temp.mkdir()
    os.utime(temp, ns=(0, 0))  # creating and removing a probe file would change it
    variables = {"MCC_CONTENT_ROOT": str(store), "TMPDIR": str(temp)}
    if scratch:
        variables["MCC_SCRATCH_DIR"] = str(tmp_path / scratch)

    exit_code, document = show(home, **variables)

    assert temp.stat().st_mtime_ns == 0
    if scratch:
        assert exit_code == 0
    else:
        assert exit_code == 3
        assert document["error"]["details"]["variable"] == "MCC_SCRATCH_DIR"


@pytest.mark.parametrize(
    ("tmpdir", "expected"), [("/nowhere/temp", "/nowhere/temp/mcc"), ("", "/tmp/mcc")]
)
def test_the_default_scratch_folder_comes_from_tmpdir_without_probing(
    home: Path,
    store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmpdir: str,
    expected: str,
) -> None:
    def no_usable_temporary_folder() -> str:
        raise FileNotFoundError("No usable temporary directory found")

    monkeypatch.setattr(tempfile, "gettempdir", no_usable_temporary_folder)
    for name in [name for name in os.environ if name.startswith(("MCC_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TMPDIR", tmpdir)
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(store))
    monkeypatch.setenv("MCC_STATE_DIR", str(tmp_path / "state"))

    assert execute(create_app(), ["config", "show"]) == 0

    settings = json.loads(capsys.readouterr().out)["data"]["settings"]
    assert settings["scratch_dir"]["value"] == str(Path(expected).resolve())


def mcc_bytes(home: Path, *args: str | bytes, **variables: bytes) -> tuple[int, dict[str, Any]]:
    """Run `mcc` with raw bytes; the output must still be one UTF-8 envelope."""
    env = {
        os.fsencode(name): os.fsencode(value)
        for name, value in os.environ.items()
        if not name.startswith(("MCC_", "XDG_"))
    }
    env |= {b"HOME": os.fsencode(home), b"TMPDIR": os.fsencode(home.parent / "temp")}
    env |= {os.fsencode(name): value for name, value in variables.items()}
    result = subprocess.run([MCC, *args], cwd=home, env=env, capture_output=True, timeout=60)
    document: dict[str, Any] = json.loads(result.stdout.decode("utf-8"))
    # A lone surrogate is not text: strict JSON parsers refuse it.
    json.dumps(document, ensure_ascii=False).encode("utf-8")
    assert_contract(document, result.returncode)
    return result.returncode, document


@pytest.mark.parametrize("variable", ["MCC_CONTENT_ROOT", "MCC_CHROME_PATH", "MCC_SCRATCH_DIR"])
def test_a_value_that_is_not_utf8_is_rejected(home: Path, store: Path, variable: str) -> None:
    variables = {"MCC_CONTENT_ROOT": os.fsencode(store), variable: b"/tmp/\xff"}

    exit_code, document = mcc_bytes(home, "config", "show", **variables)

    assert exit_code == 3
    assert document["error"]["code"] == "CONFIG_INVALID"
    assert document["error"]["details"] == {"variable": variable, "source": "env"}


def test_a_secret_name_that_is_not_utf8_keeps_the_envelope(home: Path, store: Path) -> None:
    exit_code, document = mcc_bytes(
        home, "config", "show", MCC_CONTENT_ROOT=os.fsencode(store), **{"MCC_SECRET_\udcff": b"v"}
    )

    assert exit_code == 0
    assert document["data"]["secrets"] == [{"variable": "MCC_SECRET_\\udcff", "present": True}]


def test_an_argument_that_is_not_utf8_keeps_the_envelope(home: Path) -> None:
    exit_code, document = mcc_bytes(home, "config", "show", b"--\xff")

    assert exit_code == 2
    assert document["error"]["code"] == "USAGE_ERROR"


def test_human_output_survives_a_name_that_is_not_utf8(home: Path, store: Path) -> None:
    env = {os.fsencode(k): os.fsencode(v) for k, v in os.environ.items()}
    env |= {
        b"HOME": os.fsencode(home),
        b"MCC_CONTENT_ROOT": os.fsencode(store),
        b"MCC_SECRET_\xff": b"v",
    }

    result = subprocess.run(
        [MCC, "config", "show", "--human"], cwd=home, env=env, capture_output=True, timeout=60
    )

    assert result.returncode == 0
    assert "MCC_SECRET_\\udcff" in result.stdout.decode("utf-8")
