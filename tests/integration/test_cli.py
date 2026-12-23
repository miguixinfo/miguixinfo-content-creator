import json
import subprocess
import sys
import sysconfig
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]
MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
PROBE = [sys.executable, str(ROOT / "tests" / "support" / "probe_cli.py")]
VERSION = version("miguixinfo-content-creator")


def run(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=30)


def envelope(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    # json.loads rejects anything besides exactly one document.
    document: dict[str, Any] = json.loads(result.stdout)
    assert set(document) == {"schema_version", "ok", "command", "data", "warnings", "error", "meta"}
    assert set(document["meta"]) == {"request_id", "executed", "duration_ms", "version"}
    assert document["schema_version"] == 1
    assert document["ok"] is (result.returncode == 0)
    assert document["meta"]["version"] == VERSION
    assert document["meta"]["request_id"]
    assert_contract(document, result.returncode)
    return document


def log_lines(result: subprocess.CompletedProcess[str]) -> list[dict[str, Any]]:
    return [json.loads(line) for line in result.stderr.splitlines()]


def test_version_writes_the_standard_envelope() -> None:
    result = run(MCC, "--version")
    document = envelope(result)

    assert result.returncode == 0
    assert document["data"] == {"version": VERSION}
    assert document["command"] == "version"
    assert document["error"] is None
    assert document["warnings"] == []
    assert document["meta"]["executed"] is False
    assert result.stderr == ""


@pytest.mark.parametrize("args", [["--version", "--human"], ["--human", "--version"]])
def test_human_writes_text_instead_of_the_envelope(args: list[str]) -> None:
    result = run(MCC, *args)

    assert result.returncode == 0
    assert result.stdout == f"mcc {VERSION}\n"


@pytest.mark.parametrize("args", [["no-existe"], [], ["--nope"], ["--version", "no-existe"]])
def test_wrong_usage_exits_2_with_a_failed_envelope(args: list[str]) -> None:
    result = run(MCC, *args)
    document = envelope(result)

    assert result.returncode == 2
    assert document["data"] is None
    assert document["error"]["code"] == "USAGE_ERROR"
    assert document["error"]["retryable"] is False
    assert document["error"]["details"]["reason"]


def test_missing_argument_is_wrong_usage() -> None:
    result = run(*PROBE, "need")
    document = envelope(result)

    assert result.returncode == 2
    assert document["command"] == "need"
    assert document["error"]["code"] == "USAGE_ERROR"


def test_wrong_usage_in_human_mode_writes_text() -> None:
    result = run(MCC, "no-existe", "--human")

    assert result.returncode == 2
    assert result.stdout.startswith("Error [USAGE_ERROR]")


@pytest.mark.parametrize(
    "command", ["boom", "unserializable", "unserializable-error", "quits", "exits"]
)
def test_unexpected_error_exits_1_without_traceback_on_stdout(command: str) -> None:
    result = run(*PROBE, command)
    document = envelope(result)

    assert result.returncode == 1
    assert document["command"] == command
    assert document["data"] is None
    assert document["error"]["code"] == "INTERNAL_ERROR"
    assert "Traceback" not in result.stdout
    assert "fallo provocado" not in result.stdout
    [line] = log_lines(result)
    assert "Traceback" in line["exception"]
    assert line["request_id"] == document["meta"]["request_id"]


def test_logs_go_to_stderr_as_ndjson_with_the_request_id() -> None:
    result = run(*PROBE, "warn")
    document = envelope(result)

    lines = log_lines(result)
    assert lines[0]["message"] == "aviso de prueba"
    assert lines[0]["level"] == "warning"
    assert {line["request_id"] for line in lines} == {document["meta"]["request_id"]}
    # A stray print never pollutes stdout; it is reported as a log line.
    assert "texto suelto" in lines[1]["message"]


def test_python_warnings_are_ndjson_too() -> None:
    result = run(*PROBE, "pywarn")
    document = envelope(result)

    [line] = log_lines(result)
    assert "aviso de Python" in line["message"]
    assert line["request_id"] == document["meta"]["request_id"]


def test_help_is_also_a_single_document() -> None:
    result = run(MCC, "--help")

    assert result.returncode == 0
    assert "--version" in envelope(result)["data"]["help"]


def test_a_catalogued_error_exits_with_its_code() -> None:
    result = run(*PROBE, "catalogued")
    document = envelope(result)

    assert result.returncode == 3
    assert document["error"]["code"] == "OUTPUT_PATH_INVALID"
    assert document["error"]["details"] == {"path": "x"}


def test_an_uncatalogued_error_is_an_internal_error() -> None:
    result = run(*PROBE, "uncatalogued")
    document = envelope(result)

    assert result.returncode == 1
    assert document["error"]["code"] == "INTERNAL_ERROR"
    assert "NOT_IN_CATALOGUE" in log_lines(result)[0]["exception"]
