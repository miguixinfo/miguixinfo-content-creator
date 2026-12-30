"""`mcc schema export` (E01-REQ-04.11 and 04.12).

The human text and the group without a command launch the installed `mcc`; the rest uses `invoke`.
"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import jsonschema

from tests.support.cli import MCC, invoke
from tests.support.contracts import assert_contract

FILES = [
    "account.schema.json",
    "cli-envelope.schema.json",
    "error-codes.json",
    "event.schema.json",
    "frames-review.schema.json",
    "frames-sheet.schema.json",
    "generation-job.schema.json",
    "guard.schema.json",
    "ingest.schema.json",
    "integration.schema.json",
    "knowledge-card.schema.json",
    "metric-snapshot.schema.json",
    "project.schema.json",
    "publication.schema.json",
    "quality.schema.json",
    "render.schema.json",
    "script.schema.json",
    "shadow-entry.schema.json",
    "spend-entry.schema.json",
    "store.schema.json",
    "sync-base.schema.json",
    "take-review.schema.json",
    "timings.schema.json",
    "video.schema.json",
]


def export(cwd: Path, *args: str) -> tuple[int, dict[str, Any]]:
    result = invoke("schema", "export", *args, env=os.environ, cwd=cwd)
    document: dict[str, Any] = json.loads(result.stdout)
    assert_contract(document, result.returncode)
    return result.returncode, document


def contents(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def test_an_empty_folder_gets_two_valid_files(tmp_path: Path) -> None:
    exit_code, document = export(tmp_path)

    assert exit_code == 0
    assert document["command"] == "schema export"
    data = document["data"]
    assert (data["changed"], data["directory"], sorted(data["files"])) == (True, "schemas", FILES)
    files = contents(tmp_path / "schemas")
    assert sorted(files) == FILES
    jsonschema.Draft202012Validator.check_schema(json.loads(files["cli-envelope.schema.json"]))
    assert json.loads(files["error-codes.json"])["errors"]["USAGE_ERROR"] == {"exit_code": 2}


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    export(tmp_path)
    before = contents(tmp_path / "schemas")

    exit_code, document = export(tmp_path)

    assert exit_code == 0
    assert document["data"]["changed"] is False
    assert contents(tmp_path / "schemas") == before


def test_a_stale_file_is_rewritten_in_the_chosen_folder(tmp_path: Path) -> None:
    export(tmp_path, "--dir", "out")
    (tmp_path / "out" / FILES[0]).write_text("{}\n", encoding="utf-8")

    _, document = export(tmp_path, "--dir", "out")

    assert document["data"]["changed"] is True
    assert (tmp_path / "out" / FILES[0]).read_bytes() != b"{}\n"
    assert not (tmp_path / "schemas").exists()


def test_a_destination_that_is_not_a_folder_is_named(tmp_path: Path) -> None:
    (tmp_path / "taken").touch()

    exit_code, document = export(tmp_path, "--dir", "taken")

    assert exit_code == 3
    assert document["error"]["code"] == "OUTPUT_PATH_INVALID"
    assert document["error"]["details"]["path"].startswith("taken")


def test_the_human_text_says_what_happened(tmp_path: Path) -> None:
    def human() -> str:
        return subprocess.run(
            [MCC, "schema", "export", "--human"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        ).stdout

    assert human() == "Esquemas actualizados en schemas.\n"
    assert human() == "Los esquemas de schemas ya estaban al día.\n"


def test_the_group_without_a_command_is_wrong_usage(tmp_path: Path) -> None:
    result = subprocess.run(
        [MCC, "schema"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=30
    )

    assert result.returncode == 2
    assert_contract(json.loads(result.stdout), 2)
