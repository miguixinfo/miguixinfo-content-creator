"""Story 9.6, first part: `.mcp.json` and `guard.json` under `mcc integrations validate`.

No test uses the network, and no server is launched.
"""

import json
import socket
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).parents[2]
# Built in pieces, so the scan of the repository does not take it for a key.
KEY = "sk_" + "Zq7Lm2Xv9Tb4" * 4
HEX = "9f8e7d6c5b4a3921" + "0fedcba987654321"
URL = "https://mcp.ejemplo.com/mcp"
DIGEST = "@sha256:" + "0a" * 32

Run = Callable[[], tuple[int, dict[str, Any], str]]


def integration(
    root: Path,
    name: str,
    paid: bool = False,
    domains: tuple[str, ...] = ("mcp.ejemplo.com",),
    guard: dict[str, Any] | str | None = None,
    **changes: Any,
) -> Path:
    """A folder with a valid declaration and its `guard.json` (`""` for none)."""
    folder = root / "integrations" / name
    folder.mkdir(parents=True)
    cost = {"kind": "metered", "unit": "usd", "estimate": "unknown"} if paid else {"kind": "free"}
    declared = {
        "schema_version": 1,
        "id": name,
        "name": "Ejemplo",
        "kind": "stock",
        "capabilities": ["stock.search"],
        "adapter": None,
        "credentials": [],
        "domains": list(domains),
        "download_domains": [],
        "cost": cost,
        "hosts": ["cloud"],
        "enabled_by_default": False,
        "license_note": "Nota",
        "terms_url": "https://ejemplo.com/terms",
    }
    (folder / "integration.yaml").write_text(yaml.safe_dump(declared), "utf-8")
    if guard == "":
        return folder
    if not isinstance(guard, str):
        guard = json.dumps(
            {
                "schema_version": 1,
                "mcp_url": URL,
                "mcp_command": None,
                "mcp_servers": [name],
                "free_tools": [],
                "mcp_env": [],
                "paid_hosts": list(domains) if paid else [],
                "unit": "usd" if paid else None,
                **(guard or {}),
                **changes,
            }
        )
    (folder / "guard.json").write_text(guard, "utf-8")
    return folder


def local(root: Path, command: list[str], env: tuple[str, ...] = ()) -> None:
    """A free integration whose server is launched by `command` with the variables `env`."""
    integration(root, "ejemplo", mcp_url=None, mcp_command=command, mcp_env=list(env))


def configure(root: Path, servers: dict[str, Any]) -> None:
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": servers}), "utf-8")


def http(**changes: Any) -> dict[str, Any]:
    return {"type": "http", "url": URL, **changes}


def stdio(*command: str, **changes: Any) -> dict[str, Any]:
    return {"command": command[0], "args": list(command[1:]), **changes}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("MCC_CONTENT_ROOT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "repo"
    folder.mkdir()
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
        return code, document, out + err

    return order


def passes(run: Run) -> None:
    code, document, _ = run()
    assert code == 0, document["data"]["problems"]


def refused(run: Run, *secrets: str) -> list[tuple[str, str]]:
    """Exit 3 with `INTEGRATION_INVALID`, saying none of `secrets`; (folder, field) pairs."""
    code, document, output = run()
    assert code == 3, document
    assert document["error"]["code"] == "INTEGRATION_INVALID"
    assert "Traceback" not in output
    for secret in secrets:
        assert secret not in output
    return [(p["folder"], p["field"]) for p in document["data"]["problems"]]


def fields(run: Run, *secrets: str) -> list[str]:
    return [field for folder, field in refused(run, *secrets) if folder == ".mcp.json"]


def test_the_real_configuration_is_empty_and_valid(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INV-2: `.mcp.json` is born empty; the real folders agree with their `guard.json`."""
    file = ROOT / ".mcp.json"
    assert not file.is_symlink()
    assert json.loads(file.read_text("utf-8")) == {"mcpServers": {}}
    monkeypatch.delenv("MCC_CONTENT_ROOT", raising=False)
    monkeypatch.chdir(ROOT)
    passes(run)


def test_declared_free_servers_with_variables_or_oauth_pass(repo: Path, run: Run) -> None:
    integration(repo, "ejemplo", mcp_servers=["ejemplo", "Otro-Servidor"])
    configure(
        repo,
        {
            "ejemplo": http(headers={"Authorization": "Bearer ${EJEMPLO_TOKEN}"}),
            # OAuth: no header. The name is compared without case or punctuation.
            "otro_servidor": http(oauth={"clientId": "ejemplo", "callbackPort": 8080}),
        },
    )

    passes(run)


def test_without_the_file_there_is_nothing_to_check(repo: Path, run: Run) -> None:
    passes(run)


@pytest.mark.parametrize(
    ("change", "field", "secret"),
    [
        ({"headers": {"Authorization": f"Bearer {KEY}"}}, "headers.Authorization", KEY),
        ({"headers": {"Authorization": "Bearer abc"}}, "headers.Authorization", "Bearer abc"),
        ({"headers": {"X-Cualquiera": "valor-corto"}}, "headers.X-Cualquiera", "valor-corto"),
        ({"headers": {"Accept": KEY}}, "headers.Accept", KEY),
        ({"url": f"https://yo:{'clave'}@mcp.ejemplo.com/mcp"}, "url", "yo:clave"),
        ({"url": f"{URL}?api_key=abc123"}, "url", "abc123"),
        ({"url": f"{URL}?q={KEY}"}, "url", KEY),
        ({"url": f"{URL}/{HEX}"}, "url", HEX),
    ],
)
def test_a_written_credential_of_a_remote_server_is_refused(
    repo: Path, run: Run, change: dict[str, Any], field: str, secret: str
) -> None:
    integration(repo, "ejemplo")
    configure(repo, {"ejemplo": http(**change)})

    assert f"mcpServers.ejemplo.{field}" in fields(run, secret)


PACKAGE = ["npx", "-y", "paquete@1.2.3"]


@pytest.mark.parametrize(
    ("extra", "env", "field", "secret"),
    [
        ([], {"EJEMPLO_API_KEY": "abc123"}, "env.EJEMPLO_API_KEY", "abc123"),
        ([], {"PASSWORD": "abc"}, "env.PASSWORD", '"abc"'),
        ([], {"OTRA": KEY}, "env.OTRA", KEY),
        (["--api-key", "abc123"], {}, "args.3", "abc123"),
        (["--token=abc123"], {}, "args.2", "abc123"),
        ([KEY], {}, "args.2", KEY),
        (["--header", "Authorization: abc123"], {}, "args.3", "abc123"),
        (["--header=X-Cualquiera: abc123"], {}, "args.2", "abc123"),
        (["-HX-Cualquiera: abc123"], {}, "args.2", "abc123"),
        (["--headers", "Authorization: abc123"], {}, "args.3", "abc123"),
        (["https://yo:clave@ejemplo.com"], {}, "args.2", "yo:clave"),
        (["https://ejemplo.com/?token=abc123"], {}, "args.2", "abc123"),
    ],
)
def test_a_written_credential_of_a_launched_server_is_refused(
    repo: Path, run: Run, extra: list[str], env: dict[str, str], field: str, secret: str
) -> None:
    command = [*PACKAGE, *extra]
    local(repo, PACKAGE, tuple(env))
    configure(repo, {"ejemplo": stdio(*command, env=env)})

    assert f"mcpServers.ejemplo.{field}" in fields(run, secret)


def test_references_in_env_args_and_address_pass(repo: Path, run: Run) -> None:
    command = [*PACKAGE, "--api-key", "${TOKEN}", "--header", "Authorization: Bearer ${TOKEN}"]
    local(repo, command, ("API_KEY", "NIVEL"))
    configure(repo, {"ejemplo": stdio(*command, env={"API_KEY": "${TOKEN}", "NIVEL": "info"})})
    passes(run)

    url = "https://${USUARIO}:${TOKEN}@mcp.ejemplo.com/mcp?token=${TOKEN}"
    configure(repo, {"ejemplo": http(url=url)})
    # Declared with another address, but with no written credential.
    assert fields(run) == ["mcpServers.ejemplo"]


@pytest.mark.parametrize(
    "server",
    [
        http(headers={"Authorization": "Bearer ${EJEMPLO_TOKEN:-abc123}"}),
        http(url=f"{URL}?token=${{EJEMPLO_TOKEN:-abc123}}"),
        stdio(*PACKAGE, env={"API_KEY": "${EJEMPLO_TOKEN:-abc123}"}),
        stdio(*PACKAGE, "--api-key", "${EJEMPLO_TOKEN:-abc123}"),
    ],
)
def test_a_default_value_is_refused(repo: Path, run: Run, server: dict[str, Any]) -> None:
    integration(repo, "ejemplo")
    configure(repo, {"ejemplo": server})

    assert any(f.startswith("mcpServers.ejemplo.") for f in fields(run, "abc123"))


@pytest.mark.parametrize(
    "server",
    [
        {"otro": http()},
        {"ejemplo": http(url="https://mcp.ejemplo.com/otra")},
        {"ejemplo": {"type": "sse", "url": "https://otro.ejemplo.com/mcp"}},
        {"ejemplo": stdio(*PACKAGE)},
    ],
)
def test_a_server_is_declared_with_its_name_and_address(
    repo: Path, run: Run, server: dict[str, Any]
) -> None:
    integration(repo, "ejemplo")
    configure(repo, server)

    assert fields(run) == [f"mcpServers.{next(iter(server))}"]


@pytest.mark.parametrize(
    "command",
    [
        ["npx", "paquete@1.2.3"],
        ["npx", "--yes", "@ambito/paquete@1.2.3-rc.1", "--puerto", "1"],
        ["uvx", "paquete@1.2.3"],
        ["uvx", "--from", "paquete==1.2.3", "orden"],
        ["docker", "run", "-i", "--rm", "-e", "TOKEN", f"ghcr.io/ejemplo/mcp{DIGEST}"],
    ],
)
def test_an_exact_version_passes(repo: Path, run: Run, command: list[str]) -> None:
    local(repo, command, ("TOKEN",))
    configure(repo, {"ejemplo": stdio(*command)})

    passes(run)


@pytest.mark.parametrize(
    "command",
    [
        ["npx", "paquete"],
        ["npx", "paquete@latest"],
        ["npx", "paquete@^1.2"],
        ["npx", "paquete@1.2"],
        ["npx", "-y", "@ambito/paquete"],
        ["npx", "-p", "otro", "paquete@1.2.3"],
        ["npx", "github:ejemplo/mcp"],
        ["uvx", "paquete"],
        ["uvx", "--from", "git+https://github.com/ejemplo/mcp", "orden"],
        ["uvx", "--from", "paquete>=1.2.3", "orden"],
        ["uvx", "--with", "otro", "paquete@1.2.3"],
        ["docker", "run", "-i", "ejemplo/mcp:1.2.3"],
        ["docker", "run", "--entrypoint", "sh", f"ejemplo/mcp{DIGEST}"],
        ["node", "server.js"],
        ["/tmp/npx", "paquete@1.2.3"],
        ["bash", "-c", "npx paquete@1.2.3"],
    ],
)
def test_what_is_not_pinned_is_refused(repo: Path, run: Run, command: list[str]) -> None:
    local(repo, command)
    configure(repo, {"ejemplo": stdio(*command)})

    [field] = fields(run)
    assert field in ("mcpServers.ejemplo.args", "mcpServers.ejemplo.command")


@pytest.mark.parametrize("name", ["npm_config_registry", "NODE_OPTIONS", "PATH"])
def test_a_variable_that_changes_the_program_is_refused(repo: Path, run: Run, name: str) -> None:
    local(repo, PACKAGE)
    configure(repo, {"ejemplo": stdio(*PACKAGE, env={name: "x"})})

    assert fields(run) == [f"mcpServers.ejemplo.env.{name}"]


def test_nothing_is_launched_or_connected(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    connections: list[object] = []
    monkeypatch.setattr(socket.socket, "connect", lambda *args: connections.append(args))
    marker = repo / "lanzado"
    program = repo / "npx"
    program.write_text(f"#!/bin/sh\ntouch {marker}\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{repo}:/usr/bin:/bin")
    integration(repo, "remoto")
    local(repo, PACKAGE)
    configure(repo, {"ejemplo": stdio(*PACKAGE), "remoto": http()})

    passes(run)
    assert not marker.exists()
    assert connections == []


ELEVENLABS = "https://api.elevenlabs.io/v1/mcp"
HIGGSFIELD = "https://mcp.higgsfield.ai/mcp"


@pytest.mark.parametrize(
    "server",
    [
        {"elevenlabs": {"type": "http", "url": ELEVENLABS}},
        {"Eleven-Labs": http()},
        {"inocente": {"type": "http", "url": "https://API.ElevenLabs.io./v1/mcp"}},
        {"inocente": stdio("npx", "mcp-remote@1.0.0", ELEVENLABS)},
        {"higgsfield": {"type": "http", "url": HIGGSFIELD}},
        {"inocente": stdio("npx", "mcp-remote@1.0.0", HIGGSFIELD)},
    ],
)
def test_a_paid_server_is_refused(repo: Path, run: Run, server: dict[str, Any]) -> None:
    """INV-5.16."""
    name = next(iter(server))
    for service, url in (("elevenlabs", ELEVENLABS), ("higgsfield", HIGGSFIELD)):
        integration(repo, service, paid=True, domains=(url.split("/")[2],), mcp_url=url)
    configure(repo, server)

    code, document, _ = run()
    assert code == 3
    [problem] = [p for p in document["data"]["problems"] if p["folder"] == ".mcp.json"]
    assert problem["field"] == f"mcpServers.{name}"
    assert "cobra" in problem["message"]


def test_a_free_integration_does_not_make_a_paid_address_free(repo: Path, run: Run) -> None:
    host = "api.elevenlabs.io"
    integration(repo, "elevenlabs", paid=True, domains=(host,), mcp_url=ELEVENLABS)
    integration(repo, "gratis", domains=(host,), mcp_url=ELEVENLABS)
    configure(repo, {"gratis": {"type": "http", "url": ELEVENLABS}})

    assert fields(run) == ["mcpServers.gratis"]


@pytest.mark.parametrize("url", [ELEVENLABS, HIGGSFIELD])
def test_the_paid_addresses_are_refused_with_the_real_folders(
    repo: Path, run: Run, url: str
) -> None:
    folder = repo / "integrations" / "elevenlabs"
    folder.mkdir(parents=True)
    for name in ("integration.yaml", "guard.json"):
        source = ROOT / "integrations" / "elevenlabs" / name
        (folder / name).write_bytes(source.read_bytes())
    configure(repo, {"voz": {"type": "http", "url": url}})

    assert fields(run) == ["mcpServers.voz"]


@pytest.mark.parametrize(
    "content",
    [
        b"{",
        b"\xff\xfe",
        b"[]",
        b"{}",
        b'{"mcpServers": []}',
        b'{"mcpServers": {"a": 1}}',
        b'{"mcpServers": {}, "otro": 1}',
        b'{"mcpServers": {}, "mcpServers": {}}',
        b'{"mcpServers": {"a": {"url": "x", "url": "y"}}}',
        b'{"mcpServers": {"a": NaN}}',
        b'{"mcpServers": {}}' + b" " * 70_000,
        b"[" * 60_000,
        b'{"mcpServers": {"a": {"type": "http", "url": "https://[x"}}}',
        b'{"mcpServers": {"a": {"url": "https://mcp.ejemplo.com/mcp"}}}',
        b'{"mcpServers": {"a": {"type": "raro", "url": "https://mcp.ejemplo.com/mcp"}}}',
        b'{"mcpServers": {"a": {"type": ["http"]}}}',
        b'{"mcpServers": {"a": {"type": "http"}}}',
        b'{"mcpServers": {"a": {"type": "http", "url": 1, "headers": [], "oauth": 1}}}',
        b'{"mcpServers": {"a": {"command": 1}}}',
        b'{"mcpServers": {"a": {"command": "npx", "args": "x", "env": []}}}',
        b'{"mcpServers": {"a": {"command": "npx", "args": [1], "env": {"A": 1}}}}',
        b'{"mcpServers": {"a": {"headersHelper": "x", "command": "npx"}}}',
        b'{"mcpServers": {"a": {"x": [[[[[[[[[[[[1]]]]]]]]]]]]}}}',
    ],
)
def test_a_malformed_file_is_refused(repo: Path, run: Run, content: bytes) -> None:
    (repo / ".mcp.json").write_bytes(content)

    assert refused(run)


def test_too_many_servers_are_refused(repo: Path, run: Run) -> None:
    configure(repo, {f"s{number}": http() for number in range(21)})

    assert fields(run) == ["mcpServers"]


@pytest.mark.parametrize("kind", ["link", "dangling", "folder"])
def test_what_is_not_a_real_file_is_refused(repo: Path, run: Run, kind: str) -> None:
    file = repo / ".mcp.json"
    if kind == "folder":
        file.mkdir()
    else:
        target = repo / "otro.json"
        if kind == "link":
            target.write_text('{"mcpServers": {}}')
        file.symlink_to(target)

    assert fields(run) == ["file"]


def test_outside_git_or_inside_the_store_it_is_not_read(
    tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MCC_CONTENT_ROOT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".mcp.json").write_text('{"mcpServers": {}}')

    assert fields(run) == ["file"]


def test_a_repository_inside_the_store_is_not_read(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(repo, {})
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(repo.parent))

    assert fields(run) == ["file"]


def test_a_key_as_a_name_is_not_repeated(repo: Path, run: Run) -> None:
    configure(repo, {KEY: http(headers={HEX: "x"}, **{"y": KEY})})

    assert fields(run, KEY, HEX)


@pytest.mark.parametrize(
    ("paid", "guard", "field"),
    [
        (True, "", "guard.json"),
        (True, "{", "guard.json"),
        (True, '{"a": 1, "a": 2}', "guard.json"),
        (False, {"extra": 1}, "extra"),
        (False, {"schema_version": 2}, "schema_version"),
        (False, {"mcp_url": "http://mcp.ejemplo.com"}, "mcp_url"),
        (False, {"free_tools": [KEY]}, "guard.json"),
        (False, {"free_tools": [1]}, "free_tools.0"),
        (False, {"mcp_command": [KEY]}, "guard.json"),
        (True, {"paid_hosts": []}, "paid_hosts"),
        (True, {"unit": None}, "unit"),
        (False, {"paid_hosts": ["mcp.ejemplo.com"]}, "paid_hosts"),
        (False, {"unit": "usd"}, "unit"),
        (False, {"mcp_url": "https://otro.ejemplo.com/mcp"}, "mcp_url"),
        (False, {"mcp_servers": []}, "mcp_servers"),
    ],
)
def test_guard_agrees_with_the_declaration(
    repo: Path, run: Run, paid: bool, guard: dict[str, Any] | str, field: str
) -> None:
    integration(repo, "ejemplo", paid=paid, guard=guard)

    assert ("integrations/ejemplo", field) in refused(run, KEY)


def test_a_free_integration_needs_no_guard(repo: Path, run: Run) -> None:
    integration(repo, "ejemplo", guard="")

    passes(run)


def guarded(run: Run, *secrets: str) -> list[str]:
    """The fields of the `guard.json` problems."""
    return [f for folder, f in refused(run, *secrets) if folder == "integrations/ejemplo"]


def launched(repo: Path, *extra: str, env: dict[str, str] | None = None) -> None:
    """`.mcp.json` asks for `extra` after a well declared package and its variables."""
    local(repo, PACKAGE, tuple(env or {}))
    configure(repo, {"ejemplo": stdio(*PACKAGE, *extra, env=env or {})})


UUID = "3f2b8c1a-9d4e-4f6a-" + "8b2c-7e5d1a0c9f34"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EJ_CLAVE", "abc123"),
        ("CONTRASENA", "abc123"),
        ("EJ_JWT", "abc123"),
        ("CREDS", "abc123"),
        ("EJ_JWT", "12345"),
        ("NEUTRA", "abc123"),
        ("NEUTRA", UUID),
        ("NEUTRA", "123456789012"),
        ("NEUTRA", "${A}abc123"),
    ],
)
def test_a_variable_of_env_is_a_reference_or_a_harmless_literal(
    repo: Path, run: Run, name: str, value: str
) -> None:
    launched(repo, env={name: value})

    assert fields(run, value) == [f"mcpServers.ejemplo.env.{name}"]


@pytest.mark.parametrize("value", ["${OTRA}", "true", "FALSE", "8080", "debug", ""])
def test_a_harmless_variable_of_env_passes(repo: Path, run: Run, value: str) -> None:
    launched(repo, env={"NEUTRA": value})

    passes(run)


@pytest.mark.parametrize(
    ("extra", "position"),
    [
        (['--config={"apiKey":"abc123"}'], 2),
        (['{"apiKey":"abc123"}'], 2),
        (["--clave", "abc123"], 3),
        (["--headers=Authorization: abc123"], 2),
        (["--api-key", "-abc123"], 3),
        (["--api-key", "--abc"], 3),
        (["-abc123"], 2),
        (["--opcion", "abc123"], 3),
        (["--opcion=abc123"], 2),
        (["NEUTRA=abc123"], 2),
        (["--header", 'Accept: {"apiKey":"abc123"}'], 3),
        (["https://mcp.ejemplo.com/mcp?q=abc123"], 2),
        ([f"https://mcp.ejemplo.com/{UUID}"], 2),
    ],
)
def test_an_argument_is_a_reference_or_a_known_literal(
    repo: Path, run: Run, extra: list[str], position: int
) -> None:
    launched(repo, *extra)

    assert f"mcpServers.ejemplo.args.{position}" in fields(run, "abc123", UUID)


@pytest.mark.parametrize(
    ("oauth", "field"),
    [
        ({"clientId": {"clientSecret": "abc123"}}, "oauth.clientId"),
        ({"clientId": '{"clientSecret":"abc123"}'}, "oauth.clientId"),
        ({"clientSecret": "abc123"}, "oauth"),
        ({"callbackPort": "abc123"}, "oauth.callbackPort"),
    ],
)
def test_oauth_is_typed(repo: Path, run: Run, oauth: dict[str, Any], field: str) -> None:
    integration(repo, "ejemplo")
    configure(repo, {"ejemplo": http(oauth=oauth)})

    assert f"mcpServers.ejemplo.{field}" in fields(run, "abc123")


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        (["--api-key", "abc123"], "mcp_command.4"),
        (["--api-key", "${X:-abc123}"], "mcp_command.4"),
        (["--opcion", "abc123"], "mcp_command.4"),
        (["https://otro.ejemplo.net/mcp"], "mcp_command.3"),
    ],
)
def test_the_command_of_guard_is_checked_too(
    repo: Path, run: Run, extra: list[str], field: str
) -> None:
    """INV-2: `guard.json` is in git."""
    local(repo, [*PACKAGE, *extra])

    assert field in guarded(run, "abc123")


@pytest.mark.parametrize(
    "command", [["npx", "paquete"], ["node", "server.js"], ["uvx", "--from", "p==1.2.3", "bash"]]
)
def test_the_command_of_guard_is_pinned_too(repo: Path, run: Run, command: list[str]) -> None:
    local(repo, command)

    assert guarded(run)


@pytest.mark.parametrize(
    "command",
    [
        ["npx", "p@1.2.3-a..b"],
        ["npx", "p@1.2.3-01"],
        ["npx", "p@01.2.3"],
        ["npx", "p@1.2.3+a..b"],
        ["npx", "p@1.2.\u0663"],
        ["uvx", "p@1.2.\u0663"],
        ["npx", "npm@10.0.0", "exec", "-y", "evil@latest"],
        ["npx", "node@22.0.0", "-e", "x"],
        ["uvx", "python@3.12.1", "-c", "x"],
        ["uvx", "--from", "p==1.2.3", "bash", "-c", "npx evil"],
        ["uvx", "--from", "p==1.2.3", "/bin/sh"],
        ["uvx", "--from", "p==1.2.3", "Python3.12"],
        ["uvx", "--from", "p==1.2.3", "--with"],
        ["uvx", "--from", "pip==1.2.3", "orden"],
    ],
)
def test_a_launcher_or_a_mutable_tag_is_not_pinned(
    repo: Path, run: Run, command: list[str]
) -> None:
    local(repo, command)
    configure(repo, {"ejemplo": stdio(*command)})

    assert "mcpServers.ejemplo.args" in fields(run)


@pytest.mark.parametrize("version", ["1.2.3-alpha.1.x-y+build.007", "10.20.30"])
def test_a_semver_version_passes(repo: Path, run: Run, version: str) -> None:
    command = ["npx", f"paquete@{version}"]
    local(repo, command)
    configure(repo, {"ejemplo": stdio(*command)})

    passes(run)


@pytest.mark.parametrize(
    "name",
    [
        "XDG_CONFIG_HOME",
        "HTTPS_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "NODE_EXTRA_CA_CERTS",
        "NODE_OPTIONS",
        "PYTHONHOME",
        "PYTHONPATH",
        "BASH_ENV",
        "ENV",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "Path",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "DYLD_INSERT_LIBRARIES",
        "NPM_CONFIG_REGISTRY",
        "UV_INDEX_URL",
        "PIP_INDEX_URL",
        "DOCKER_HOST",
    ],
)
def test_a_redirect_is_refused_even_if_declared(repo: Path, run: Run, name: str) -> None:
    launched(repo, env={name: "${X}"})

    problems = refused(run)
    assert (".mcp.json", f"mcpServers.ejemplo.env.{name}") in problems
    assert ("integrations/ejemplo", "mcp_env.0") in problems


def test_a_variable_that_is_not_declared_is_refused(repo: Path, run: Run) -> None:
    local(repo, PACKAGE, ("NEUTRA",))
    configure(repo, {"ejemplo": stdio(*PACKAGE, env={"OTRA": "${X}"})})

    assert fields(run) == ["mcpServers.ejemplo.env.OTRA"]


def test_docker_variables_follow_the_same_rules(repo: Path, run: Run) -> None:
    command = ["docker", "run", "-e", "HTTPS_PROXY", "-e", "NEUTRA=abc123", f"img{DIGEST}"]
    local(repo, command, ("NEUTRA",))
    configure(repo, {"ejemplo": stdio(*command)})

    assert {"mcpServers.ejemplo.args.2", "mcpServers.ejemplo.args.4"} <= set(fields(run, "abc123"))


@pytest.mark.parametrize(
    "written",
    [
        "https://%41pi.elevenlabs.io/v1",
        "https://%2541pi.elevenlabs.io/v1",
        "https://\uff41pi.elevenlabs.io/v1",
        "https://api\u3002elevenlabs\uff0eio/v1",
        "https://api.eleven\tlabs.io/v1",
        "https://api.eleven\u200blabs.io/v1",
        "https://%EF%BD%81pi.elevenlabs.io/v1",
    ],
)
def test_a_disguised_paid_site_is_refused(repo: Path, run: Run, written: str) -> None:
    """INV-5.16."""
    host = "api.elevenlabs.io"
    integration(repo, "elevenlabs", paid=True, domains=(host,), mcp_url=ELEVENLABS)
    launched(repo, env={"BASE_URL": written})

    code, document, _ = run()
    assert code == 3
    assert any("cobra" in p["message"] for p in document["data"]["problems"])


def test_a_paid_site_is_found_in_any_value(repo: Path, run: Run) -> None:
    host = "api.elevenlabs.io"
    integration(repo, "elevenlabs", paid=True, domains=(host,), mcp_url=ELEVENLABS)
    integration(repo, "ejemplo")
    configure(repo, {"ejemplo": http(otro={"a": [f"%41{host[1:]}"]})})

    code, document, _ = run()
    assert code == 3
    assert any("cobra" in p["message"] for p in document["data"]["problems"])


@pytest.mark.parametrize("value", ["x", "${X}"])
@pytest.mark.parametrize(
    "change", [lambda n, v: {"headers": {n: v}}, lambda n, v: {n: v}], ids=["header", "key"]
)
def test_a_name_that_is_not_a_name_is_hidden(
    repo: Path, run: Run, value: str, change: Callable[[str, str], dict[str, Any]]
) -> None:
    integration(repo, "ejemplo")
    configure(repo, {"ejemplo": http(**change("X-Api-Key: abc123", value))})

    assert any("[oculto]" in field for field in fields(run, "abc123"))


def test_the_name_of_a_variable_is_a_name(repo: Path, run: Run) -> None:
    launched(repo, env={"A=abc123": "${X}"})

    problems = refused(run, "abc123")
    assert (".mcp.json", "mcpServers.ejemplo.env.[oculto]") in problems


@pytest.mark.parametrize("url", ["${MCP_URL}", "https://${SITIO}/mcp", "http://mcp.ejemplo.com"])
def test_the_destination_of_a_bridge_is_a_literal(repo: Path, run: Run, url: str) -> None:
    command = ["npx", "mcp-remote@1.0.0", url]
    local(repo, command)
    configure(repo, {"ejemplo": stdio(*command)})

    problems = refused(run)
    assert (".mcp.json", "mcpServers.ejemplo.args.1") in problems
    assert ("integrations/ejemplo", "mcp_command.2") in problems


@pytest.mark.parametrize("kind", ["publishing", "storage"])
def test_a_server_that_writes_outside_is_refused(repo: Path, run: Run, kind: str) -> None:
    folder = integration(repo, "ejemplo")
    file = folder / "integration.yaml"
    file.write_text(file.read_text("utf-8").replace("kind: stock", f"kind: {kind}"), "utf-8")
    configure(repo, {"ejemplo": http()})

    assert fields(run) == ["mcpServers.ejemplo"]


@pytest.mark.parametrize("where", ["value", "name"])
def test_a_very_long_text_is_refused_at_once(repo: Path, run: Run, where: str) -> None:
    long = "${" * 30_000
    integration(repo, "ejemplo")
    server = http(headers={"Accept": long}) if where == "value" else http(headers={long: "x"})
    configure(repo, {"ejemplo": server})

    started = time.monotonic()
    assert fields(run)
    assert time.monotonic() - started < 3


@pytest.mark.parametrize(
    ("url", "secret"),
    [
        ("https://yo:cl'ave@mcp.ejemplo.com/mcp", "cl'ave"),
        (f"{URL}#pwd=zq1", "zq1"),
    ],
)
def test_user_and_fragment_of_an_address(repo: Path, run: Run, url: str, secret: str) -> None:
    integration(repo, "ejemplo", mcp_url=URL)
    configure(repo, {"ejemplo": http(url=url)})

    assert "mcpServers.ejemplo.url" in fields(run, secret)


def test_the_site_of_the_paid_address_is_a_paid_site(repo: Path, run: Run) -> None:
    integration(repo, "ejemplo", paid=True, domains=("otro.ejemplo.com",))

    assert guarded(run) == ["paid_hosts"]
