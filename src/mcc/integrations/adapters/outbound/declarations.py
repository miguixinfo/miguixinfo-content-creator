"""`integrations/<id>/integration.yaml` of the repository (AD-23). No code is loaded."""

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)
from pydantic_core import PydanticCustomError

from mcc.integrations.domain.declaration import Declaration, Skipped
from mcc.shared.api import (
    REDACTED,
    SchemaDocument,
    has_secret_prefix,
    looks_secret,
    looks_secret_strict,
    printable,
    shown,
)
from mcc.workspace.api import (
    CREDENTIAL_REF_PATTERN,
    NAME_LENGTH,
    SERVICE_NAME_PATTERN,
    is_credential_ref,
    is_service_name,
    read_yaml,
)

FOLDER: Final = "integrations"
FILE: Final = "integration.yaml"
SCHEMA_NAME: Final = "integration.schema.json"
MAX_BYTES: Final = 64 * 1024
# In each list: `--online` asks every one, and each is a connection through the proxy.
MAX_HOSTS: Final = 20
ADAPTER_PATTERN: Final = r"^[a-z_]+\.py:[a-z_]+$"
# Names of the inside of a network, and services that resolve any name to the address in it.
_PRIVATE_SUFFIXES: Final = ("internal", "local", "localdomain")
_WILDCARD_DNS: Final = ("nip.io", "sslip.io")


def _checked(accepts: Callable[[str], bool]) -> AfterValidator:
    def check(value: str) -> str:
        if not accepts(value):
            raise ValueError("not a valid name")
        return value

    return AfterValidator(check)


# The pattern and the length go to the schema; the check adds what they do not say.
ServiceName = Annotated[
    str,
    StringConstraints(max_length=NAME_LENGTH, pattern=SERVICE_NAME_PATTERN),
    _checked(is_service_name),
]
CredentialRef = Annotated[
    str,
    StringConstraints(max_length=NAME_LENGTH, pattern=CREDENTIAL_REF_PATTERN),
    _checked(is_credential_ref),
]
# An exact site name: no wildcard, port, path or user, and the last label is never a number,
# so no IP address either.
_HOST: Final = r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+([a-z]{2,63}|xn--[a-z0-9-]{2,59})"


def _public(host: str) -> str:
    labels = host.split(".")
    if (
        labels[0] == "localhost"
        or labels[-1] in _PRIVATE_SUFFIXES
        or ".".join(labels[-2:]) in _WILDCARD_DNS
    ):
        raise PydanticCustomError("not_public", "not a public name")
    return host


Domain = Annotated[
    str, StringConstraints(max_length=253, pattern=rf"^{_HOST}$"), AfterValidator(_public)
]
Domains = Annotated[list[Domain], Field(max_length=MAX_HOSTS)]
Capability = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CredentialModel(_Strict):
    ref: CredentialRef
    required: bool


class FreeCost(_Strict):
    kind: Literal["free"]


class MeteredCost(_Strict):
    kind: Literal["metered"]
    unit: ServiceName
    estimate: Literal["per_unit", "per_second", "unknown"]


class IntegrationModel(_Strict):
    """`integrations/<id>/integration.yaml`: every field is required."""

    schema_version: Literal[1]
    id: ServiceName
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["generation", "speech", "publishing", "storage", "trends", "stock"]
    capabilities: list[Capability] = Field(min_length=1)
    adapter: Annotated[str, StringConstraints(pattern=ADAPTER_PATTERN)] | None
    credentials: list[CredentialModel]
    domains: Domains
    download_domains: Domains
    cost: FreeCost | MeteredCost = Field(discriminator="kind")
    hosts: list[Literal["cloud", "local"]] = Field(min_length=1)
    enabled_by_default: bool
    license_note: str = Field(min_length=1, max_length=500)
    terms_url: Annotated[str, StringConstraints(pattern=rf"^https://{_HOST}(/[^\s?#@]*)?$")]


class _Invalid(Exception):
    """Why a folder is left out; its words are ours, never those of the file."""

    def __init__(self, reason: str, problems: tuple[tuple[str, str], ...] = ()) -> None:
        super().__init__(reason)
        self.problems = problems or ((FILE, reason),)


class IntegrationFolders:
    """The folders of the repository at `repository`; `store` is that of the content, if any."""

    def __init__(self, repository: Path, store: Callable[[], str | None]) -> None:
        self._repository = repository
        self._store = store

    def read(self) -> tuple[list[Declaration], list[Skipped]]:
        declarations: list[Declaration] = []
        skipped: list[Skipped] = []
        try:
            entries = self._entries(skipped)
        except OSError:
            entries = []
            skipped.append(Skipped(FOLDER, "no se puede leer la carpeta"))
        for entry in entries:
            found = self._load(entry)
            if isinstance(found, Declaration):
                declarations.append(found)
            elif found is not None:
                skipped.append(found)
        return declarations, skipped

    def find(self, integration_id: str) -> Declaration | Skipped | None:
        """Only a folder that is listed is opened: no path is built from what was typed."""
        try:
            entries = self._entries([])
        except OSError:
            return Skipped(FOLDER, "no se puede leer la carpeta")
        return next((self._load(e) for e in entries if e.name == integration_id), None)

    def closed(self) -> str | None:
        """Why no folder at all is read here, if so."""
        skipped: list[Skipped] = []
        try:
            self._entries(skipped)
        except OSError:
            return "no se puede leer la carpeta"
        return skipped[0].reason if skipped else None

    def _load(self, entry: Path) -> Declaration | Skipped | None:
        """None for what is not a folder. Whatever fails in one leaves only that one out."""
        try:
            if entry.is_symlink():
                return Skipped(shown_path(entry), "es un enlace: no se lee")
            if not entry.is_dir():
                return None
            if self._in_store(entry):
                return Skipped(shown_path(entry), "está en el almacén: no se lee")
            return self._read(entry)
        except _Invalid as error:
            return Skipped(shown_path(entry), str(error), error.problems)
        except OSError:
            return Skipped(shown_path(entry), "no se puede leer la carpeta")

    def _entries(self, skipped: list[Skipped]) -> list[Path]:
        """What `integrations/` holds that may be a service, if it can be read at all."""
        base = self._repository / FOLDER
        if not (self._repository / ".git").exists():
            reason = "no estás en un repositorio git: no se lee ninguna integración"
        elif self._in_store(self._repository):
            reason = "el repositorio está dentro del almacén: no se lee ninguna integración"
        elif base.is_symlink():
            reason = "es un enlace: no se lee"
        else:
            entries = sorted(base.iterdir()) if base.is_dir() else []
            return [entry for entry in entries if not entry.name.startswith(("_", "."))]
        skipped.append(Skipped(FOLDER, reason))
        return []

    def _in_store(self, folder: Path) -> bool:
        store = self._store()
        return store is not None and folder.resolve().is_relative_to(store)

    def _read(self, folder: Path) -> Declaration:
        document = _document(folder / FILE)
        if fields := sorted(set(_secrets(document, ()))):
            what = "tiene forma de credencial; escribe solo su nombre"
            raise _Invalid(f"{_named(fields)}: {what}", tuple((f, what) for f in fields))
        problems: list[tuple[str, str]] = []
        try:
            model = IntegrationModel.model_validate(document)
        except ValidationError as error:
            problems = list(_problems(error))
        if isinstance(said := document.get("id"), str) and said != folder.name:
            problems.append(("id", "debe ser igual al nombre de la carpeta"))
        if problems:
            reason = "; ".join(f"{_named([field])}: {what}" for field, what in problems)
            raise _Invalid(reason, tuple(problems))
        required = tuple(c.ref for c in model.credentials if c.required)
        return Declaration(model.model_dump(mode="json"), required, tuple(model.hosts))


def _document(file: Path) -> dict[Any, Any]:
    if file.is_symlink() or not file.is_file():
        raise _Invalid(f"falta `{FILE}` como archivo (no vale un enlace)")
    try:
        with file.open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise _Invalid(f"`{FILE}` es demasiado grande")
        document = read_yaml(content.decode("utf-8"))
    except _Invalid:
        raise
    # What the parser says quotes the file, which may hold a key.
    except Exception:
        raise _Invalid(f"`{FILE}` no se puede leer, no es YAML válido o repite un campo") from None
    if not isinstance(document, dict):
        raise _Invalid(f"`{FILE}` debe ser una lista de campos `clave: valor`")
    return document


def _secrets(value: object, path: tuple[str, ...], depth: int = 0) -> Iterator[str]:
    """The fields that hold something shaped like a credential, in a name or in a value."""
    if depth > 8:
        raise _Invalid(f"`{FILE}` anida demasiado")
    if isinstance(value, str):
        if _is_key(value, path):
            yield ".".join(path)
    elif isinstance(value, dict):
        for key, child in value.items():
            # In a declaration, a field named like a key is a key put in the wrong place.
            name = (*path, REDACTED if _is_key(str(key), ()) else said(str(key)))
            yield from _secrets(str(key), name, depth + 1)
            yield from _secrets(child, name, depth + 1)
    elif isinstance(value, list):
        for position, child in enumerate(value):
            yield from _secrets(child, (*path, str(position)), depth + 1)


def _is_key(value: str, path: tuple[str, ...]) -> bool:
    """In doubt it is one: a manifest has no use for long runs of letters and digits."""
    # An address is read part by part, or its path of words would be one long run.
    parts = value.split("/") if path == ("terms_url",) else [value]
    return (
        has_secret_prefix(value)
        or looks_secret(value)
        or any(looks_secret_strict(part) for part in parts)
    )


def said(name: str) -> str:
    """A name read from disk as it can be said back: no key and no control characters.

    Only a known shape of credential hides it, or the message would name nothing.
    """
    return printable(shown(name))


def _problems(error: ValidationError) -> Iterator[tuple[str, str]]:
    words = {
        "missing": "falta",
        "extra_forbidden": "sobra",
        "too_long": f"tiene más de {MAX_HOSTS} elementos",
        "not_public": "es un nombre interno o de DNS comodín, que nunca es un servicio público",
    }
    for problem in error.errors(include_input=False, include_url=False):
        path = [said(str(part)) for part in problem["loc"]]
        # The kind of cost that pydantic puts in the middle of the path.
        if path[0] == "cost" and len(path) > 1:
            del path[1]
        yield ".".join(path), words.get(problem["type"], "no cumple el esquema")


def _named(fields: list[str]) -> str:
    return "campo " + ", ".join(f"`{field}`" for field in fields)


def shown_path(folder: Path) -> str:
    return f"{FOLDER}/{said(folder.name)}"


def declared_adapter(folder: Path) -> str | None:
    """The `adapter` a folder names, even if the rest of its declaration is wrong."""
    try:
        value = _document(folder / FILE).get("adapter")
    except (_Invalid, OSError):
        return None
    if isinstance(value, str) and re.fullmatch(ADAPTER_PATTERN, value):
        return value
    return None


def integration_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **IntegrationModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))
