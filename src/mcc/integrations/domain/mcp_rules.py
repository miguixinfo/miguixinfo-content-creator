"""What `.mcp.json` may say (story 9.6): no written credential, only free declared servers
and exact versions. Pure rules: nothing is read, connected or launched.

Every breach is `(field, message)`; neither ever repeats a value.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import unquote, urlsplit

from mcc.shared.domain.secrets import (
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
_MAX_SHOWN: Final = 80
_MAX_DEPTH: Final = 8

_REMOTE: Final = ("http", "sse")
_REMOTE_KEYS: Final = frozenset({"type", "url", "headers", "oauth"})
_LOCAL_KEYS: Final = frozenset({"type", "command", "args", "env"})
_OAUTH_KEYS: Final = frozenset({"clientId", "callbackPort"})
# Every other header may carry a credential, whatever it is called.
_PLAIN_HEADERS: Final = frozenset({"accept", "content-type", "user-agent"})
# Variables that change which program a launcher runs, or where it downloads it from.
_REDIRECTS: Final = re.compile(
    r"(npm_config_|uv_|pip_|ld_|dyld_|docker_).*|path|node_options|node_path|pythonpath|home",
    re.IGNORECASE,
)

_REF: Final = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_DEFAULT: Final = re.compile(r"\$\{[^}]*:-")
_HEADER_VALUE: Final = re.compile(r"((Bearer|Basic|Token|ApiKey) +)?\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_DIGEST: Final = re.compile(r"@sha256:[0-9a-f]{64}$")
# A user in a URL made only of references, once these are taken out.
_EMPTY_USER: Final = re.compile(r"://:?@")
_SPLIT: Final = re.compile(r"[/\s]+")
_CREDENTIAL_WORDS: Final = re.compile(
    r"pass|pwd|cookie|bearer|(^|[-_.])pat($|[-_.])", re.IGNORECASE
)

# `Name: value`, as a header is written in an argument; not the scheme of a URL.
_HEADER_LINE: Final = re.compile(r"\s*([A-Za-z][A-Za-z0-9-]*)\s*:(?!//)(.*)", re.DOTALL)

_SEMVER: Final = r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?"
_NPM: Final = re.compile(rf"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*@{_SEMVER}")
_PYTHON_NAME: Final = r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"
_PYTHON_VERSION: Final = r"\d+\.\d+\.\d+((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?"
_UVX_TOOL: Final = re.compile(rf"{_PYTHON_NAME}@{_PYTHON_VERSION}")
_UVX_FROM: Final = re.compile(rf"{_PYTHON_NAME}(\[[A-Za-z0-9,_-]+\])?=={_PYTHON_VERSION}")
_IMAGE: Final = re.compile(r"[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}")
_DOCKER_FLAGS: Final = frozenset({"-i", "--interactive", "--rm", "--init"})

Breach = tuple[str, str]


@dataclass(frozen=True)
class KnownService:
    """What an integration says about MCP, from its declaration and its `guard.json`."""

    paid: bool
    names: tuple[str, ...]
    url: str | None
    command: tuple[str, ...] | None
    hosts: tuple[str, ...]


def said(name: str) -> str:
    """A name from the file as it can be said back: short, no key, no control characters."""
    return printable(shown_found(name))[:_MAX_SHOWN]


def plain_name(name: str) -> str:
    """A server name as compared: case and punctuation do not count."""
    return "".join(char for char in name.casefold() if char.isalnum())


def has_credential(value: str) -> bool:
    """Something written that is shaped like a credential; `${VAR}` is not."""
    text = _EMPTY_USER.sub("://", _REF.sub("", _DIGEST.sub("", value)))
    for candidate in {text, unquote(text)}:
        if looks_secret(candidate):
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
            yield said(key), "no se admite: solo `mcpServers`"
    servers = document.get(ROOT)
    if not isinstance(servers, dict):
        yield ROOT, "falta o no es un objeto"
        return
    if len(servers) > MAX_SERVERS:
        yield ROOT, f"tiene más de {MAX_SERVERS} servidores"
        return
    for name, server in servers.items():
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
    for path, value in _texts(server, "", 0):
        if value is None:
            yield path, "anida demasiado"
            return
        if _DEFAULT.search(value):
            written[path] = "usa un valor por defecto `${VAR:-…}`: escribe solo `${VAR}`"
        elif has_credential(value):
            written[path] = "lleva una credencial escrita: usa `${VAR}` u OAuth"

    kind = server.get("type", "stdio")
    if kind in _REMOTE:
        breaches = _remote(server)
        allowed = _REMOTE_KEYS
    elif kind == "stdio" and "url" not in server:
        breaches = _local(server)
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
            written.setdefault(f".{said(key)}", "no se admite en este tipo de servidor")
    yield from written.items()

    if _is_paid(name, server, services):
        yield "", "es de una integración que cobra: un MCP de pago no va en `.mcp.json`"
    elif not _is_declared(name, server, services):
        yield "", "ninguna integración lo declara en su `guard.json` con este nombre y dirección"


def _texts(value: object, path: str, depth: int) -> Iterator[tuple[str, str | None]]:
    """Every text of a server, names of fields included; None if it is nested too deeply."""
    if depth > _MAX_DEPTH:
        yield path, None
    elif isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, child in value.items():
            inner = f"{path}.{said(key)}"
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
            path = f".headers.{said(header)}"
            if not isinstance(value, str):
                yield path, "debe ser un texto"
            elif not _header_ok(header, value):
                yield path, _WRITTEN
    oauth = server.get("oauth", {})
    if not isinstance(oauth, dict) or not set(oauth) <= _OAUTH_KEYS:
        yield ".oauth", "solo admite `clientId` y `callbackPort`"


def _header_ok(header: str, value: str) -> bool:
    return header.strip().lower() in _PLAIN_HEADERS or _HEADER_VALUE.fullmatch(value) is not None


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
        name, _, value = pair.partition("=")
        if value and _is_credential_name(unquote(name)) and not _is_reference(value):
            yield path, "lleva una credencial escrita en la dirección: usa `${VAR}`"


def _local(server: dict[str, Any]) -> Iterator[Breach]:
    env = server.get("env", {})
    if not isinstance(env, dict):
        yield ".env", "debe ser un objeto"
    else:
        for name, value in env.items():
            path = f".env.{said(name)}"
            if not isinstance(value, str):
                yield path, "debe ser un texto"
            elif _REDIRECTS.fullmatch(name):
                yield path, "cambia qué programa se ejecuta o de dónde se descarga"
            elif value and _is_credential_name(name) and not _is_reference(value):
                yield path, _WRITTEN

    command = server.get("command")
    args = server.get("args", [])
    if not isinstance(command, str) or not command:
        yield ".command", "falta o no es un texto"
        return
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        yield ".args", "debe ser una lista de textos"
        return
    yield from _arguments(args)
    if wrong := _unpinned(command, args):
        yield wrong


def _arguments(args: Sequence[str]) -> Iterator[Breach]:
    """`--token x`, `--token=x`, `-e TOKEN=x`, `--header "Name: x"`, `Name: x` and URLs."""
    header_next = False
    secret_next = False
    for position, arg in enumerate(args):
        path = f".args.{position}"
        name, equals, value = arg.partition("=")
        flag = arg.startswith("-")
        attached = arg[2:].removeprefix("=") if arg.startswith("-H") else ""
        if name == "--header" and equals:
            attached = value
        line = arg if header_next else attached
        written = _HEADER_LINE.fullmatch(line or arg)
        if line or (written and _is_credential_name(written[1])):
            if not written or not _header_ok(written[1], written[2].strip()):
                yield path, _WRITTEN
        elif secret_next and not flag and not _is_reference(arg):
            yield path, _WRITTEN
        elif "://" in arg:
            yield from _address(path, value if flag and equals else arg)
        elif equals and value and _is_credential_name(name) and not _is_reference(value):
            yield path, _WRITTEN
        header_next = arg in ("--header", "-H")
        secret_next = flag and not equals and not header_next and _is_credential_name(arg)


def _unpinned(command: str, args: Sequence[str]) -> Breach | None:
    """Only the three launchers whose exact version can be read in their arguments."""
    what = "el programa debe ir con su versión exacta"
    if command == "npx":
        rest = list(args)
        while rest and rest[0] in ("-y", "--yes"):
            rest.pop(0)
        if rest and _NPM.fullmatch(rest[0]):
            return None
        return ".args", f"{what}: `npx -y paquete@1.2.3`"
    if command == "uvx":
        if args and _UVX_TOOL.fullmatch(args[0]):
            return None
        if (
            len(args) > 2
            and args[0] == "--from"
            and _UVX_FROM.fullmatch(args[1])
            and not args[2].startswith("-")
        ):
            return None
        return ".args", f"{what}: `uvx paquete@1.2.3` o `uvx --from paquete==1.2.3 orden`"
    if command == "docker":
        if _pinned_image(args):
            return None
        return ".args", f"{what}: `docker run -i --rm imagen@sha256:…`"
    return ".command", "solo se admiten `npx`, `uvx` y `docker`, con versión exacta"


def _pinned_image(args: Sequence[str]) -> bool:
    if not args or args[0] != "run":
        return False
    position = 1
    while position < len(args):
        arg = args[position]
        if arg in _DOCKER_FLAGS:
            position += 1
        elif arg in ("-e", "--env"):
            position += 2
        else:
            return _IMAGE.fullmatch(arg) is not None
    return False


def _strings(server: dict[str, Any]) -> str:
    return "\n".join(value for _, value in _texts(server, "", 0) if value).casefold()


def _is_paid(name: str, server: dict[str, Any], services: Sequence[KnownService]) -> bool:
    """By its name, or by a paid site written anywhere in it."""
    text = unquote(_strings(server))
    for service in services:
        if not service.paid:
            continue
        if plain_name(name) in {plain_name(known) for known in service.names}:
            return True
        if any(
            re.search(rf"(?<![a-z0-9-]){re.escape(host)}(?![a-z0-9-])", text)
            for host in service.hosts
        ):
            return True
    return False


def _is_declared(name: str, server: dict[str, Any], services: Sequence[KnownService]) -> bool:
    command, args = server.get("command"), server.get("args", [])
    launched = (command, *args) if isinstance(args, list) else None
    for service in services:
        if plain_name(name) not in {plain_name(known) for known in service.names}:
            continue
        if "url" in server:
            if service.url is not None and server["url"] == service.url:
                return True
        elif service.command is not None and launched == service.command:
            return True
    return False
