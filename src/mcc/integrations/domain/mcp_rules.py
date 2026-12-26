"""What `.mcp.json` may say (story 9.6): no written credential, only free declared servers
and exact versions. Pure rules: nothing is read, connected or launched.

Where a value could carry a key it is checked against what is admitted (a `${VAR}` reference
or a harmless literal), not against what a key looks like.

Every breach is `(field, message)`; neither ever repeats a value.
"""

import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import unquote, urlsplit

from mcc.shared.domain.secrets import (
    REDACTED,
    has_secret_prefix,
    is_credential_parameter,
    is_plain_identifier,
    looks_secret,
    looks_secret_strict,
    shown_found,
)
from mcc.shared.domain.text import printable

FILE: Final = ".mcp.json"
ROOT: Final = "mcpServers"
MAX_SERVERS: Final = 20
# Checked before any pattern runs: some take very long on a long text.
MAX_VALUE: Final = 4096
_MAX_SHOWN: Final = 80
_MAX_DEPTH: Final = 8
_MAX_DECODINGS: Final = 8

_REMOTE: Final = ("http", "sse")
_REMOTE_KEYS: Final = frozenset({"type", "url", "headers", "oauth"})
_LOCAL_KEYS: Final = frozenset({"type", "command", "args", "env"})
_OAUTH_KEYS: Final = frozenset({"clientId", "callbackPort"})
# Every other header carries only a `${VAR}`; these may also say one of these shapes.
_MEDIA: Final = r"[A-Za-z*]+/[A-Za-z0-9.+*-]+(; ?(q|charset)=[A-Za-z0-9.-]+)?"
_MEDIA_LIST: Final = re.compile(rf"{_MEDIA}(, ?{_MEDIA})*")
_PLAIN_HEADERS: Final = {
    "accept": _MEDIA_LIST,
    "content-type": _MEDIA_LIST,
    "user-agent": re.compile(r"[A-Za-z][A-Za-z -]{0,40}(/[0-9]+(\.[0-9]+){0,3})?"),
}
_HEADER_FLAGS: Final = ("--header", "--headers", "-H")
# Variables that change which program runs, what it loads or where it downloads from. They
# are refused even when an integration declares them.
_REDIRECTS: Final = re.compile(
    r"(npm_config_|uv_|pip_|ld_|dyld_|docker_|node_|python|xdg_|ssl_cert_).*"
    r"|.*_proxy|proxy|path|home|userprofile|appdata|localappdata|bash_env|env",
    re.IGNORECASE,
)

# What a header or a variable may be called, and any field that is repeated back.
_TOKEN: Final = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}")
ENV_NAME: Final = r"[A-Za-z_][A-Za-z0-9_]{0,127}"
# The only values that may be written: switches, small numbers, levels and transports.
_HARMLESS: Final = re.compile(
    r"(?i:true|false|trace|debug|info|warn|warning|error|stdio|http|sse|serve|start|mcp)"
    r"|[0-9]{1,5}|"
)
# `--name` of letters only, or one letter: `-abc123` is a value, not an option.
_FLAG: Final = re.compile(r"--[A-Za-z]+([-_][A-Za-z]+)*|-[A-Za-z]")
_UUID: Final = re.compile(
    r"(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])",
    re.IGNORECASE,
)
_CLIENT_ID: Final = re.compile(r"[A-Za-z0-9._-]{1,128}")
_REF: Final = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_DEFAULT: Final = re.compile(r"\$\{[^}]*:-")
_HEADER_VALUE: Final = re.compile(r"((Bearer|Basic|Token|ApiKey) +)?\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_DIGEST: Final = re.compile(r"@sha256:[0-9a-f]{64}$")
# A user in a URL made only of references, once these are taken out.
_EMPTY_USER: Final = re.compile(r"://:?@")
_SPLIT: Final = re.compile(r"[/\s]+")
_CREDENTIAL_WORDS: Final = re.compile(
    r"pass|pwd|cookie|bearer|clave|contrase|jwt|cred|(^|[-_.])pat($|[-_.])", re.IGNORECASE
)

# `Name: value`, as a header is written in an argument; not the scheme of a URL.
_HEADER_LINE: Final = re.compile(r"\s*([A-Za-z][A-Za-z0-9-]*)\s*:(?!//)(.*)", re.DOTALL)

# Semver 2.0: anything else after the version is a tag, which npm may move.
_NUMBER: Final = r"(0|[1-9][0-9]*)"
_PRERELEASE: Final = rf"({_NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
_SEMVER: Final = (
    rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
    rf"(-{_PRERELEASE}(\.{_PRERELEASE})*)?(\+[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?"
)
_NPM: Final = re.compile(rf"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*@{_SEMVER}")
_PYTHON_NAME: Final = r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"
_PYTHON_VERSION: Final = r"[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?"
_UVX_TOOL: Final = re.compile(rf"{_PYTHON_NAME}@{_PYTHON_VERSION}")
_UVX_FROM: Final = re.compile(rf"{_PYTHON_NAME}(\[[A-Za-z0-9,_-]+\])?=={_PYTHON_VERSION}")
_IMAGE: Final = re.compile(r"[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}")
_DOCKER_FLAGS: Final = frozenset({"-i", "--interactive", "--rm", "--init"})
# Programs that run whatever they are told: a pinned one pins nothing.
_LAUNCHERS: Final = re.compile(
    r"(npm|npx|pnpm|yarn|bun|bunx|corepack|node|nodejs|deno|python[0-9.]*|pypy[0-9.]*|uv|uvx"
    r"|pip[0-9.x]*|pipx|sh|bash|zsh|dash|fish|cmd|powershell|pwsh|ruby|perl|env|docker)"
    r"(\.exe)?",
    re.IGNORECASE,
)
_PROGRAM: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Bridges to a remote server: their first argument is where they connect.
_BRIDGES: Final = frozenset({"mcp-remote"})

Breach = tuple[str, str]


@dataclass(frozen=True)
class KnownService:
    """What an integration says about MCP, from its declaration and its `guard.json`."""

    paid: bool
    names: tuple[str, ...]
    url: str | None
    command: tuple[str, ...] | None
    hosts: tuple[str, ...]
    # The variables its launched server may be given.
    env: tuple[str, ...] = ()
    # It publishes or stores outside: its server never goes in the file.
    writes: bool = False


def said(name: str) -> str:
    """A name from the file as it can be said back: short, no key, no control characters."""
    if len(name) > MAX_VALUE:
        return REDACTED
    return printable(shown_found(name))[:_MAX_SHOWN]


def label(key: str) -> str:
    """The name of a field: one with spaces or colons may be a whole header with its key."""
    return said(key) if _TOKEN.fullmatch(key) else REDACTED


def plain_name(name: str) -> str:
    """A server name as compared: case and punctuation do not count."""
    return "".join(char for char in name.casefold() if char.isalnum())


def has_credential(value: str) -> bool:
    """Something written that is shaped like a credential; `${VAR}` is not."""
    text = _EMPTY_USER.sub("://", _REF.sub("", _DIGEST.sub("", value)))
    for candidate in {text, unquote(text)}:
        if looks_secret(candidate) or _UUID.search(candidate):
            return True
        if any(
            has_secret_prefix(part) or (looks_secret_strict(part) and not is_plain_identifier(part))
            for part in _SPLIT.split(candidate)
        ):
            return True
    return False


def review_document(document: object, services: Sequence[KnownService]) -> Iterator[Breach]:
    """Each breach of a parsed `.mcp.json`."""
    if not isinstance(document, dict):
        yield ROOT, "el archivo debe ser un objeto con `mcpServers`"
        return
    for key in document:
        if key != ROOT:
            yield label(key), "no se admite: solo `mcpServers`"
    servers = document.get(ROOT)
    if not isinstance(servers, dict):
        yield ROOT, "falta o no es un objeto"
        return
    if len(servers) > MAX_SERVERS:
        yield ROOT, f"tiene más de {MAX_SERVERS} servidores"
        return
    for name, server in servers.items():
        if len(name) > MAX_VALUE:
            yield ROOT, "tiene un nombre de servidor demasiado largo"
            continue
        field = f"{ROOT}.{said(name)}"
        if has_credential(name):
            yield field, "el nombre tiene forma de credencial"
        if not isinstance(server, dict):
            yield field, "debe ser un objeto"
            continue
        for at, message in _server(name, server, services):
            yield f"{field}{at}", message


def _server(
    name: str, server: dict[str, Any], services: Sequence[KnownService]
) -> Iterator[Breach]:
    """Breaches of one server, with the field as a suffix of its own."""
    written: dict[str, str] = {}
    texts = list(_texts(server, "", 0))
    for path, value in texts:
        if value is None:
            yield path, "anida demasiado"
            return
        if len(value) > MAX_VALUE:
            yield path, f"es demasiado largo (máximo {MAX_VALUE} caracteres)"
            return
    for path, value in texts:
        assert value is not None
        if _DEFAULT.search(value):
            written[path] = "usa un valor por defecto `${VAR:-…}`: escribe solo `${VAR}`"
        elif has_credential(value):
            written[path] = "lleva una credencial escrita: usa `${VAR}` u OAuth"

    mine = [s for s in services if plain_name(name) in {plain_name(known) for known in s.names}]
    kind = server.get("type", "stdio")
    if kind in _REMOTE:
        breaches = _remote(server)
        allowed = _REMOTE_KEYS
    elif kind == "stdio" and "url" not in server:
        breaches = _local(server, {variable for service in mine for variable in service.env})
        allowed = _LOCAL_KEYS
    else:
        what = "con `url` hace falta `type`: `http` o `sse`" if "url" in server else "no admitido"
        yield from written.items()
        yield ".type", what
        return
    for path, message in breaches:
        written.setdefault(path, message)
    for key in server:
        if key not in allowed:
            written.setdefault(f".{label(key)}", "no se admite en este tipo de servidor")
    yield from written.items()

    paid = _is_paid(name, server, services)
    if paid is None:
        yield "", "tiene un texto codificado demasiadas veces para revisarlo"
    elif paid:
        yield "", "es de una integración que cobra: un MCP de pago no va en `.mcp.json`"
    elif not (declared := _declared_by(server, mine)):
        yield "", "ninguna integración lo declara en su `guard.json` con este nombre y dirección"
    elif any(service.writes for service in declared):
        yield "", "publica o guarda fuera: su MCP no va en `.mcp.json`"


def _texts(value: object, path: str, depth: int) -> Iterator[tuple[str, str | None]]:
    """Every text of a server, names of fields included; None if it is nested too deeply."""
    if depth > _MAX_DEPTH:
        yield path, None
    elif isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, child in value.items():
            inner = f"{path}.{label(key)}"
            yield inner, key
            yield from _texts(child, inner, depth + 1)
    elif isinstance(value, list):
        for position, child in enumerate(value):
            yield from _texts(child, f"{path}.{position}", depth + 1)


def _is_reference(value: str) -> bool:
    return _REF.fullmatch(value) is not None


def _is_credential_name(name: str) -> bool:
    return is_credential_parameter(name) or _CREDENTIAL_WORDS.search(name) is not None


_WRITTEN: Final = "es una credencial y no es una variable `${VAR}`"
_UNKNOWN: Final = "no es una opción ni un valor admitido: escribe `${VAR}` tras su opción"


def _remote(server: dict[str, Any]) -> Iterator[Breach]:
    url = server.get("url")
    if not isinstance(url, str) or not url:
        yield ".url", "falta o no es un texto"
    else:
        yield from _address(".url", url)
    headers = server.get("headers", {})
    if not isinstance(headers, dict):
        yield ".headers", "debe ser un objeto"
    else:
        for header, value in headers.items():
            path = f".headers.{label(header)}"
            if not isinstance(value, str):
                yield path, "debe ser un texto"
            elif not _TOKEN.fullmatch(header):
                yield path, "no es un nombre de cabecera válido"
            elif not _header_ok(header, value):
                yield path, _WRITTEN
    yield from _oauth(server.get("oauth", {}))


def _oauth(oauth: object) -> Iterator[Breach]:
    if not isinstance(oauth, dict) or not set(oauth) <= _OAUTH_KEYS:
        yield ".oauth", "solo admite `clientId` y `callbackPort`"
        return
    client = oauth.get("clientId", "id")
    if not isinstance(client, str) or not (_is_reference(client) or _CLIENT_ID.fullmatch(client)):
        yield ".oauth.clientId", "debe ser un identificador o una variable `${VAR}`"
    port = oauth.get("callbackPort", 1)
    if type(port) is not int or not 0 < port < 65536:
        yield ".oauth.callbackPort", "debe ser un número de puerto"


def _header_ok(header: str, value: str) -> bool:
    if _HEADER_VALUE.fullmatch(value) is not None:
        return True
    plain = _PLAIN_HEADERS.get(header.lower())
    return plain is not None and plain.fullmatch(value) is not None


def _address(path: str, url: str) -> Iterator[Breach]:
    """A user or a credential parameter written in a URL."""
    try:
        parts = urlsplit(url)
    except ValueError:
        yield path, "no es una dirección válida"
        return
    user, at, _ = parts.netloc.rpartition("@")
    if at and _REF.sub("", user).strip(":"):
        yield path, "lleva un usuario o una clave en la dirección"
    for pair in re.split(r"[&;]", f"{parts.query}&{parts.fragment}"):
        name, equals, value = pair.partition("=")
        if not equals:
            name, value = "", name
        secret = value and _is_credential_name(unquote(name))
        if not (_is_reference(value) or (not secret and _HARMLESS.fullmatch(value))):
            yield path, "lleva una credencial escrita en la dirección: usa `${VAR}`"


def _local(server: dict[str, Any], allowed: set[str]) -> Iterator[Breach]:
    env = server.get("env", {})
    if not isinstance(env, dict):
        yield ".env", "debe ser un objeto"
    else:
        for name, value in env.items():
            path = f".env.{label(name)}"
            if not isinstance(value, str):
                yield path, "debe ser un texto"
            elif wrong := _variable(name, value, allowed):
                yield path, wrong

    command = server.get("command")
    args = server.get("args", [])
    if not isinstance(command, str) or not command:
        yield ".command", "falta o no es un texto"
        return
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        yield ".args", "debe ser una lista de textos"
        return
    yield from _launch(command, args, allowed)


def redirects(name: str) -> bool:
    return _REDIRECTS.fullmatch(name) is not None


def _variable(name: str, value: str | None, allowed: set[str]) -> str | None:
    """What is wrong with one variable given to a server; `value` is None if only passed on."""
    if not re.fullmatch(ENV_NAME, name):
        return "no es un nombre de variable válido"
    if redirects(name):
        return "cambia qué programa se ejecuta o de dónde se descarga"
    if name not in allowed:
        return "no está en `mcp_env` del `guard.json` de su integración"
    if value is None or value == "" or _is_reference(value):
        return None
    if _is_credential_name(name):
        return _WRITTEN
    if not _HARMLESS.fullmatch(value):
        return "solo admite `${VAR}`, `true`, `false`, un número corto o un nivel de registro"
    return None


def command_breaches(
    command: Sequence[str], env: Sequence[str], domains: Sequence[str]
) -> Iterator[Breach]:
    """The same checks on the command that `guard.json` declares, which is in git too."""
    for position, part in enumerate(command):
        if len(part) > MAX_VALUE:
            yield f"mcp_command.{position}", "es demasiado largo"
            return
    for position, part in enumerate(command):
        if _DEFAULT.search(part):
            yield f"mcp_command.{position}", "usa un valor por defecto `${VAR:-…}`"
    for path, message in _launch(command[0], command[1:], set(env), domains):
        if path == ".command":
            yield "mcp_command.0", message
        elif path == ".args":
            yield "mcp_command", message
        else:
            yield f"mcp_command.{int(path.rpartition('.')[2]) + 1}", message


def _launch(
    command: str, args: Sequence[str], allowed: set[str], domains: Sequence[str] | None = None
) -> Iterator[Breach]:
    """The launcher and its version, and then every argument of the program it runs."""
    start = _program(command, args)
    if isinstance(start, tuple):
        yield start
        return
    if command == "docker":
        yield from _container_variables(args[:start], allowed)
    if command == "npx" and args[start - 1].rpartition("@")[0] in _BRIDGES:
        url = args[start] if start < len(args) else ""
        if not url.startswith("https://") or "${" in url.partition("?")[0]:
            yield f".args.{start}", "el destino debe ser una dirección `https://` escrita"
    yield from _arguments(args, start, domains)


def _container_variables(args: Sequence[str], allowed: set[str]) -> Iterator[Breach]:
    for position, arg in enumerate(args):
        if position and args[position - 1] in ("-e", "--env"):
            name, equals, value = arg.partition("=")
            if wrong := _variable(name, value if equals else None, allowed):
                yield f".args.{position}", wrong


def _arguments(args: Sequence[str], start: int, domains: Sequence[str] | None) -> Iterator[Breach]:
    """Each argument is an option, a header with `${VAR}`, an address or a harmless literal;
    the value of an option that names a credential is a `${VAR}`, whatever it looks like."""
    header_next = False
    secret_next = False
    for position in range(start, len(args)):
        arg = args[position]
        path = f".args.{position}"
        name, equals, value = arg.partition("=")
        flag = arg.startswith("-")
        line: str | None = None
        if header_next:
            line = arg
        elif arg.startswith("-H") and len(arg) > 2:
            line = arg[2:].removeprefix("=")
        elif equals and name in _HEADER_FLAGS:
            line = value
        if line is not None:
            written = _HEADER_LINE.fullmatch(line)
            if not written or not _header_ok(written[1], written[2].strip()):
                yield path, _WRITTEN
        elif secret_next:
            if not _is_reference(arg):
                yield path, _WRITTEN
        elif flag and equals:
            if not _FLAG.fullmatch(name):
                yield path, _UNKNOWN
            elif _is_credential_name(name):
                if value and not _is_reference(value):
                    yield path, _WRITTEN
            elif "://" in value:
                yield from _destination(path, value, domains)
            elif not _HARMLESS.fullmatch(value):
                yield path, _UNKNOWN
        elif "://" in arg:
            yield from _destination(path, arg, domains)
        elif not (_FLAG.fullmatch(arg) if flag else _HARMLESS.fullmatch(arg)):
            yield path, _UNKNOWN
        header_next = line is None and arg in _HEADER_FLAGS
        secret_next = flag and not equals and arg not in _HEADER_FLAGS and _is_credential_name(arg)


def _destination(path: str, url: str, domains: Sequence[str] | None) -> Iterator[Breach]:
    """An address in an argument; `domains` are those of the integration that declares it."""
    yield from _address(path, url)
    if domains is None:
        return
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return
    if host not in domains:
        yield path, "su sitio no está en `domains` de integration.yaml"


def _program(command: str, args: Sequence[str]) -> int | Breach:
    """Where the arguments of the program begin, or why it is not pinned. Only the three
    launchers whose exact version can be read in their arguments."""
    what = "el programa debe ir con su versión exacta"
    if command == "npx":
        position = 0
        while position < len(args) and args[position] in ("-y", "--yes"):
            position += 1
        package = args[position] if position < len(args) else ""
        if _NPM.fullmatch(package) and not _LAUNCHERS.fullmatch(package.rpartition("@")[0]):
            return position + 1
        return ".args", f"{what}: `npx -y paquete@1.2.3`"
    if command == "uvx":
        if args and _UVX_TOOL.fullmatch(args[0]):
            if not _LAUNCHERS.fullmatch(args[0].partition("@")[0]):
                return 1
        elif (
            len(args) > 2
            and args[0] == "--from"
            and _UVX_FROM.fullmatch(args[1])
            and _PROGRAM.fullmatch(args[2])
            and not _LAUNCHERS.fullmatch(args[2])
            and not _LAUNCHERS.fullmatch(re.split(r"[\[=]", args[1])[0])
        ):
            return 3
        return ".args", f"{what}: `uvx paquete@1.2.3` o `uvx --from paquete==1.2.3 orden`"
    if command == "docker":
        if image := _pinned_image(args):
            return image
        return ".args", f"{what}: `docker run -i --rm imagen@sha256:…`"
    return ".command", "solo se admiten `npx`, `uvx` y `docker`, con versión exacta"


def _pinned_image(args: Sequence[str]) -> int | None:
    """Where the arguments of the container begin, if its image is pinned."""
    if not args or args[0] != "run":
        return None
    position = 1
    while position < len(args):
        arg = args[position]
        if arg in _DOCKER_FLAGS:
            position += 1
        elif arg in ("-e", "--env"):
            position += 2
        else:
            return position + 1 if _IMAGE.fullmatch(arg) else None
    return None


def _normal(text: str) -> str | None:
    """A text as the program that receives it may read it: no percent codes, no lookalike
    forms or dots, nothing invisible. None if it is still changing after several rounds."""
    for _ in range(_MAX_DECODINGS):
        plain = unicodedata.normalize("NFKC", unquote(text))
        plain = "".join(c for c in plain if unicodedata.category(c) not in ("Cc", "Cf"))
        plain = plain.replace("\u3002", ".").casefold()
        if plain == text:
            return plain
        text = plain
    return None


def _is_paid(name: str, server: dict[str, Any], services: Sequence[KnownService]) -> bool | None:
    """By its name, or by a paid site written anywhere in it; None if it cannot be told."""
    paid = [service for service in services if service.paid]
    if any(plain_name(name) in {plain_name(known) for known in s.names} for s in paid):
        return True
    texts = [_normal(value) for _, value in _texts(server, "", 0) if value]
    readable = [text for text in texts if text is not None]
    for service in paid:
        for host in service.hosts:
            site = re.compile(rf"(?<![a-z0-9-]){re.escape(host)}(?![a-z0-9-])")
            if any(site.search(text) for text in readable):
                return True
    return False if len(readable) == len(texts) else None


def _declared_by(server: dict[str, Any], services: Sequence[KnownService]) -> list[KnownService]:
    """Of the services with its name, those that declare its address or command."""
    command, args = server.get("command"), server.get("args", [])
    launched = (command, *args) if isinstance(args, list) else None
    if "url" in server:
        return [s for s in services if s.url is not None and server["url"] == s.url]
    return [s for s in services if s.command is not None and launched == s.command]
