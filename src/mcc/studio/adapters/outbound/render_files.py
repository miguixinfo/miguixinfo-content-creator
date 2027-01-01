"""`renders/vNNN.json` and `qa/quality.json`: their models, how they are written and read,
and the work folder of one render."""

import contextlib
import hashlib
import json
import shutil
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcc.shared.api import WORK_DIR_NOT_USABLE, CommandError, SchemaDocument
from mcc.studio.adapters.outbound.files import read_plain
from mcc.studio.adapters.outbound.qa import put, write_bytes
from mcc.studio.adapters.outbound.scratch import ScratchCompositions
from mcc.studio.domain.frames import QA
from mcc.studio.domain.quality import Measures, QualityFailure
from mcc.studio.domain.render import QUALITY_FILE, Provenance, QualityRecord, Trim

# The file of the work folder that did not pass.
REJECTED: Final = "failed.mp4"
_JSON_LIMIT: Final = 256 * 1024
_Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_ProjectId = Annotated[str, Field(min_length=1, max_length=64)]
_RenderId = Annotated[str, Field(pattern=r"^rnd_[0-9A-HJKMNP-TV-Z]{26}$")]
_VideoId = Annotated[str, Field(pattern=r"^vid_[0-9A-HJKMNP-TV-Z]{26}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MeasuresModel(_Model):
    bytes: int
    video_streams: int
    audio_streams: int
    video_codec: str | None
    video_profile: str | None
    pix_fmt: str | None
    width: int | None
    height: int | None
    nominal_rate: str | None
    average_rate: str | None
    frames: int | None
    duration_s: float | None
    container_duration_s: float | None
    video_duration_s: float | None
    audio_duration_s: float | None
    audio_codec: str | None
    channels: int | None
    sample_rate: int | None
    integrated_lufs: float | None
    true_peak_dbtp: float | None


class InputModel(_Model):
    path: str
    sha256: _Hash


class TrimModel(_Model):
    source_render_id: _RenderId
    first_frame: Annotated[int, Field(ge=0)]
    # Not in.
    end_frame: Annotated[int, Field(ge=1)]


class RenderModel(_Model):
    """`renders/vNNN.json`, with the names of the contract."""

    schema_version: Literal[1]
    project_id: _ProjectId
    video_id: _VideoId
    render_id: _RenderId
    version: Annotated[int, Field(ge=1)]
    kind: Literal["preview", "final"]
    # For a render made from another one (`video trim`).
    parent_render_id: str | None
    # The profile it passed; none for a preview.
    profile: str | None
    created_at: str
    fingerprint: _Hash
    engine: str
    pieces: list[str]
    aspect: Literal["9:16", "16:9"]
    inputs: list[InputModel]
    tools: dict[str, str]
    settings: dict[str, str | int | float]
    width: int | None
    height: int | None
    fps: int
    duration_s: float | None
    loudness_lufs: float | None
    size_bytes: int
    sha256: _Hash
    measures: MeasuresModel
    # Only in a trimmed version.
    trim: TrimModel | None = None


class FailureModel(_Model):
    code: str
    message: str


class QualityModel(_Model):
    """`qa/quality.json`."""

    schema_version: Literal[1]
    project_id: _ProjectId
    video_id: _VideoId
    checked_at: str
    fingerprint: _Hash
    profile: str
    sha256: _Hash
    passed: bool
    measures: MeasuresModel
    failures: list[FailureModel]


class RenderRecords:
    def provenance_bytes(self, provenance: Provenance) -> bytes:
        said = asdict(provenance)
        mark = said.pop("output_sha256")
        said["pieces"] = list(provenance.pieces)
        said["inputs"] = [
            {"path": name, "sha256": provenance.inputs[name]} for name in sorted(provenance.inputs)
        ]
        said["tools"] = dict(provenance.tools)
        said["settings"] = dict(provenance.settings)
        measures = provenance.measures
        # Left out of the others, which are read as before by an older `mcc`.
        return _bytes(
            RenderModel(
                schema_version=1,
                width=measures.width,
                height=measures.height,
                duration_s=measures.duration_s,
                loudness_lufs=measures.integrated_lufs,
                size_bytes=measures.bytes,
                sha256=mark,
                **said,
            ),
            leave_out={"trim"} if provenance.trim is None else None,
        )

    def provenance(self, folder: str, name: str) -> Provenance | None:
        found = _load(RenderModel, folder, name)
        if found is None:
            return None
        return Provenance(
            found.project_id,
            found.video_id,
            found.render_id,
            found.version,
            found.kind,
            found.created_at,
            found.fingerprint,
            found.engine,
            tuple(found.pieces),
            found.aspect,
            found.fps,
            {item.path: item.sha256 for item in found.inputs},
            found.tools,
            found.settings,
            Measures(**found.measures.model_dump()),
            found.profile,
            found.sha256,
            found.parent_render_id,
            None if found.trim is None else Trim(**found.trim.model_dump()),
        )

    def write_quality(self, folder: str, record: QualityRecord) -> None:
        said: dict[str, Any] = asdict(record)
        said["failures"] = list(said["failures"])
        said["passed"] = record.passed
        put(folder, QUALITY_FILE, _bytes(QualityModel(schema_version=1, **said)))

    def quality(self, folder: str) -> QualityRecord | None:
        found = _load(QualityModel, folder, f"{QA}/{QUALITY_FILE}")
        if found is None or found.passed != (not found.failures):
            return None
        return QualityRecord(
            found.project_id,
            found.video_id,
            found.checked_at,
            found.fingerprint,
            found.profile,
            found.sha256,
            Measures(**found.measures.model_dump()),
            tuple(QualityFailure(f.code, f.message) for f in found.failures),
        )

    def file_sha256(self, path: Path) -> str:
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def digest(self, folder: str, path: str) -> str | None:
        target = Path(folder) / path
        try:
            if target.resolve() != target or not target.is_file():
                return None
            return self.file_sha256(target)
        except (OSError, RuntimeError):
            return None


class RenderWork:
    """`<MCC_SCRATCH_DIR>/studio/<project>/<video>/render/`, one attempt at a time."""

    def __init__(self, scratch: str) -> None:
        self._scratch = ScratchCompositions(scratch)

    @contextmanager
    def attempt(self, project_id: str, video_id: str, files: Mapping[str, bytes]) -> Iterator[Path]:
        folder = Path(self._scratch.path(project_id, video_id, "render"))
        try:
            self._scratch.made(folder.parent)
            # What a stopped attempt left is of no use.
            _remove(folder)
            # Only its owner writes in it: what is measured there is what gets registered.
            folder.mkdir(mode=0o700)
            write_bytes(folder / "composition", files)
        except (OSError, RuntimeError) as error:
            raise _unusable(folder) from error
        try:
            yield folder
        except OSError as error:
            raise _unusable(folder) from error
        finally:
            with contextlib.suppress(OSError):
                for entry in folder.iterdir():
                    if entry.name != REJECTED:
                        _remove(entry)
                if not any(folder.iterdir()):
                    folder.rmdir()

    def keep(self, folder: Path, file: Path) -> str:
        kept = folder / REJECTED
        file.replace(kept)
        return str(kept)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _load[Loaded: _Model](model: type[Loaded], folder: str, name: str) -> Loaded | None:
    try:
        content = read_plain(folder, name, _JSON_LIMIT)
        return None if content is None else model.model_validate_json(content)
    except (CommandError, ValueError):
        return None


def _bytes(model: BaseModel, leave_out: set[str] | None = None) -> bytes:
    said = model.model_dump(mode="json", exclude=leave_out)
    return (json.dumps(said, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _unusable(path: Path) -> CommandError:
    return CommandError(
        WORK_DIR_NOT_USABLE,
        f"No se puede escribir en la carpeta de trabajo «{path}»: hay un enlace o faltan "
        "permisos o espacio.",
        "Revisa MCC_SCRATCH_DIR.",
        details={"variable": "MCC_SCRATCH_DIR", "path": str(path)},
    )


def contract_documents() -> tuple[SchemaDocument, ...]:
    documents = (("render.schema.json", RenderModel), ("quality.schema.json", QualityModel))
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
