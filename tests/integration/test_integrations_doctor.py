"""Story 9.2, step 2: `mcc doctor --integration <id>`, offline unless `--online`.

The prober is faked and the keychain too: no test uses the network.
"""

import json
import os
import socket
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.integrations import wiring
from mcc.integrations.domain.reachability import HostResult, HostStatus
from tests.support.contracts import load

# Built in two pieces, so the scan of the repository does not take it for a key.
KEY = "sk_" + "Zq7Lm2Xv9Tb4" * 4

EXAMPLE: dict[str, Any] = {
    "schema_version": 1,
    "id": "ejemplo",
    "name": "Ejemplo",
    "kind": "generation",
    "capabilities": ["image.generate"],
    "adapter": None,
    "credentials": [{"ref": "EJEMPLO", "required": True}],
    "domains": ["api.ejemplo.com"],
    "download_domains": ["cdn.ejemplo.com"],
    "cost": {"kind": "free"},
    "hosts": ["cloud", "local"],
    "enabled_by_default": False,
    "license_note": "Libre",
    "terms_url": "https://ejemplo.com/terms",
}
OK = HostResult(HostStatus.REACHABLE)


class FakeProber:
    def __init__(self) -> None:
        self.results: dict[str, HostResult] = {}
        self.probed: list[str] = []
        self.within: list[float] = []
        # A clock that only moves when a probe takes time.
        self.now = 100.0
        self.takes = 0.0

    def probe(self, host: str, within: float) -> HostResult:
        self.probed.append(host)
        self.within.append(within)
        self.now += min(self.takes, within)
        return self.results.get(host, OK)


Run = Callable[..., tuple[int, dict[str, Any], str]]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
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
def prober(monkeypatch: pytest.MonkeyPatch) -> FakeProber:
    fake = FakeProber()
    monkeypatch.setattr(wiring, "_prober", lambda: fake)
    monkeypatch.setattr(wiring, "_clock", lambda: fake.now)
    return fake


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Run:
    def order(*args: str) -> tuple[int, dict[str, Any], str]:
        code = execute(create_app(), ["doctor", *args])
        out, err = capsys.readouterr()
        document = json.loads(out)
        jsonschema.validate(document, load("cli-envelope.schema.json"))
        return code, document, out + err

    return order


def add(root: Path, name: str = "ejemplo", text: str | None = None, **changes: Any) -> Path:
    folder = root / "integrations" / name
    folder.mkdir(parents=True)
    declared = {**EXAMPLE, "id": name, **changes}
    content = yaml.safe_dump(declared) if text is None else text
    (folder / "integration.yaml").write_text(content, "utf-8")
    return folder


def statuses(data: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(d["host"], d["use"], d["status"]) for d in data["domains"]]


def test_without_online_no_connection_is_attempted(
    repo: Path, run: Run, prober: FakeProber, monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []

    def refuse(*args: object, **kwargs: object) -> None:
        used.append("socket")
        raise AssertionError("no network without --online")

    for target, name in [
        (socket.socket, "connect"),
        (socket.socket, "connect_ex"),
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
    ]:
        monkeypatch.setattr(target, name, refuse)
    add(repo)

    code, document, _ = run("--integration", "ejemplo")

    assert (code, used, prober.probed) == (0, [], [])
    data = document["data"]
    assert data["integration"] == "ejemplo"
    assert data["online"] is False
    assert statuses(data) == [
        ("api.ejemplo.com", "api", "not_checked"),
        ("cdn.ejemplo.com", "download", "not_checked"),
    ]


def test_the_credential_is_told_by_name_and_never_by_value(
    repo: Path, run: Run, prober: FakeProber, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCC_SECRET_EJEMPLO", KEY)
    add(repo)

    code, document, output = run("--integration", "ejemplo", "--online")

    assert code == 0
    assert document["data"]["credentials"] == [
        {"ref": "EJEMPLO", "required": True, "status": "present"}
    ]
    assert (document["data"]["available"], document["data"]["reasons"]) == (True, [])
    assert KEY not in output


def test_a_missing_credential_is_reported_and_is_not_a_failure(
    repo: Path, run: Run, prober: FakeProber
) -> None:
    add(repo, hosts=["local"])

    code, document, _ = run("--integration", "ejemplo")

    assert code == 0
    data = document["data"]
    assert data["available"] is False
    assert data["credential_status"] == "missing"
    assert data["reasons"] == ["credential_missing"]


def test_online_probes_only_the_hosts_of_that_integration(
    repo: Path, run: Run, prober: FakeProber
) -> None:
    add(repo, download_domains=["cdn.ejemplo.com", "api.ejemplo.com"])
    add(repo, "otra", domains=["api.otra.com"])

    code, document, _ = run("--integration", "ejemplo", "--online")

    assert code == 0
    assert prober.probed == ["api.ejemplo.com", "cdn.ejemplo.com"]
    assert {d["status"] for d in document["data"]["domains"]} == {"reachable"}


@pytest.mark.parametrize(
    ("result", "retryable"),
    [
        (HostResult(HostStatus.BLOCKED, "proxy"), False),
        (HostResult(HostStatus.UNREACHABLE, "dns"), True),
        (HostResult(HostStatus.UNREACHABLE, "timeout"), True),
        (HostResult(HostStatus.UNREACHABLE, "connection"), True),
    ],
)
def test_a_host_that_is_not_reached_fails_with_the_whole_report(
    repo: Path, run: Run, prober: FakeProber, result: HostResult, retryable: bool
) -> None:
    prober.results["cdn.ejemplo.com"] = result
    add(repo)

    code, document, _ = run("--integration", "ejemplo", "--online")

    assert code == 7
    error = document["error"]
    assert error["code"] == "HOST_UNREACHABLE"
    assert error["retryable"] is retryable
    assert error["details"][result.status.value] == ["cdn.ejemplo.com"]
    assert "cdn.ejemplo.com" in error["hint"]
    assert ("Miguel" in error["hint"]) is (result.status is HostStatus.BLOCKED)
    assert [d["status"] for d in document["data"]["domains"]] == ["reachable", result.status.value]
    assert document["data"]["domains"][1]["reason"] == result.reason


def test_a_proxy_that_wants_credentials_is_not_worth_repeating(
    repo: Path, run: Run, prober: FakeProber
) -> None:
    prober.results["cdn.ejemplo.com"] = HostResult(HostStatus.UNREACHABLE, "proxy_auth")
    add(repo)

    code, document, _ = run("--integration", "ejemplo", "--online")

    error = document["error"]
    assert (code, error["code"], error["retryable"]) == (7, "HOST_UNREACHABLE", False)
    assert error["details"]["unreachable"] == ["cdn.ejemplo.com"]
    assert "credenciales del proxy" in error["hint"]
    assert "permitidos" in error["hint"]
    assert "repite" not in error["hint"]


@pytest.mark.parametrize("count", [20, 21])
@pytest.mark.parametrize("field", ["domains", "download_domains"])
def test_each_list_of_sites_has_at_most_twenty(
    repo: Path, run: Run, prober: FakeProber, field: str, count: int
) -> None:
    add(repo, "ejemplo", None, **{field: [f"s{n}.ejemplo.com" for n in range(count)]})

    code, document, _ = run("--integration", "ejemplo", "--online")

    if count == 20:
        assert code == 0
    else:
        assert (code, document["error"]["code"]) == (3, "INTEGRATION_INVALID")
        assert f"`{field}`" in document["error"]["details"]["reason"]
        assert prober.probed == []
    assert load("integration.schema.json")["properties"][field]["maxItems"] == 20


@pytest.mark.parametrize(
    "host",
    [
        "metadata.google.internal",
        "impresora.local",
        "equipo.localdomain",
        "localhost.ejemplo.com",
        "nip.io",
        "10.0.0.1.nip.io",
        "app.sslip.io",
    ],
)
@pytest.mark.parametrize("field", ["domains", "download_domains"])
def test_an_internal_name_is_never_a_service(
    repo: Path, run: Run, prober: FakeProber, field: str, host: str
) -> None:
    add(repo, "ejemplo", None, **{field: [host]})

    code, document, _ = run("--integration", "ejemplo", "--online")

    assert (code, document["error"]["code"]) == (3, "INTEGRATION_INVALID")
    reason = document["error"]["details"]["reason"]
    assert f"`{field}.0`" in reason
    assert "nunca es un servicio público" in reason
    assert prober.probed == []


def test_a_name_that_only_looks_like_an_internal_one_is_taken(
    repo: Path, run: Run, prober: FakeProber
) -> None:
    add(repo, domains=["internal.ejemplo.com", "snip.io", "mylocalhost.com"])

    assert run("--integration", "ejemplo", "--online")[0] == 0


def test_the_probes_stop_at_sixty_seconds_and_no_site_is_dropped(
    repo: Path, run: Run, prober: FakeProber
) -> None:
    hosts = [f"s{n}.ejemplo.com" for n in range(9)]
    add(repo, domains=hosts, download_domains=[])
    prober.takes = 8.0

    code, document, _ = run("--integration", "ejemplo", "--online")

    assert prober.probed == hosts[:8]
    assert prober.within == [60.0, 52.0, 44.0, 36.0, 28.0, 20.0, 12.0, 4.0]
    domains = document["data"]["domains"]
    assert [d["host"] for d in domains] == hosts
    assert (domains[8]["status"], domains[8]["reason"]) == ("not_checked", "deadline")
    error = document["error"]
    assert (code, error["code"], error["retryable"]) == (7, "HOST_UNREACHABLE", True)
    assert error["details"]["not_probed"] == ["s8.ejemplo.com"]
    assert "60 s" in error["hint"]


@pytest.mark.parametrize(
    ("result", "headline"),
    [
        (OK, "ejemplo: disponible"),
        (HostResult(HostStatus.BLOCKED, "proxy"), "ejemplo: no disponible: no se llega"),
        (HostResult(HostStatus.UNREACHABLE, "dns"), "ejemplo: no disponible: no se llega"),
        (HostResult(HostStatus.NOT_CHECKED, "deadline"), "ejemplo: sin comprobar"),
    ],
)
def test_for_a_person_the_headline_says_what_the_probe_found(
    repo: Path,
    prober: FakeProber,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    result: HostResult,
    headline: str,
) -> None:
    monkeypatch.setenv("MCC_SECRET_EJEMPLO", KEY)
    prober.results["cdn.ejemplo.com"] = result
    add(repo)

    execute(create_app(), ["--human", "doctor", "--integration", "ejemplo", "--online"])
    captured = capsys.readouterr()

    assert any(line.startswith(headline) for line in (captured.out + captured.err).splitlines())


@pytest.mark.parametrize("name", ["nada", "_template", "../ejemplo", KEY, ""])
def test_an_unknown_id_is_not_found_and_not_repeated(
    repo: Path, run: Run, prober: FakeProber, name: str
) -> None:
    add(repo)
    add(repo, "_template")

    code, document, output = run("--integration", name, "--online")

    assert code == 4
    assert document["error"]["code"] == "INTEGRATION_NOT_FOUND"
    assert prober.probed == []
    assert KEY not in output


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"kind": "magic"}, "kind"),
        ({"domains": ["*.a.com"]}, "domains.0"),
        ({"license_note": KEY}, "license_note"),
    ],
)
def test_a_broken_declaration_is_invalid_and_names_the_field(
    repo: Path, run: Run, prober: FakeProber, changes: dict[str, Any], field: str
) -> None:
    add(repo, **changes)

    code, document, output = run("--integration", "ejemplo", "--online")

    assert code == 3
    error = document["error"]
    assert error["code"] == "INTEGRATION_INVALID"
    assert f"`{field}`" in error["details"]["reason"]
    assert error["details"]["path"] == "integrations/ejemplo"
    assert prober.probed == []
    assert KEY not in output


def test_a_linked_folder_is_not_read(
    repo: Path, run: Run, prober: FakeProber, tmp_path: Path
) -> None:
    target = add(tmp_path / "fuera")
    (repo / "integrations").mkdir()
    (repo / "integrations" / "ejemplo").symlink_to(target)

    code, document, _ = run("--integration", "ejemplo", "--online")

    assert (code, document["error"]["code"]) == (3, "INTEGRATION_INVALID")
    assert prober.probed == []


def test_outside_a_repository_nothing_is_found(
    repo: Path, run: Run, prober: FakeProber, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(tmp_path / "suelta")
    monkeypatch.chdir(tmp_path / "suelta")

    code, document, _ = run("--integration", "ejemplo")

    assert (code, document["error"]["code"]) == (4, "INTEGRATION_NOT_FOUND")
    assert "repositorio git" in document["error"]["details"]["reason"]


@pytest.mark.parametrize(
    "args",
    [["--online"], ["--integration", "ejemplo", "--profile", "core"]],
)
def test_the_new_options_do_not_mix(repo: Path, run: Run, args: list[str]) -> None:
    code, document, _ = run(*args)

    assert (code, document["error"]["code"]) == (2, "USAGE_ERROR")


@pytest.mark.parametrize("broken", [False, True])
def test_for_a_person_no_name_from_disk_writes_a_line_of_its_own(
    repo: Path, prober: FakeProber, capsys: pytest.CaptureFixture[str], broken: bool
) -> None:
    forged = "x\nfalsa: reachable\x1b[2K"
    add(repo, **({forged: "x"} if broken else {}))

    code = execute(create_app(), ["--human", "doctor", "--integration", "ejemplo"])
    output = capsys.readouterr().out

    assert code == (3 if broken else 0)
    assert "\x1b" not in output
    assert not any(line.startswith("falsa") for line in output.splitlines())
    assert (r"x\nfalsa" if broken else "api.ejemplo.com") in output


def test_the_new_codes_are_published() -> None:
    errors = load("error-codes.json")["errors"]

    assert errors["HOST_UNREACHABLE"] == {"exit_code": 7}
    assert errors["INTEGRATION_NOT_FOUND"] == {"exit_code": 4}
    assert errors["INTEGRATION_INVALID"] == {"exit_code": 3}
