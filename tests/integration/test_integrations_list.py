"""Story 9.2, step 1: a folder is enough to declare a service, and listing tells which work here.

The keychain is faked and no test uses the network.
"""

import copy
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.integrations import wiring
from tests.support.contracts import load

KEY = "sk_" + "Zq7Lm2Xv9Tb4" * 4

EXAMPLE: dict[str, Any] = {
    "schema_version": 1,
    "id": "ejemplo",
    "name": "Ejemplo",
    "kind": "generation",
    "capabilities": ["image.generate"],
    "adapter": "adapter.py:create",
    "credentials": [{"ref": "EJEMPLO", "required": True}],
    "domains": ["api.ejemplo.com"],
    "download_domains": ["cdn.ejemplo.com"],
    "cost": {"kind": "metered", "unit": "usd", "estimate": "per_unit"},
    "hosts": ["cloud", "local"],
    "enabled_by_default": False,
    "license_note": "Qué se puede hacer con el resultado",
    "terms_url": "https://ejemplo.com/terms",
}

Run = Callable[[], tuple[int, dict[str, Any], str]]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty git repository as the current folder, on a machine with nothing set."""
    for name in [n for n in os.environ if n.startswith("MCC_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(wiring, "read_keychain", lambda ref: None)
    folder = tmp_path / "repo"
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Run:
    def order() -> tuple[int, dict[str, Any], str]:
        code = execute(create_app(), ["integrations", "list"])
        out, err = capsys.readouterr()
        document = json.loads(out)
        jsonschema.validate(document, load("cli-envelope.schema.json"))
        return code, document, out + err

    return order


def add(root: Path, name: str = "ejemplo", text: str | None = None, **changes: Any) -> Path:
    folder = root / "integrations" / name
    folder.mkdir(parents=True)
    declared = {**copy.deepcopy(EXAMPLE), "id": name, **changes}
    content = yaml.safe_dump(declared, allow_unicode=True) if text is None else text
    (folder / "integration.yaml").write_text(content, "utf-8")
    return folder


def ids(document: dict[str, Any]) -> list[str]:
    return [item["id"] for item in document["data"]["items"]]


def warned(document: dict[str, Any]) -> str:
    assert [w["code"] for w in document["warnings"]] == ["INTEGRATION_SKIPPED"]
    return str(document["warnings"][0]["message"])


def test_a_folder_is_listed_with_all_it_declares(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_SECRET_EJEMPLO", KEY)
    add(repo)

    code, document, output = run()

    assert code == 0
    assert document["data"]["items"] == [
        {**EXAMPLE, "available": True, "reasons": [], "credential_status": "present"}
    ]
    assert document["warnings"] == []
    assert KEY not in output
    jsonschema.validate(EXAMPLE, load("integration.schema.json"))


def test_adding_the_folder_touches_nothing_else(repo: Path, run: Run) -> None:
    add(repo)

    assert ids(run()[1]) == ["ejemplo"]
    status = ["git", "status", "--porcelain", "--untracked-files=all"]
    changed = subprocess.run(status, capture_output=True, text=True, check=True).stdout

    assert changed == "?? integrations/ejemplo/integration.yaml\n"


@pytest.mark.parametrize("field", list(EXAMPLE))
def test_a_missing_field_is_named(repo: Path, run: Run, field: str) -> None:
    declared = {k: v for k, v in EXAMPLE.items() if k != field}
    add(repo, text=yaml.safe_dump(declared))

    code, document, _ = run()

    assert code == 0
    assert ids(document) == []
    assert f"integrations/ejemplo: campo `{field}`: falta" in warned(document)


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"domain": ["a.com"]}, "domain"),
        ({"id": "otro"}, "id"),
        ({"kind": "magic"}, "kind"),
        ({"schema_version": 2}, "schema_version"),
        ({"capabilities": []}, "capabilities"),
        ({"adapter": "../x.py:create"}, "adapter"),
        ({"hosts": ["mars"]}, "hosts.0"),
        ({"enabled_by_default": "no"}, "enabled_by_default"),
        ({"terms_url": "http://a.com"}, "terms_url"),
        ({"credentials": [{"ref": "higgsfield-api", "required": True}]}, "credentials.0.ref"),
        ({"cost": {"kind": "metered", "unit": "usd"}}, "cost.estimate"),
        ({"cost": {"kind": "free", "unit": "usd"}}, "cost.unit"),
        ({"cost": {"kind": "gratis"}}, "cost"),
    ],
)
def test_what_does_not_fit_the_schema_is_named(
    repo: Path, run: Run, changes: dict[str, Any], field: str
) -> None:
    add(repo, text=yaml.safe_dump({**EXAMPLE, **changes}))

    _, document, _ = run()

    assert ids(document) == []
    assert f"`{field}`" in warned(document)


@pytest.mark.parametrize(
    "domain", ["*.a.com", "a.com:8080", "a.com/x", "u@a.com", "10.0.0.1", "::1", "localhost"]
)
@pytest.mark.parametrize("field", ["domains", "download_domains"])
def test_only_exact_site_names(repo: Path, run: Run, field: str, domain: str) -> None:
    add(repo, text=yaml.safe_dump({**EXAMPLE, field: [domain]}))

    _, document, _ = run()

    assert ids(document) == []
    assert f"`{field}.0`" in warned(document)


@pytest.mark.parametrize(
    "changes",
    [
        {"name": KEY},
        {"license_note": f"clave: {KEY}"},
        {"credentials": [{"ref": KEY, "required": True}]},
        {KEY: "x"},
    ],
    ids=["name", "license_note", "ref", "key"],
)
def test_a_credential_in_the_file_is_refused_and_not_repeated(
    repo: Path, run: Run, changes: dict[str, Any]
) -> None:
    add(repo, text=yaml.safe_dump({**EXAMPLE, **changes}))

    code, document, output = run()

    assert code == 0
    assert ids(document) == []
    assert "forma de credencial" in warned(document)
    assert KEY not in output


@pytest.mark.parametrize(
    "text", ["a: [", f"id: {KEY}\n  : [", "id: a\nid: b\n", "- a\n", "x: &a [*a]\n", ""]
)
def test_a_broken_one_does_not_hide_the_others(repo: Path, run: Run, text: str) -> None:
    add(repo, "uno")
    add(repo, "rota", text=text)
    add(repo, "dos")
    add(repo, "_template", text="a: [")

    code, document, output = run()

    assert code == 0
    assert ids(document) == ["dos", "uno"]
    assert "integrations/rota:" in warned(document)
    assert KEY not in output


def test_listing_never_loads_the_code(repo: Path, run: Run) -> None:
    (add(repo) / "adapter.py").write_text("raise RuntimeError('cargado')\n", "utf-8")

    code, document, output = run()

    assert code == 0
    assert ids(document) == ["ejemplo"]
    assert "cargado" not in output


@pytest.mark.parametrize("linked", ["folder", "file", "integrations"])
def test_a_link_is_not_read(repo: Path, run: Run, linked: str) -> None:
    outside = repo.parent / "fuera"
    real = add(outside)
    target = repo / "integrations"
    if linked == "integrations":
        target.symlink_to(outside / "integrations")
    elif linked == "folder":
        target.mkdir()
        (target / "ejemplo").symlink_to(real)
    else:
        (target / "ejemplo").mkdir(parents=True)
        (target / "ejemplo" / "integration.yaml").symlink_to(real / "integration.yaml")

    code, document, _ = run()

    assert code == 0
    assert ids(document) == []
    assert "enlace" in warned(document)


def test_outside_a_repository_nothing_is_read(repo: Path, run: Run) -> None:
    add(repo)
    shutil.rmtree(repo / ".git")

    code, document, _ = run()

    assert code == 0
    assert ids(document) == []
    assert "repositorio git" in warned(document)


@pytest.mark.parametrize("store", [".", "integrations/ejemplo"])
def test_nothing_in_the_store_is_read(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch, store: str
) -> None:
    add(repo)
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(repo / store))

    code, document, _ = run()

    assert code == 0
    assert ids(document) == []
    assert "almacén" in warned(document)


def test_a_missing_credential_only_affects_its_service(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_SECRET_OTRA", KEY)
    add(repo)
    add(repo, "otra", credentials=[{"ref": "OTRA", "required": True}])
    add(repo, "sin", credentials=[{"ref": "NADA", "required": False}], cost={"kind": "free"})

    _, document, output = run()
    found = {
        i["id"]: (i["available"], i["reasons"], i["credential_status"])
        for i in document["data"]["items"]
    }

    assert found == {
        "ejemplo": (False, ["credential_missing"], "missing"),
        "otra": (True, [], "present"),
        "sin": (True, [], "not_needed"),
    }
    assert KEY not in output


def test_in_proxy_mode_the_key_is_unknown_and_usable(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")
    add(repo)

    [item] = run()[1]["data"]["items"]

    assert (item["available"], item["credential_status"]) == (True, "unknown")


def test_a_service_of_another_machine_is_not_available(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")
    add(repo, hosts=["local"])

    [item] = run()[1]["data"]["items"]

    assert item["available"] is False
    assert item["reasons"] == ["credential_missing", "wrong_host"]


# Built in two pieces, so the scan of the repository does not take it for a key.
PLAIN_HEX = "9f8e7d6c5b4a3921" + "0fedcba987654321"


@pytest.mark.parametrize("call", ["is_dir", "is_file"])
def test_an_unreadable_folder_does_not_hide_the_later_ones(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    for name in ["aaa", "bbb", "zzz"]:
        add(repo, name)
    real = getattr(Path, call)

    def denied(path: Path) -> bool:
        if "bbb" in path.parts[-2:]:
            raise PermissionError("denied")
        return bool(real(path))

    monkeypatch.setattr(Path, call, denied)

    code, document, _ = run()

    assert code == 0
    assert ids(document) == ["aaa", "zzz"]
    assert warned(document) == "integrations/bbb: no se puede leer la carpeta"


@pytest.mark.parametrize(
    "changes",
    [
        {"name": PLAIN_HEX},
        {"license_note": f"usa {PLAIN_HEX} al pedir"},
        {"domains": [f"{PLAIN_HEX}.ejemplo.com"]},
        {"terms_url": f"https://ejemplo.com/t/{PLAIN_HEX}"},
        {PLAIN_HEX: "x"},
        {"cost": {"kind": "free", PLAIN_HEX: "x"}},
    ],
    ids=["name", "license_note", "domain", "terms_url", "key", "nested_key"],
)
def test_a_key_without_a_known_prefix_is_refused_and_not_repeated(
    repo: Path, run: Run, changes: dict[str, Any]
) -> None:
    add(repo, text=yaml.safe_dump({**EXAMPLE, **changes}))

    _, document, output = run()

    assert ids(document) == []
    assert "forma de credencial" in warned(document)
    assert PLAIN_HEX not in output


def test_a_long_path_of_words_in_the_terms_is_not_a_key(repo: Path, run: Run) -> None:
    add(repo, terms_url="https://cloud.ejemplo.com/terms/service/specific/terms/generation")

    assert ids(run()[1]) == ["ejemplo"]


@pytest.mark.parametrize("name", [PLAIN_HEX, KEY], ids=["hex", "prefixed"])
def test_a_folder_named_as_a_key_is_not_repeated(repo: Path, run: Run, name: str) -> None:
    add(repo, name, text="a: [")

    _, document, output = run()

    assert "integrations/[oculto]:" in warned(document)
    assert name not in output


def human(capsys: pytest.CaptureFixture[str]) -> str:
    assert execute(create_app(), ["--human", "integrations", "list"]) == 0
    return capsys.readouterr().out


def test_for_a_person_each_warning_is_said_once(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(repo, "rota", text="a: [")

    assert human(capsys).count("integrations/rota") == 1


@pytest.mark.parametrize("where", ["folder", "field"])
def test_no_name_from_disk_writes_a_line_of_its_own(
    repo: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    forged = "x\nfalsa: disponible\x1b[2K"
    if where == "folder":
        add(repo, forged, text="a: [")
    else:
        add(repo, text=yaml.safe_dump({**EXAMPLE, forged: "x"}))

    output = human(capsys)

    assert "\x1b" not in output
    assert not any(line.startswith("falsa") for line in output.splitlines())
    assert r"x\nfalsa" in output


def test_a_file_too_big_is_not_read(repo: Path, run: Run) -> None:
    add(repo, text=yaml.safe_dump(EXAMPLE) + "#" * (64 * 1024))

    _, document, _ = run()

    assert ids(document) == []
    assert "demasiado grande" in warned(document)


@pytest.mark.parametrize(
    "url",
    ["https://-", "https://..", "https://10.0.0.1/terms", "https://localhost", "https://a..com"],
)
def test_the_terms_are_at_an_exact_site_name(repo: Path, run: Run, url: str) -> None:
    add(repo, terms_url=url)

    _, document, _ = run()

    assert ids(document) == []
    assert "`terms_url`" in warned(document)


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "Ejemplo"},
        {"id": "a" * 49},
        {"credentials": [{"ref": "higgsfield-api", "required": True}]},
        {"cost": {"kind": "metered", "unit": "US Dollar", "estimate": "per_unit"}},
        {"terms_url": "https://.."},
    ],
)
def test_the_published_schema_refuses_the_same_names(changes: dict[str, Any]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**EXAMPLE, **changes}, load("integration.schema.json"))
