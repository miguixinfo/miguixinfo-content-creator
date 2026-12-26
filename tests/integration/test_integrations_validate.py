"""Story 9.3: `mcc integrations validate` over folders built in a temporary repository.

No test uses the network, and the code under review is never run.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

# Built in pieces, so the scan of the repository does not take it for a key.
KEY = "sk_" + "Zq7Lm2Xv9Tb4" * 4
HEX = "9f8e7d6c5b4a3921" + "0fedcba987654321"

ADAPTER = """from mcc.integrations.api import Secret


def create() -> None:
    pass
"""
TEST = """from tests.support.generation_contract import GenerationContract


class TestContract(GenerationContract):
    pass
"""

Run = Callable[[], tuple[int, dict[str, Any], str]]


def declared(name: str, **changes: Any) -> str:
    fields: dict[str, Any] = {
        "schema_version": 1,
        "id": name,
        "name": "Ejemplo",
        "kind": "generation",
        "capabilities": ["image.generate"],
        "adapter": "adapter.py:create",
        "credentials": [{"ref": "EJEMPLO", "required": True}],
        "domains": ["api.ejemplo.com"],
        "download_domains": [],
        "cost": {"kind": "metered", "unit": "usd", "estimate": "per_unit"},
        "hosts": ["cloud"],
        "enabled_by_default": False,
        "license_note": "Qué se puede hacer con el resultado",
        "terms_url": "https://ejemplo.com/terms",
        **changes,
    }
    return yaml.safe_dump(fields, allow_unicode=True)


def guarded(folder: Path) -> None:
    """The `guard.json` that a service that charges needs (story 9.6)."""
    declaration = yaml.safe_load((folder / "integration.yaml").read_text("utf-8"))
    if declaration["cost"]["kind"] != "metered":
        return
    guard = {
        "schema_version": 1,
        "mcp_url": None,
        "mcp_command": None,
        "mcp_servers": [],
        "mcp_env": [],
        "free_tools": [],
        "paid_hosts": declaration["domains"],
        "unit": "usd",
    }
    (folder / "guard.json").write_text(json.dumps(guard), "utf-8")


def add(
    root: Path,
    name: str = "ejemplo",
    adapter: str | None = ADAPTER,
    test: str | None = TEST,
    **changes: Any,
) -> Path:
    folder = root / "integrations" / name
    folder.mkdir(parents=True)
    (folder / "integration.yaml").write_text(declared(name, **changes), "utf-8")
    guarded(folder)
    if adapter is not None:
        (folder / "adapter.py").write_text(adapter, "utf-8")
    if test is not None:
        (folder / "test_contract.py").write_text(test, "utf-8")
    return folder


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("MCC_CONTENT_ROOT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "repo"
    support = folder / "tests" / "support"
    support.mkdir(parents=True)
    (support / "generation_contract.py").write_text("class GenerationContract:\n    pass\n")
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Run:
    def order() -> tuple[int, dict[str, Any], str]:
        code = execute(create_app(), ["integrations", "validate"])
        out, err = capsys.readouterr()
        document = json.loads(out)
        assert_contract(document, code)
        assert document["command"] == "integrations validate"
        return code, document, out + err

    return order


def found(document: dict[str, Any]) -> list[tuple[str, str]]:
    return [(p["folder"], p["field"]) for p in document["data"]["problems"]]


def assert_fails(run: Run, field: str, folder: str = "integrations/ejemplo") -> str:
    """One problem only; returns its message."""
    code, document, _ = run()
    assert code == 3, document
    assert document["error"]["code"] == "INTEGRATION_INVALID"
    assert found(document) == [(folder, field)], document["data"]["problems"]
    assert folder in document["error"]["message"]
    assert field in document["error"]["message"]
    [problem] = document["data"]["problems"]
    assert problem["path"].startswith(folder)
    assert document["error"]["details"]["problems"] == [problem]
    return str(problem["message"])


def test_a_correct_folder_passes(repo: Path, run: Run) -> None:
    add(repo)
    (repo / "integrations" / "AGENTS.md").write_text("x\n")
    (repo / "integrations" / "_template").mkdir()

    code, document, _ = run()

    assert code == 0, document
    assert document["data"] == {"integrations": ["ejemplo"], "problems": []}


def test_without_the_folder_there_is_nothing_to_check(repo: Path, run: Run) -> None:
    code, document, _ = run()

    assert code == 0
    assert document["data"] == {"integrations": [], "problems": []}


def test_every_failure_of_every_folder_is_returned(repo: Path, run: Run) -> None:
    add(repo, "uno", id="otro", cost={"kind": "metered", "unit": "usd"})
    add(repo, "dos", test=None)

    code, document, _ = run()

    assert code == 3
    assert found(document) == [
        ("integrations/dos", "tests"),
        ("integrations/uno", "cost.estimate"),
        ("integrations/uno", "id"),
    ]
    assert all(p["path"] and p["message"] for p in document["data"]["problems"])


def test_the_id_is_the_folder(repo: Path, run: Run) -> None:
    add(repo, id="otro")

    assert_fails(run, "id")


@pytest.mark.parametrize(
    "adapter", ["nada.py:create", "adapter.py:nada", "../adapter.py:create", "adapter.py:Secret"]
)
def test_the_adapter_exists(repo: Path, run: Run, adapter: str) -> None:
    add(repo)
    (repo / "integrations/ejemplo/integration.yaml").write_text(
        declared("ejemplo", adapter=adapter)
    )

    assert_fails(run, "adapter")


@pytest.mark.parametrize(
    "line",
    [
        "from mcc.integrations.api import estimate_credits",
        "import mcc.voice.api",
        "from mcc.voice import api",
        "import json, base64, hashlib, datetime",
        "from urllib.parse import urlencode",
        "from urllib import parse",
        "from __future__ import annotations",
        "from collections.abc import Mapping",
        "import re\nPATTERN = re.compile('a')",
        "from datetime import datetime, time, timezone",
        "from collections import abc",
        "from unicodedata import decimal",
        "import urllib.parse\nURL = urllib.parse.quote('a')",
    ],
)
def test_an_allowed_import_passes(repo: Path, run: Run, line: str) -> None:
    add(repo, adapter=f"{line}\n{ADAPTER}")

    code, document, _ = run()

    assert code == 0, document


@pytest.mark.parametrize(
    "line",
    [
        "import requests",
        "import httpx",
        "import urllib.request",
        "from urllib import request",
        "import urllib",
        "import socket",
        "import subprocess",
        "import os",
        "from os import environ",
        "import importlib",
        "__import__('os')",
        "eval('1')",
        "exec('import os')",
        "load = __import__",
        "from mcc.voice.adapters.outbound import elevenlabs",
        "from mcc.integrations import wiring",
        "import mcc",
        "from mcc.workspace import adoption_api",
        "from . import helper",
        "def f() -> None:\n    import os",
        "from uuid import os",
        "from dataclasses import sys",
        "from enum import bltns",
        "from collections import _sys",
        "from mcc.integrations.api import os",
        "import urllib.parse\nurllib.request.urlopen('https://ejemplo.com')",
        "open('x')",
        "read = open",
    ],
)
def test_a_forbidden_use_is_named_with_its_line(repo: Path, run: Run, line: str) -> None:
    add(repo, adapter=f"{ADAPTER}{line}\n")

    message = assert_fails(run, "imports")

    last = len(f"{ADAPTER}{line}".splitlines())
    assert f"línea {last}" in message


def test_every_python_file_but_the_tests_is_reviewed(repo: Path, run: Run) -> None:
    folder = add(repo)
    (folder / "helper.py").write_text("import socket\n")

    assert_fails(run, "imports")


def test_the_declared_encoding_cannot_hide_an_import(repo: Path, run: Run) -> None:
    folder = add(repo)
    (folder / "adapter.py").write_bytes(
        b"# coding: utf-7\n+AGkAbQBwAG8AcgB0- os\ndef create(): pass\n"
    )

    assert_fails(run, "imports")


@pytest.mark.parametrize("content", [b"def create(:\n", b"\x00", b"#" * (300 * 1024)])
def test_what_is_not_python_is_rejected(repo: Path, run: Run, content: bytes) -> None:
    (add(repo) / "adapter.py").write_bytes(content)

    assert_fails(run, "adapter")


@pytest.mark.parametrize(
    ("cost", "field"),
    [
        ({"kind": "metered", "estimate": "per_unit"}, "cost.unit"),
        ({"kind": "metered", "unit": "usd"}, "cost.estimate"),
        ({"kind": "free", "price": 1}, "cost.price"),
        ({"kind": "free", "unit": "usd"}, "cost.unit"),
    ],
)
def test_the_cost_is_coherent(repo: Path, run: Run, cost: dict[str, Any], field: str) -> None:
    add(repo, cost=cost)

    assert_fails(run, field)


@pytest.mark.parametrize(
    "test",
    [
        None,
        "def test_x() -> None:\n    pass\n",
        "from tests.support.generation_contract import GenerationContract\n",
        TEST.replace("TestContract", "Helper"),
        TEST.replace("(GenerationContract)", ""),
        TEST.replace("GenerationContract", "InventedContract"),
        TEST.replace("generation_contract", "nada"),
        "class GenerationContract:\n    pass\n\n\nclass TestX(GenerationContract):\n    pass\n",
        "def (\n",
    ],
)
def test_an_adapter_needs_a_contract_test(repo: Path, run: Run, test: str | None) -> None:
    add(repo, test=test)

    assert_fails(run, "tests")


def test_a_contract_only_in_conftest_does_not_count(repo: Path, run: Run) -> None:
    folder = add(repo, test=None)
    (folder / "conftest.py").write_text(TEST)

    assert_fails(run, "tests")


@pytest.mark.parametrize("where", ["no repository", "store"])
def test_folders_that_may_not_be_read_fail_as_a_whole(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    (repo / "integrations").mkdir()
    if where == "store":
        monkeypatch.setenv("MCC_CONTENT_ROOT", str(repo))
    else:
        shutil.rmtree(repo / ".git")

    assert_fails(run, "entry", "integrations")


def test_a_folder_that_cannot_be_read_fails(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = add(repo) / "cerrada"
    closed.mkdir()
    scandir = os.scandir

    def deny(path: Any = ".") -> Any:
        # `chmod` would not stop a test that runs as root.
        if str(path) == str(closed):
            raise PermissionError(path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny)

    assert_fails(run, "entry")


def test_a_folder_named_like_the_mac_file_is_not_ignored(repo: Path, run: Run) -> None:
    (repo / "integrations" / ".DS_Store").mkdir(parents=True)

    assert_fails(run, "entry", "integrations/.DS_Store")


def test_the_contract_may_be_imported_as_a_module(repo: Path, run: Run) -> None:
    add(
        repo,
        test="from tests.support import generation_contract as g\n\n\n"
        "class TestX(g.GenerationContract):\n    pass\n",
    )

    assert run()[0] == 0


def test_a_folder_without_adapter_needs_no_contract_test(repo: Path, run: Run) -> None:
    add(repo, adapter=None, test=None)
    (repo / "integrations/ejemplo/integration.yaml").write_text(declared("ejemplo", adapter=None))

    assert run()[0] == 0


def test_the_code_under_review_never_runs(repo: Path, run: Run) -> None:
    touched = repo.parent / "tocado"
    spy = f"from pathlib import Path\nPath({str(touched)!r}).touch()\n"
    add(repo, adapter=spy + ADAPTER, test=spy + TEST)

    code, _, _ = run()

    assert code == 3  # pathlib is not allowed
    assert not touched.exists()


def test_a_loose_file_is_rejected(repo: Path, run: Run) -> None:
    add(repo)
    (repo / "integrations" / "notas.txt").write_text("x\n")

    assert_fails(run, "entry", "integrations/notas.txt")


@pytest.mark.parametrize("linked", ["folder", "template", "inside"])
def test_a_link_is_rejected(repo: Path, run: Run, linked: str) -> None:
    add(repo)
    outside = repo.parent / "fuera"
    outside.mkdir()
    if linked == "inside":
        (repo / "integrations/ejemplo/extra").symlink_to(outside)
        assert_fails(run, "entry")
        assert run()[1]["data"]["problems"][0]["path"] == "integrations/ejemplo/extra"
    else:
        name = "_otra" if linked == "template" else "otra"
        (repo / "integrations" / name).symlink_to(outside)
        assert_fails(run, "entry", f"integrations/{name}")


def test_a_linked_integrations_folder_is_rejected(repo: Path, run: Run) -> None:
    outside = repo.parent / "fuera"
    add(outside)
    (repo / "integrations").symlink_to(outside / "integrations")

    assert_fails(run, "entry", "integrations")


@pytest.mark.parametrize(
    "line",
    [
        f"TOKEN = '{KEY}'",
        f"TOKEN = b'{KEY}'",
        f"x = 'https://a.com/{HEX}'",
        f"# clave: {KEY}",
    ],
)
def test_a_key_in_an_adapter_is_refused_and_not_repeated(repo: Path, run: Run, line: str) -> None:
    add(repo, adapter=f"{ADAPTER}{line}\n")

    message = assert_fails(run, "credential")
    output = run()[2]

    assert "línea" in message
    assert KEY not in output
    assert HEX not in output


@pytest.mark.parametrize(
    "value",
    [
        HEX,
        HEX.upper(),
        "Zq7Lm2Xv9Tb4" + "Hc8Rn5",
        "cGFzc3dvcmQ6c2VjcmV0MTIz",
        "q7lm2xv9tz4w" * 3,
        "AKIA" + "ABCDEFGH12345678",
        # The shape of a key is not excused by its letters, wherever it lies.
        "v1/sk-" + "abcdefghij",
    ],
)
def test_what_looks_random_is_refused(repo: Path, run: Run, value: str) -> None:
    add(repo, adapter=f"{ADAPTER}X = '{value}'\n")

    assert_fails(run, "credential")
    assert value not in run()[2]


@pytest.mark.parametrize(
    "value", ["imagegeneration002preview", "v1/models/imagegeneration002preview"]
)
def test_the_name_of_a_model_is_not_a_key(repo: Path, run: Run, value: str) -> None:
    add(repo, adapter=f"{ADAPTER}MODEL = '{value}'\n")

    assert run()[0] == 0


def test_a_long_folder_name_is_said(repo: Path, run: Run) -> None:
    add(repo, "imagegeneration002preview", id="otro")

    assert_fails(run, "id", "integrations/imagegeneration002preview")


def test_a_key_as_the_name_of_a_field_is_not_repeated(repo: Path, run: Run) -> None:
    add(repo, **{HEX: "x"})

    code, _, output = run()

    assert code == 3
    assert HEX not in output


def test_ordinary_code_is_not_taken_for_a_key(repo: Path, run: Run) -> None:
    add(
        repo,
        adapter=f"{ADAPTER}import hashlib\nkey = hashlib.sha256(b'v2').hexdigest()\n"
        "PATH = '/v1/text-to-speech/with-timestamps'\nMODEL = 'eleven_multilingual_v2'\n",
    )

    assert run()[0] == 0


def test_a_key_in_the_declaration_is_refused_and_not_repeated(repo: Path, run: Run) -> None:
    add(repo, license_note=f"clave: {KEY}")

    assert_fails(run, "license_note")
    assert KEY not in run()[2]


def test_for_a_person_each_problem_is_listed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(repo, id="otro")

    assert execute(create_app(), ["--human", "integrations", "validate"]) == 3
    assert "integrations/ejemplo (id): " in capsys.readouterr().out
