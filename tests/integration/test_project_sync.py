"""E06-REQ-01: `mcc project set-sync`, through the real command."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.integration.test_project import create, edit, manifest, mcc, run, snapshot, store
from tests.support.contracts import load

__all__ = ["store"]

REMOTE = "mccdrive:contenido"
# In two pieces, so that no scanner takes it for a real one.
KEY = "sk_" + "a1b2c3d4e5f6a7b8c9d0e1f2"
SOURCE = ("--source", "Miguel: sube los originales")


def set_sync(store: Path, *args: str) -> tuple[int, dict[str, Any]]:
    return run(store, "project", "set-sync", "viajes", *args)


def sync_of(store: Path, project_id: str = "viajes") -> dict[str, Any]:
    content = yaml.safe_load(manifest(store, project_id).read_text(encoding="utf-8"))
    found: dict[str, Any] = content["sync"]
    return found


def events(store: Path) -> list[dict[str, Any]]:
    files = sorted((store / "projects" / "viajes" / "events").glob("*.jsonl"))
    return [json.loads(line) for f in files for line in f.read_text("utf-8").splitlines()]


def test_connect_repeat_and_disconnect(store: Path) -> None:
    create(store, "viajes")

    exit_code, document = set_sync(store, "--remote", REMOTE)
    assert (exit_code, document["data"]["changed"]) == (0, True), document
    assert sync_of(store) == {"backend": "rclone", "remote": REMOTE, "include_raw": False}

    before = snapshot(store)
    exit_code, document = set_sync(store, "--remote", REMOTE)
    assert (exit_code, document["data"]["changed"]) == (0, False)
    assert snapshot(store) == before

    exit_code, document = set_sync(store, "--off")
    assert (exit_code, document["data"]["changed"]) == (0, True)
    assert sync_of(store) == {"backend": "rclone", "remote": None, "include_raw": False}
    assert set_sync(store, "--off")[1]["data"]["changed"] is False
    assert [(e["type"], e["from"], e["to"]) for e in events(store)] == [
        ("project.sync_changed", "off", "on"),
        ("project.sync_changed", "on", "off"),
    ]


def test_pointing_elsewhere_records_the_old_and_the_new_remote(store: Path) -> None:
    create(store, "viajes")
    assert set_sync(store, "--remote", REMOTE)[0] == 0

    assert set_sync(store, "--remote", "mccdrive:otra")[0] == 0

    last = events(store)[-1]
    assert (last["from"], last["to"]) == (f"on {REMOTE}", "on mccdrive:otra")


def test_a_key_typed_as_the_old_remote_is_not_recorded(store: Path) -> None:
    create(store, "viajes")
    assert set_sync(store, "--remote", REMOTE)[0] == 0
    path = manifest(store, "viajes")
    path.write_text(path.read_text("utf-8").replace(REMOTE, f"n:{KEY}"), "utf-8")

    result = mcc(store, "project", "set-sync", "viajes", "--remote", "mccdrive:otra")

    assert result.returncode == 0, result.stdout
    last = events(store)[-1]
    assert re.fullmatch(r"on sha256:[0-9a-f]{12}", last["from"])
    assert KEY not in json.dumps(events(store))


def test_a_folder_with_decomposed_accents_is_explained(store: Path) -> None:
    create(store, "viajes")

    exit_code, document = set_sync(store, "--remote", "n:Vi\u0301deos")

    assert (exit_code, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID")
    assert "NFD" in document["error"]["hint"]
    assert "NFD" not in set_sync(store, "--remote", "n:a:b")[1]["error"]["hint"]


def test_originals_are_uploaded_only_with_a_source(store: Path) -> None:
    create(store, "viajes")

    exit_code, document = set_sync(store, "--remote", REMOTE, "--include-raw")
    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")
    assert sync_of(store)["remote"] is None

    exit_code, document = set_sync(store, "--remote", REMOTE, "--include-raw", *SOURCE)
    assert exit_code == 0, document
    assert sync_of(store)["include_raw"] is True
    assert events(store)[-1]["source"] == SOURCE[1]
    assert events(store)[-1]["to"] == "on_with_raw"

    assert set_sync(store, "--remote", REMOTE)[0] == 0
    assert sync_of(store)["include_raw"] is False


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--off", "--remote", REMOTE),
        ("--off", "--include-raw", *SOURCE),
        ("--off", *SOURCE),
        ("--remote", REMOTE, *SOURCE),
        ("--remote", REMOTE, "--include-raw", "--source", "  "),
    ],
)
def test_wrong_use(store: Path, args: tuple[str, ...]) -> None:
    create(store, "viajes")
    before = snapshot(store)

    exit_code, document = set_sync(store, *args)

    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")
    assert snapshot(store) == before


@pytest.mark.parametrize(
    "remote",
    [
        ":drive,token=" + KEY + ":x",
        "nombre,clave=" + KEY + ":x",
        "-x:y",
        "n:../x",
        "n:a/../b",
        "n:/abs",
        "n:",
        "n",
        "",
        "n:a//b",
        "n:a/",
        "n:a/.oculta",
        "n: a",
        "n:a\nb",
        "n:a\\b",
        "n:a:b",
        "a b:c",
        "../n:c",
        "/tmp/x:y",
        "n:" + KEY,
        "n:" + "a" * 300,
        # A folder that would put one project inside what another one syncs (INV-13).
        "n:contenido/projects/otro",
        "n:contenido/Shared",
        "n:accounts",
        "n:_versions",
    ],
)
def test_a_remote_that_is_not_one_is_refused_and_never_repeated(store: Path, remote: str) -> None:
    create(store, "viajes")
    before = snapshot(store)

    result = mcc(store, "project", "set-sync", "viajes", "--remote", remote)

    document = json.loads(result.stdout)
    assert (result.returncode, document["error"]["code"]) == (3, "SYNC_REMOTE_INVALID")
    printed = result.stdout + result.stderr
    assert KEY not in printed
    if len(remote) > 3:
        assert remote not in printed
    assert snapshot(store) == before


@pytest.mark.parametrize("remote", ["mccdrive:contenido", "my_drive-2:Vídeos de Miguel/mcc.v1"])
def test_remotes_that_are_accepted(store: Path, remote: str) -> None:
    create(store, "viajes")

    assert set_sync(store, "--remote", remote)[0] == 0
    assert sync_of(store)["remote"] == remote


def test_it_touches_only_that_project(store: Path) -> None:
    create(store, "viajes")
    create(store, "otro")
    before = snapshot(store / "projects" / "otro")

    assert set_sync(store, "--remote", REMOTE)[0] == 0

    assert snapshot(store / "projects" / "otro") == before


@pytest.mark.parametrize("project_id", ["../otro", "/tmp/x", KEY])
def test_a_project_that_is_not_one(store: Path, project_id: str) -> None:
    create(store, "viajes")

    result = mcc(store, "project", "set-sync", project_id, "--remote", REMOTE)

    assert result.returncode == 3, result.stdout
    assert KEY not in result.stdout + result.stderr


def test_a_missing_project(store: Path) -> None:
    create(store, "otro")

    exit_code, document = set_sync(store, "--off")

    assert (exit_code, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")


def test_a_dry_run_writes_nothing(store: Path) -> None:
    create(store, "viajes")
    before = snapshot(store)

    exit_code, document = set_sync(store, "--remote", REMOTE, "--dry-run")

    assert (exit_code, document["data"]["changed"]) == (0, False)
    assert document["data"]["plan"] == {"changes": True, "from": "off", "to": "on"}
    assert snapshot(store) == before


def test_an_archived_project_can_only_disconnect(store: Path) -> None:
    create(store, "viajes")
    assert set_sync(store, "--remote", REMOTE)[0] == 0
    edit(manifest(store, "viajes"), status="archived")

    exit_code, document = set_sync(store, "--remote", "mccdrive:otra")
    assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    assert set_sync(store, "--off")[0] == 0


def test_without_a_cloud_nothing_else_asks_for_one(store: Path) -> None:
    create(store, "viajes")
    video = run(
        store, "video", "create", "uno", "--project", "viajes", "--title", "Uno",
        "--length-class", "short", "--aspect", "9:16",
    )  # fmt: skip
    assert video[0] == 0, video[1]
    assert run(store, "project", "validate", "viajes")[0] == 0
    assert run(store, "project", "show", "viajes")[0] == 0
    assert sync_of(store)["remote"] is None
    assert not (store / ".mcc").exists()


def test_the_schema_of_the_base_is_published() -> None:
    schema = load("sync-base.schema.json")

    assert set(schema["required"]) == {"schema_version", "revision", "remote", "files"}
