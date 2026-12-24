"""`script.json`: its schema and how it is read. It is only ever read."""

import json
import os
import re
import stat
from pathlib import Path
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    WithJsonSchema,
    model_validator,
)
from pydantic_core import ErrorDetails, PydanticCustomError

from mcc.shared.api import (
    SCRIPT_INVALID,
    CommandError,
    SchemaDocument,
    looks_secret,
    shown,
)
from mcc.voice.domain.review import unwritable
from mcc.voice.domain.script import (
    CUT_SIGNS,
    PHRASE,
    PHRASE_SPLIT,
    SCRIPT_FILE,
    Script,
    ScriptSheet,
    is_plain_text,
    single_take_text,
)
from mcc.voice.domain.speech import MAX_TEXT

SCHEMA_NAME: Final = "script.schema.json"
MAX_BYTES: Final = 256 * 1024
_MAX_PARAGRAPHS: Final = 200
_MAX_PARAGRAPH: Final = 5_000
# More than this says nothing new about a broken file.
_MAX_ERRORS: Final = 20
# The range the provider takes.
_SPEED: Final = (0.7, 1.2)


def _refuse(reason: str, context: dict[str, str] | None = None) -> PydanticCustomError:
    # The reason never repeats a value that could be a secret.
    return PydanticCustomError("script", reason, context)


def _safe(value: str) -> str:
    if not value.strip() or value != value.strip():
        raise _refuse("está vacío o tiene espacios al principio o al final")
    if not is_plain_text(value):
        raise _refuse("tiene saltos de línea o caracteres de control")
    if looks_secret(value):
        raise _refuse("parece una credencial")
    return value


def _paragraph(value: str) -> str:
    if value[-1] not in CUT_SIGNS:
        raise _refuse(f"no termina en un signo de corte ({' '.join(CUT_SIGNS)})")
    if not any(char.isalnum() for char in value):
        raise _refuse("no tiene ninguna letra ni número")
    if PHRASE.search(value) is None:
        raise _refuse("no tiene ninguna frase")
    # A voice that cannot be reviewed is not paid for. `_safe` has already refused secrets.
    for found in PHRASE.finditer(value):
        if unwritable(found[0]):
            raise _refuse(
                "la frase «{phrase}» tiene cifras o letras que el revisor de voz no puede "
                "escribir; escríbelas con letras, como se dicen",
                {"phrase": found[0].strip()},
            )
    return value


def _setting(value: Any) -> Any:
    # Kept as written: `0`, `0.0` and `false` are three different keys (AD-16).
    if not isinstance(value, bool | int | float) or not -1000 <= value <= 1000:
        raise _refuse("no es un número finito o `true`/`false`")
    return value


def _speed(value: Any) -> Any:
    low, high = _SPEED
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high
    ):
        raise _refuse(f"no es un número entre {low} y {high}")
    return value


Text = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_safe)]
Paragraph = Annotated[
    str,
    Field(min_length=1, max_length=_MAX_PARAGRAPH, json_schema_extra={"pattern": "[.?!:,]$"}),
    AfterValidator(_safe),
    AfterValidator(_paragraph),
]
SettingName = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
Setting = Annotated[
    Any, AfterValidator(_setting), WithJsonSchema({"type": ["boolean", "integer", "number"]})
]
Speed = Annotated[
    Any,
    AfterValidator(_speed),
    WithJsonSchema(
        {
            "anyOf": [
                {"type": "number", "minimum": _SPEED[0], "maximum": _SPEED[1]},
                {"type": "null"},
            ]
        }
    ),
]
# A name, never a path.
Piece = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$"), AfterValidator(_safe)
]
Source = Annotated[
    str,
    StringConstraints(pattern=r"^https?://[^\s]+$", max_length=2000),
    AfterValidator(_safe),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


def _integer(value: object) -> object:
    # `true` and `1.0` equal 1 and would pass for it.
    if type(value) is not int:
        raise _refuse("no es un número entero")
    return value


class VoiceModel(_Strict):
    provider: Literal["elevenlabs"]
    voice_ref: Literal["fernando", "tony"]
    model: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,64}$")]
    settings: dict[SettingName, Setting] | None = Field(default=None, min_length=1, max_length=20)
    speed: Speed = None
    seed: int | None = Field(default=None, ge=0, le=2**32 - 1)
    single_take: bool = False

    @model_validator(mode="after")
    def speed_is_said_once(self) -> Self:
        if self.settings is not None and "speed" in self.settings:
            raise _refuse("la velocidad va en `speed`, no en `settings`")
        return self


class ScriptModel(_Strict):
    """`script.json` of a video."""

    schema_version: Annotated[Literal[1], BeforeValidator(_integer)]
    title: Text
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=_MAX_PARAGRAPHS)
    voice: VoiceModel
    phrase_split: Literal["v1"] = PHRASE_SPLIT
    engine: Literal["v1"] = "v1"
    pieces: list[Piece] = Field(default_factory=list, max_length=50)
    sources: list[Source] = Field(default_factory=list, max_length=50)
    aspect: Literal["9:16", "16:9"] = "9:16"
    fps: int = Field(default=30, ge=1, le=60)

    @model_validator(mode="after")
    def fits_one_request(self) -> Self:
        if self.voice.single_take and len(single_take_text(tuple(self.paragraphs))) > MAX_TEXT:
            raise _refuse(f"en una sola toma no pueden pasar de {MAX_TEXT} caracteres")
        return self


def script_schema() -> SchemaDocument:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **ScriptModel.model_json_schema(),
    }
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    return SchemaDocument(SCHEMA_NAME, text.encode("utf-8"))


def parse_sheet(path: str, content: bytes) -> ScriptSheet:
    """The same checks as reading it, over bytes that the caller has already read."""
    model = _validated(Path(path), _parsed(Path(path), content))
    return ScriptSheet(
        tuple(model.paragraphs),
        model.voice.single_take,
        model.aspect,
        model.fps,
        model.engine,
        tuple(model.pieces),
    )


class ScriptFile:
    """The `script.json` of the folder of a video, through no link."""

    def read(self, folder: str) -> Script:
        path = Path(folder) / SCRIPT_FILE
        model = _validated(path, _parsed(path, _content(path)))
        voice = model.voice
        return Script(
            tuple(model.paragraphs),
            voice.voice_ref,
            voice.model,
            voice.settings,
            voice.speed,
            voice.seed,
            voice.single_take,
        )


def _content(path: Path) -> bytes:
    try:
        if path.parent.resolve() != path.parent:
            raise _invalid(path, "", "la carpeta del vídeo pasa por un enlace")
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError as error:
        raise _invalid(path, "", "no existe") from error
    except (OSError, RuntimeError) as error:
        raise _invalid(path, "", "no se puede leer o es un enlace") from error
    # Before `fdopen`, which raises on a folder.
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise _invalid(path, "", "no es un archivo corriente")
    with os.fdopen(handle, "rb") as file:
        try:
            content = file.read(MAX_BYTES + 1)
        except OSError as error:
            raise _invalid(path, "", "no se puede leer") from error
    if len(content) > MAX_BYTES:
        raise _invalid(path, "", f"pasa de {MAX_BYTES // 1024} KiB")
    return content


class _Repeated(ValueError):
    pass


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise _Repeated(key)
        found[key] = value
    return found


def _parsed(path: Path, content: bytes) -> Any:
    try:
        return json.loads(content.decode("utf-8"), object_pairs_hook=_object)
    except _Repeated as error:
        name = _segment(str(error))
        raise _invalid(path, "", f"repite el campo `{name}`") from None
    except (ValueError, RecursionError):
        raise _invalid(path, "", "no es un documento JSON en UTF-8") from None


def _validated(path: Path, document: Any) -> ScriptModel:
    try:
        return ScriptModel.model_validate(document)
    except ValidationError as error:
        found = error.errors(include_url=False, include_input=False)
    errors = [{"pointer": _pointer(item), "reason": _reason(item)} for item in found]
    first = errors[0]
    raise _invalid(path, first["pointer"], first["reason"], errors[:_MAX_ERRORS])


def _pointer(error: ErrorDetails) -> str:
    """A JSON Pointer to the field; a name of the file that looks secret is hidden."""
    return "".join(f"/{_segment(str(part))}" for part in error["loc"] if part != "[key]")


def _segment(name: str) -> str:
    name = shown(name)[:64]
    name = re.sub(r"[^ -~]", "?", name)
    return name.replace("~", "~0").replace("/", "~1")


def _reason(error: ErrorDetails) -> str:
    kind = error["type"]
    if kind == "script":
        return error["msg"]
    if kind == "missing":
        return "falta"
    if kind == "extra_forbidden":
        return "es un campo desconocido"
    return "no tiene el tipo o el valor que pide `schemas/script.schema.json`"


def _invalid(
    path: Path, pointer: str, reason: str, errors: list[dict[str, str]] | None = None
) -> CommandError:
    where = f", campo `{pointer}`" if pointer else ""
    return CommandError(
        SCRIPT_INVALID,
        f"Guion no válido «{path}»{where}: {reason}.",
        "Corrige el guion y repite la orden; mcc no lo ha cambiado.",
        details={
            "path": str(path),
            "field": pointer,
            "errors": errors or [{"pointer": pointer, "reason": reason}],
        },
    )
