"""A remote defined only by `RCLONE_CONFIG_<NAME>_*` variables, as in a cloud session."""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.integration.test_project import create, store
from tests.integration.test_sync_pull import pulled, second_machine
from tests.integration.test_sync_push import pushed, there
from tests.integration.test_sync_resolve import applied
from tests.integration.test_sync_status import Cloud, cloud, paths, write

__all__ = ["cloud", "store"]

# In two pieces, so that no scanner takes them for real ones.
SECRET = "GOCSPX-" + "q7Wm2Zt9Lk4Rv8Bn3Xc6Hd1J"
ACCESS = "ya29." + "a0AfB_byC3dEfGhIjKlMnOpQrStUv"


def variables(name: str = "MCCDRIVE", kind: str = "drive") -> dict[str, str]:
    values = {
        "TYPE": kind,
        "SCOPE": "drive.file",
        "CLIENT_ID": "1234.apps.example",
        "CLIENT_SECRET": SECRET,
        "TOKEN": json.dumps({"access_token": ACCESS}),
    }
    return {f"RCLONE_CONFIG_{name}_{key}": value for key, value in values.items()}


@pytest.fixture
def env_cloud(cloud: Cloud) -> Cloud:
    """No remote in any file: only the variables."""
    cloud.fake.configure(remotes={}, config_file=str(cloud.fake.folder / "absent.conf"))
    cloud.extra = variables()
    return cloud


def checks(cloud: Cloud) -> tuple[int, dict[str, str]]:
    exit_code, document = cloud.run("doctor", "--profile", "sync")
    data = document["data"] or document["error"]["details"]
    return exit_code, {c["name"]: c["detail"] for c in data.get("checks", [])}


def test_every_order_sees_it(env_cloud: Cloud) -> None:
    env_cloud.connect()
    env_cloud.local("notes.md", "one")

    assert paths(env_cloud.data(), "local_only")["notes.md"] == "push"
    pushed(env_cloud, "--new-folder")
    assert there(env_cloud, "notes.md").read_bytes() == b"one"
    there(env_cloud, "notes.md").write_bytes(b"two")
    assert pulled(env_cloud)["downloaded"] == ["notes.md"]
    env_cloud.local("notes.md", "mine")
    there(env_cloud, "notes.md").write_bytes(b"theirs")
    applied(env_cloud, "notes.md", "local")
    assert there(env_cloud, "notes.md").read_bytes() == b"mine"

    second = second_machine(env_cloud)
    second.extra = env_cloud.extra
    second.fake.configure(remotes={})
    assert "notes.md" in pulled(second, "--remote", "mccdrive:contenido")["downloaded"]


def test_a_name_with_capitals(env_cloud: Cloud) -> None:
    env_cloud.extra = variables("NUBE")
    create(env_cloud.store, "viajes")
    exit_code, document = env_cloud.run(
        "project", "set-sync", "viajes", "--remote", "Nube:contenido"
    )
    assert exit_code == 0, document

    assert env_cloud.data()["configured"] is True
    assert checks(env_cloud)[0] == 0


def reached(cloud: Cloud) -> set[str]:
    return {
        name for names in cloud.fake.environments() for name in names if name.startswith("RCLONE_")
    }


def ignored(document: dict[str, Any]) -> str:
    found = [w for w in document["warnings"] if w["code"] == "RCLONE_VARIABLES_IGNORED"]
    return " ".join(w["message"] for w in found)


# Options of the backend: another account or folder, another host for the token, other listings.
OPTIONS = tuple(
    f"RCLONE_CONFIG_MCCDRIVE_{key}"
    for key in (
        *("ROOT_FOLDER_ID", "TEAM_DRIVE", "TRASHED_ONLY", "SHARED_WITH_ME", "IMPERSONATE"),
        *("SERVICE_ACCOUNT_FILE", "SERVICE_ACCOUNT_CREDENTIALS", "AUTH_URL", "TOKEN_URL"),
        *("ENV_AUTH", "USE_TRASH", "ENCODING", "GLOBAL.BACKUP_DIR", "OVERRIDE.TRANSFERS"),
    )
)


def test_only_the_variables_that_define_that_remote_reach_rclone(env_cloud: Cloud) -> None:
    others = {
        "RCLONE_BACKUP_DIR": "x:",
        "RCLONE_DRIVE_USE_TRASH": "false",
        "RCLONE_CONFIG_OTHER_TYPE": "drive",
        "RCLONE_CONFIG_OTHER_TOKEN": "t",
        "RCLONE_CONFIG_MCCDRIVE2_TOKEN": "t",
    }
    env_cloud.extra |= others | dict.fromkeys(OPTIONS, "ambient-value")
    env_cloud.connect()
    env_cloud.local("notes.md", "one")
    pushed(env_cloud, "--new-folder")
    assert checks(env_cloud)[0] == 0

    assert reached(env_cloud) == set(variables())


@pytest.mark.parametrize(
    "order",
    [("status",), ("push",), ("pull",), ("push", "--new-folder", "--execute")],
)
def test_the_ignored_variables_are_named_without_their_values(
    env_cloud: Cloud, order: tuple[str, ...]
) -> None:
    env_cloud.extra |= dict.fromkeys(OPTIONS, "ambient-value")
    env_cloud.connect()
    env_cloud.local("notes.md", "one")

    exit_code, document = env_cloud.run("sync", order[0], "--project", "viajes", *order[1:])

    assert exit_code == 0, document
    assert all(name in ignored(document) for name in OPTIONS)
    assert "ambient-value" not in json.dumps(document)


def test_doctor_names_the_ignored_variables(env_cloud: Cloud) -> None:
    env_cloud.extra["RCLONE_CONFIG_MCCDRIVE_TOKEN_URL"] = "ambient-value"
    env_cloud.connect()

    exit_code, messages = checks(env_cloud)

    assert exit_code == 0, messages
    assert "RCLONE_CONFIG_MCCDRIVE_TOKEN_URL" in messages["sync-remotes"]
    assert "ambient-value" not in str(messages)


def test_nothing_is_added_to_a_remote_of_the_file(cloud: Cloud) -> None:
    ambient = {f"RCLONE_CONFIG_MCCDRIVE_{key}": "ambient-value" for key in ("TOKEN", "TOKEN_URL")}
    cloud.extra = ambient
    cloud.connect()
    write(cloud.fake.folder / "rclone-settings", "").chmod(0o600)

    exit_code, document = cloud.status()
    exit_checks, messages = checks(cloud)

    assert (exit_code, exit_checks) == (0, 0), (document, messages)
    assert reached(cloud) == set()
    assert all(name in ignored(document) for name in ambient)
    assert "«mccdrive» en archivo" in messages["sync-remotes"]


def test_variables_that_cover_a_remote_of_the_file_are_told(cloud: Cloud) -> None:
    cloud.extra = variables()
    cloud.connect()
    write(cloud.fake.folder / "rclone-settings", "").chmod(0o600)

    assert cloud.status()[0] == 0
    exit_code, messages = checks(cloud)

    assert exit_code == 0, messages
    covering = "ATENCIÓN: «mccdrive» en variables de entorno (tapan al archivo)"
    assert covering in messages["sync-remotes"]


def test_a_refused_key_of_a_variable_is_not_mended_with_reconnect(env_cloud: Cloud) -> None:
    env_cloud.connect()
    env_cloud.fake.configure(fail={"lsjson": {"code": 1, "stderr": "401 "}})

    exit_code, document = env_cloud.status()

    assert (exit_code, document["error"]["code"]) == (8, "AUTH_REJECTED")
    assert "RCLONE_CONFIG_MCCDRIVE_TOKEN" in document["error"]["hint"]
    assert "reconnect" not in document["error"]["hint"]


@pytest.mark.parametrize(
    "kind", ["alias", "union", "crypt", "local", "", " drive", "drive ", "drive junk"]
)
def test_a_wrapper_from_variables_is_refused(env_cloud: Cloud, kind: str) -> None:
    env_cloud.connect()
    env_cloud.extra = variables(kind=kind)

    exit_code, document = env_cloud.status()

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID")
    assert [call[0] for call in env_cloud.fake.calls()] == ["listremotes"]
    assert checks(env_cloud)[0] == 7


@pytest.mark.parametrize("name", ["mccdrive", "Nube"])
def test_the_type_of_a_variable_weighs_more_than_that_of_the_file(cloud: Cloud, name: str) -> None:
    cloud.fake.configure(remotes={name: {"type": "drive", "root": str(cloud.fake.root)}})
    create(cloud.store, "viajes")
    assert cloud.run("project", "set-sync", "viajes", "--remote", f"{name}:contenido")[0] == 0
    cloud.extra = {f"RCLONE_CONFIG_{name.upper()}_TYPE": "alias"}

    exit_code, document = cloud.status()

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID")


def test_doctor_says_where_it_is_defined(env_cloud: Cloud) -> None:
    env_cloud.connect()

    exit_code, messages = checks(env_cloud)

    assert exit_code == 0, messages
    assert "«mccdrive» en variables de entorno" in messages["rclone-config"]
    assert "«mccdrive» en variables de entorno" in messages["sync-remotes"]


def test_doctor_with_variables_and_no_project_connected(env_cloud: Cloud) -> None:
    exit_code, messages = checks(env_cloud)

    assert exit_code == 0, messages
    assert "variables de entorno" in messages["rclone-config"]


def test_doctor_with_a_remote_of_the_file(cloud: Cloud) -> None:
    cloud.connect()
    write(cloud.fake.folder / "rclone-settings", "").chmod(0o600)

    exit_code, messages = checks(cloud)

    assert exit_code == 0, messages
    assert "«mccdrive» en archivo" in messages["sync-remotes"]


def test_a_file_is_still_needed_for_a_remote_without_variables(env_cloud: Cloud) -> None:
    env_cloud.connect()
    env_cloud.extra = {}

    assert env_cloud.run("doctor", "--profile", "sync")[0] == 7


def test_no_value_is_ever_shown_or_kept(env_cloud: Cloud) -> None:
    env_cloud.connect()
    env_cloud.local("notes.md", "one")
    orders: list[tuple[str, ...]] = [
        ("sync", "status", "--project", "viajes"),
        ("doctor", "--profile", "sync"),
        ("sync", "push", "--project", "viajes", "--new-folder", "--execute"),
    ]
    shown = [env_cloud.mcc(*order) for order in orders]
    # And with a rclone that fails repeating them.
    for failing in ("lsjson", "listremotes"):
        env_cloud.fake.configure(leak=True, fail={failing: {"code": 1, "stderr": "401 "}})
        failed = [env_cloud.mcc(*order) for order in orders]
        assert failed[0].returncode != 0
        shown += failed
        shown.append(env_cloud.mcc(*orders[0], "--human"))

    text = "".join(result.stdout + result.stderr for result in shown)
    files = [file for file in Path(env_cloud.store.parent).rglob("*") if file.is_file()]
    for value in (SECRET, ACCESS):
        assert value not in text
        assert not [file for file in files if value.encode() in file.read_bytes()]
