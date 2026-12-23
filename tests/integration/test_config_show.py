"""E02-REQ-04, INV-2, INV-3 and INV-11.8: `mcc` only works with a valid store outside git.

Every case runs the real `mcc` with a HOME of its own inside `tmp_path`.
"""

import json
import os
import subprocess
import sysconfig
from pathlib import Path
from typing import Any

import pytest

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
    env = {
        name: value for name, value in os.environ.items() if not name.startswith(("MCC_", "XDG_"))
    }
    (home.parent / "temp").mkdir(exist_ok=True)
    env |= {"HOME": str(home), "TMPDIR": str(home.parent / "temp")} | variables
    return subprocess.run(
        [MCC, *args],
        cwd=home,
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
