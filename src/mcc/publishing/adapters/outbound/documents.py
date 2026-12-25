"""`publications/<account_id>.json`: its model, the source of its schema, and its parser.

Strict, unlike the other manifests: an unknown field or a repeated key is refused, as this
file says what is sent in Miguel's name.
"""

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from mcc.publishing.domain.publication import PUBLICATION_ID_PATTERN, SCHEMA_VERSION
from mcc.shared.api import MANIFEST_INVALID, SCHEMA_TOO_NEW, CommandError, SchemaDocument
from mcc.shared.domain.secrets import looks_secret

_INSTANT = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"


def _exists(value: str) -> str:
    datetime.fromisoformat(value)
    return value


Instant = Annotated[str, Field(pattern=_INSTANT), AfterValidator(_exists)]
Text = Annotated[str, Field(min_length=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AttemptModel(_Model):
    attempt_id: Text
    host_id: Text
    started_at: Instant
    remote_handle: str | None
    commit_started_at: Instant | None
    outcome: Literal["pending", "published", "rejected", "unknown"]
    error: str | None


class FrozenExperimentModel(_Model):
    """The copy of `experiment` taken when scheduling (E05-REQ-05.6)."""

    learning_id: Text
    variable: Text
    format: str | None
    hook: str | None


class PublicationModel(_Model):
    schema_version: Literal[1]
    publication_id: str = Field(pattern=PUBLICATION_ID_PATTERN)
    video_id: Text
    account_id: Text
    status: Literal["draft", "scheduled", "publishing", "published", "failed", "measured"]
    # Null only where the old system no longer has the file: in an imported send, or in the
    # draft the import wrote for a pending one.
    render_id: Text | None
    sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    caption: str | None
    title: str | None
    privacy: Literal["public", "unlisted", "private"] | None
    ai_label: bool
    cover_at_s: float | None = Field(ge=0, allow_inf_nan=False)
    scheduled_at: Instant | None
    experiment: FrozenExperimentModel | None
    # Where the confirmation of the same file on another account came from.
    source: str | None
    attempts: list[AttemptModel]
    post_id: str | None
    url: str | None
    published_at: Instant | None
    # Brought from the old system, already sent: only then may text and times be unknown.
    imported: bool
    # Imported and only the day of `published_at` is known: its time of day means nothing.
    time_unknown: bool = False
    # What the import last wrote on a pending one; if it no longer matches, `mcc` changed it.
    legacy_digest: str | None = None
    # Written by hand: the message where Miguel accepts that the file of this send is unknown.
    owner_confirmation: Text | None = None

    @model_validator(mode="after")
    def complete_for_its_status(self) -> "PublicationModel":
        sent = self.status in ("publishing", "published", "measured")
        if self.imported:
            if not sent:
                raise ValueError("una publicación importada ya se envió")
            return self
        unsendable = self.status == "draft" and self.legacy_digest is not None
        unsendable = unsendable and self.render_id is None and self.sha256 is None
        if not unsendable and (self.render_id is None or self.sha256 is None):
            raise ValueError("falta `render_id` o `sha256`")
        if self.caption is None:
            raise ValueError("falta `caption`")
        if self.status != "draft" and self.scheduled_at is None:
            raise ValueError("falta `scheduled_at`")
        if self.status in ("published", "measured") and None in (self.post_id, self.published_at):
            raise ValueError("falta `post_id` o `published_at`")
        return self


def publication_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **PublicationModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument("publication.schema.json", text.encode("utf-8"))


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("clave repetida")
    return dict(pairs)


class JsonPublications:
    """The `Codec` of the application."""

    def parse(self, path: str, content: bytes) -> dict[str, Any]:
        """The document, or which file is wrong; no value of it is repeated."""
        try:
            document = json.loads(content.decode("utf-8"), object_pairs_hook=_object)
            version = document.get("schema_version") if isinstance(document, dict) else None
            if type(version) is int and version > SCHEMA_VERSION:
                raise CommandError(
                    SCHEMA_TOO_NEW,
                    f"«{path}» tiene el esquema {version} y esta versión llega al "
                    f"{SCHEMA_VERSION}.",
                    "Actualiza mcc en esta máquina.",
                    details={"path": path, "field": "schema_version"},
                )
            # `true` and `1.0` equal 1, and are not it.
            if isinstance(document, dict) and type(version) is not int:
                raise _invalid(path, "`schema_version` no es un número entero")
            PublicationModel.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_url=False, include_input=False)[0]
            field = ".".join(str(part) for part in first["loc"])
            # An unknown key is free text: one that looks like a secret is not repeated.
            if looks_secret(field):
                field = "(uno que no se repite)"
            raise _invalid(path, f"campo `{field}`: {first['msg']}") from error
        except (ValueError, RecursionError) as error:
            raise _invalid(path, "no se puede leer como una publicación") from error
        assert isinstance(document, dict)  # the model validated it
        return document

    def dump(self, path: str, document: dict[str, Any]) -> bytes:
        """The bytes to write, only if they read back as the same publication."""
        content = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        self.parse(path, content)
        return content


def _invalid(path: str, reason: str) -> CommandError:
    return CommandError(
        MANIFEST_INVALID,
        f"Publicación no válida «{path}»: {reason}.",
        "Corrige el archivo a mano; mcc no lo ha cambiado.",
        details={"path": path},
    )
