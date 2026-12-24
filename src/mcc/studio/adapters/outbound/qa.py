"""`qa/` of the folder of a video: the sheets, their records and the note of the review.

A sheet and its record are new files under the next free number; only the note is replaced.
No part of the way may be a link.
"""

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mcc.shared.api import CONTENT_ROOT_NOT_WRITABLE, SHEET_CHANGED, CommandError, SchemaDocument
from mcc.studio.adapters.outbound.files import read_plain
from mcc.studio.domain.frames import (
    NOTE_FILE,
    QA,
    Reviewer,
    ReviewNote,
    SheetRecord,
)

SHEET_LIMIT: Final = 30 * 1024 * 1024
_JSON_LIMIT: Final = 64 * 1024
_NUMBERED: Final = re.compile(r"sheet-v(\d{3,9})\.(?:jpg|json)", re.ASCII)
_Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_ProjectId = Annotated[str, Field(min_length=1, max_length=64)]
_VideoId = Annotated[str, Field(pattern=r"^vid_[0-9A-HJKMNP-TV-Z]{26}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SheetModel(_Model):
    """`qa/sheet-vNNN.json`."""

    schema_version: Literal[1]
    project_id: _ProjectId
    video_id: _VideoId
    fingerprint: _Hash
    sheet_sha256: _Hash
    seconds: Annotated[list[float], Field(min_length=1, max_length=200)]


class ReviewModel(_Model):
    """`qa/frames-review.json`."""

    schema_version: Literal[1]
    project_id: _ProjectId
    video_id: _VideoId
    reviewed_by: Literal["agent", "owner"]
    reviewed_at: Annotated[str, Field(min_length=1, max_length=40)]
    fingerprint: _Hash
    sheet: Annotated[str, Field(pattern=r"^qa/sheet-v[0-9]{3,9}\.jpg$")]
    sheet_sha256: _Hash


class QaFiles:
    def sheet(self, folder: str, name: str) -> bytes | None:
        return _read(folder, name, SHEET_LIMIT)

    def record(self, folder: str, name: str) -> SheetRecord | None:
        name = name.removesuffix(".jpg") + ".json"
        content = _read(folder, name, _JSON_LIMIT)
        if content is None:
            return None
        try:
            found = SheetModel.model_validate_json(content)
        except ValidationError as error:
            raise _broken(name) from error
        return SheetRecord(
            found.project_id,
            found.video_id,
            found.fingerprint,
            found.sheet_sha256,
            tuple(found.seconds),
        )

    def note(self, folder: str) -> ReviewNote | None:
        content = _read(folder, NOTE_FILE, _JSON_LIMIT)
        if content is None:
            return None
        try:
            found = ReviewModel.model_validate_json(content)
        except ValidationError as error:
            raise _broken(NOTE_FILE) from error
        return ReviewNote(
            found.project_id,
            found.video_id,
            Reviewer(found.reviewed_by),
            found.reviewed_at,
            found.fingerprint,
            found.sheet,
            found.sheet_sha256,
        )

    def next_name(self, folder: str) -> str:
        qa = Path(folder) / QA
        try:
            names = [entry.name for entry in qa.iterdir()]
        except FileNotFoundError:
            names = []
        except OSError as error:
            raise _unwritable(qa) from error
        numbers = [int(found[1]) for name in names if (found := _NUMBERED.fullmatch(name))]
        return f"sheet-v{max(numbers, default=0) + 1:03d}.jpg"

    def add(self, folder: str, sheet: bytes, record: SheetRecord) -> str:
        qa = self._folder(folder)
        document = SheetModel(
            schema_version=1,
            project_id=record.project_id,
            video_id=record.video_id,
            fingerprint=record.fingerprint,
            sheet_sha256=record.sheet_sha256,
            seconds=list(record.seconds),
        )
        name = self.next_name(folder)
        _put(qa / name, sheet, replace=False)
        _put(qa / name.replace(".jpg", ".json"), _bytes(document), replace=False)
        return name

    def note_document(self, note: ReviewNote) -> dict[str, Any]:
        return _note_model(note).model_dump(mode="json")

    def write_note(self, folder: str, note: ReviewNote) -> dict[str, Any]:
        qa = self._folder(folder)
        _put(qa / NOTE_FILE, _bytes(_note_model(note)), replace=True)
        return self.note_document(note)

    def _folder(self, folder: str) -> Path:
        qa = Path(folder) / QA
        try:
            if qa.parent.resolve() != qa.parent:
                raise _unwritable(qa)
            qa.mkdir(exist_ok=True)
            if qa.is_symlink() or not qa.is_dir():
                raise _unwritable(qa)
        except (OSError, RuntimeError) as error:
            raise _unwritable(qa) from error
        return qa


def _note_model(note: ReviewNote) -> ReviewModel:
    return ReviewModel(
        schema_version=1,
        project_id=note.project_id,
        video_id=note.video_id,
        reviewed_by=note.reviewed_by.value,
        reviewed_at=note.reviewed_at,
        fingerprint=note.fingerprint,
        sheet=note.sheet,
        sheet_sha256=note.sheet_sha256,
    )


def _read(folder: str, name: str, limit: int) -> bytes | None:
    try:
        return read_plain(folder, f"{QA}/{name}", limit)
    except CommandError as error:
        raise _broken(name) from error


def _bytes(model: BaseModel) -> bytes:
    return (json.dumps(model.model_dump(mode="json"), indent=2) + "\n").encode("utf-8")


def _put(target: Path, content: bytes, *, replace: bool) -> None:
    """The whole file or nothing. Without `replace`, only where there is nothing; the caller
    holds the turn of the video, so looking and renaming is enough."""
    try:
        if target.is_symlink() or (not replace and os.path.lexists(target)):
            raise _unwritable(target)
        handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            Path(temporary).chmod(0o644)
            Path(temporary).replace(target)
        finally:
            Path(temporary).unlink(missing_ok=True)
        if target.read_bytes() != content:
            raise _unwritable(target)
    except OSError as error:
        raise _unwritable(target) from error


def _broken(name: str) -> CommandError:
    return CommandError(
        SHEET_CHANGED,
        f"«{QA}/{name}» no se puede usar: está dañado o es un enlace.",
        "Genera otra hoja con `mcc video frames` y mira esa.",
        details={"file": f"{QA}/{name}"},
    )


def _unwritable(path: Path) -> CommandError:
    return CommandError(
        CONTENT_ROOT_NOT_WRITABLE,
        f"No se puede guardar «{path}»: hay un enlace o algo en su sitio, o faltan permisos o "
        "espacio.",
        "Revisa la carpeta `qa` del vídeo.",
        details={"path": str(path)},
    )


def contract_documents() -> tuple[SchemaDocument, ...]:
    documents = (
        ("frames-review.schema.json", ReviewModel),
        ("frames-sheet.schema.json", SheetModel),
    )
    return tuple(
        SchemaDocument(
            name,
            (
                json.dumps(
                    {
                        "$schema": "https://json-schema.org/draft/2020-12/schema",
                        **model.model_json_schema(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            ).encode("utf-8"),
        )
        for name, model in documents
    )
