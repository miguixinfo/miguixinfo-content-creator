"""`.mcp.json` and each `integrations/<id>/guard.json` (story 9.6). Both are only read."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Any, Final, Literal
from urllib.parse import urlsplit

from pydantic import Field, StringConstraints, ValidationError

from mcc.integrations.adapters.outbound.declarations import (
    FOLDER,
    HOST_PATTERN,
    MAX_BYTES,
    Domains,
    IntegrationFolders,
    ServiceName,
    StrictModel,
    said,
)
from mcc.integrations.domain.declaration import Declaration, Problem
from mcc.integrations.domain.mcp_rules import (
    ENV_NAME,
    FILE,
    MAX_VALUE,
    KnownService,
    command_breaches,
    has_credential,
    label,
    redirects,
    review_document,
)
from mcc.shared.api import SchemaDocument

GUARD_FILE: Final = "guard.json"
GUARD_SCHEMA_NAME: Final = "guard.schema.json"
_PARSE_ERRORS: Final = (OSError, ValueError, RecursionError)

_Address = Annotated[str, StringConstraints(pattern=rf"^https://{HOST_PATTERN}(/[^\s?#@]*)?$")]
_Word = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,127}$")]


_EnvName = Annotated[str, StringConstraints(pattern=rf"^{ENV_NAME}$")]
_WRITES: Final = ("publishing", "storage")


class GuardModel(StrictModel):
    """`integrations/<id>/guard.json`: every field is required. The hook reads it too."""

    schema_version: Literal[1]
    mcp_url: _Address | None
    mcp_command: Annotated[list[str], Field(min_length=1, max_length=50)] | None
    mcp_servers: Annotated[list[_Word], Field(max_length=20)]
    mcp_env: Annotated[list[_EnvName], Field(max_length=50)]
    free_tools: Annotated[list[_Word], Field(max_length=200)]
    paid_hosts: Domains
    unit: ServiceName | None


class _Unreadable(Exception):
    """Its words are ours, never those of the file."""


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document = dict(pairs)
    if len(document) != len(pairs):
        raise _Unreadable("repite un campo")
    return document


def _no_constant(_: str) -> None:
    raise _Unreadable("no es JSON válido")


def _json(file: Path) -> object:
    if file.is_symlink() or not file.is_file():
        raise _Unreadable("debe ser un archivo real, no un enlace ni una carpeta")
    try:
        with file.open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise _Unreadable("es demasiado grande (máximo 64 KiB)")
        return json.loads(
            content.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_no_constant
        )
    # What the parser says may quote the file, which may hold a key.
    except _PARSE_ERRORS:
        raise _Unreadable("no se puede leer o no es JSON válido") from None


class McpReview:
    """The MCP configuration of the repository at `repository`; `store` is that of the content."""

    def __init__(self, repository: Path, store: Callable[[], str | None]) -> None:
        self._repository = repository
        self._store = store
        self._folders = IntegrationFolders(repository, store)

    def review(self) -> list[Problem]:
        problems: list[Problem] = []
        services = [
            service
            for declaration in self._folders.read()[0]
            if (service := self._service(declaration, problems)) is not None
        ]
        file = self._repository / FILE
        if not file.is_symlink() and not file.exists():
            return problems
        try:
            if reason := self._closed():
                raise _Unreadable(reason)
            document = _json(file)
        except _Unreadable as error:
            return [*problems, Problem(FILE, "file", FILE, str(error))]
        problems += [
            Problem(FILE, field, FILE, message)
            for field, message in review_document(document, services)
        ]
        return problems

    def _closed(self) -> str | None:
        if not (self._repository / ".git").exists():
            return "no estás en un repositorio git: no se lee"
        store = self._store()
        if store is not None and (self._repository / FILE).resolve().is_relative_to(store):
            return "está en el almacén: no se lee"
        return None

    def _service(self, declaration: Declaration, problems: list[Problem]) -> KnownService | None:
        """What one integration says; its `guard.json` breaches are added to `problems`."""
        declared = declaration.declared
        name = str(declared["id"])
        folder = f"{FOLDER}/{said(name)}"
        file = self._repository / FOLDER / name / GUARD_FILE
        paid = declared["cost"]["kind"] == "metered"
        guard: GuardModel | None = None
        found: list[tuple[str, str]] = []
        if file.is_symlink() or file.exists():
            guard, found = _guard(file)
            if guard is not None:
                found = list(_disagreements(guard, declared))
                found += _launched(guard, declared["domains"])
        elif paid:
            found = [("guard.json", "falta: un servicio que cobra lo necesita")]
        problems += [
            Problem(folder, field, f"{folder}/{GUARD_FILE}", message) for field, message in found
        ]
        hosts = list(declared["domains"]) if paid else []
        names = [name]
        if guard is None:
            return KnownService(paid, tuple(names), None, None, tuple(hosts)) if paid else None
        if paid:
            hosts += guard.paid_hosts
            if guard.mcp_url:
                hosts.append(str(urlsplit(guard.mcp_url).hostname))
            # A paid service is also known by its own name.
            names += guard.mcp_servers
        else:
            names = list(guard.mcp_servers)
        return KnownService(
            paid,
            tuple(names),
            guard.mcp_url,
            tuple(guard.mcp_command) if guard.mcp_command else None,
            tuple(dict.fromkeys(hosts)),
            tuple(guard.mcp_env),
            declared["kind"] in _WRITES,
        )


def _guard(file: Path) -> tuple[GuardModel | None, list[tuple[str, str]]]:
    try:
        document = _json(file)
    except _Unreadable as error:
        return None, [(GUARD_FILE, str(error))]
    try:
        guard = GuardModel.model_validate(document)
    except ValidationError as error:
        fields = {
            ".".join(label(str(part)) for part in one["loc"]) or GUARD_FILE
            for one in error.errors(include_input=False, include_url=False)
        }
        return None, [(field, "no cumple el esquema") for field in sorted(fields)]
    written = [*(guard.mcp_command or []), *guard.mcp_servers, *guard.free_tools, *guard.mcp_env]
    written.append(guard.mcp_url or "")
    if any(len(value) > MAX_VALUE for value in written):
        return None, [(GUARD_FILE, "tiene un texto demasiado largo")]
    if any(has_credential(value) for value in written):
        return None, [(GUARD_FILE, "tiene forma de credencial; escribe solo su nombre")]
    return guard, []


def _launched(guard: GuardModel, domains: list[str]) -> Iterator[tuple[str, str]]:
    """The variables and the command that it declares."""
    for position, name in enumerate(guard.mcp_env):
        if redirects(name):
            yield f"mcp_env.{position}", "cambia qué programa se ejecuta o de dónde se descarga"
    if guard.mcp_command:
        yield from command_breaches(guard.mcp_command, guard.mcp_env, domains)


def _disagreements(guard: GuardModel, declared: Any) -> Iterator[tuple[str, str]]:
    """Where `guard.json` and `integration.yaml` do not say the same."""
    domains = set(declared["domains"])
    host = str(urlsplit(guard.mcp_url).hostname) if guard.mcp_url else None
    if (guard.mcp_url or guard.mcp_command) and not guard.mcp_servers:
        yield "mcp_servers", "falta el nombre con el que se conoce el servidor"
    if declared["cost"]["kind"] == "metered":
        if missing := (domains | ({host} if host else set())) - set(guard.paid_hosts):
            what = "le faltan sitios de `domains` de integration.yaml o el de `mcp_url`"
            yield "paid_hosts", f"{what} ({len(missing)})"
        if guard.unit is None:
            yield "unit", "un servicio que cobra dice en qué unidad"
        return
    if guard.paid_hosts:
        yield "paid_hosts", "integration.yaml dice que es gratuito"
    if guard.unit is not None:
        yield "unit", "integration.yaml dice que es gratuito"
    if host and host not in domains:
        yield "mcp_url", "su sitio no está en `domains` de integration.yaml"


def paid_guard(repository: Path, declared: Any) -> GuardModel | str:
    """The `guard.json` of a paid service, or why it cannot serve to permit a call."""
    if declared["cost"]["kind"] != "metered":
        return "es gratuito y no necesita permiso"
    file = repository / FOLDER / str(declared["id"]) / GUARD_FILE
    if not file.is_symlink() and not file.exists():
        return "le falta `guard.json`"
    guard, _ = _guard(file)
    if guard is None or list(_disagreements(guard, declared)):
        return "su `guard.json` no es válido"
    if not guard.mcp_servers:
        return "su `guard.json` no dice con qué nombre se conoce su MCP"
    return guard


def guard_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **GuardModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(GUARD_SCHEMA_NAME, text.encode("utf-8"))
