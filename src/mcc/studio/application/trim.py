"""`mcc video trim`: a part of the current final render as another final version (E10-REQ-04).

The picture is taken from the render that was never trimmed, so it is encoded again only once
whatever the number of trims. The new file goes through the same quality control as a render;
one that does not pass is not registered and nothing of the video changes.
"""

import logging
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import isfinite
from pathlib import Path
from typing import Any, Final, Protocol

from mcc.media.api import VideoUnreadable, nearest_frame
from mcc.shared.api import (
    EVIDENCE_MISSING,
    INVALID_TRANSITION,
    QUALITY_FAILED,
    RENDER_CHANGED,
    RENDER_FAILED,
    TRIM_INVALID,
    WRONG_VIDEO_KIND,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.studio.application.render import MediaTool, Order, Records, VideoStore, WorkFolder, measure
from mcc.studio.domain.quality import Measures, Profile, judge, profile_for
from mcc.studio.domain.render import Provenance, QualityRecord, Trim, record_name
from mcc.workspace.api import NewRender, VideoSheet, require_current_final

_log = logging.getLogger("mcc.studio.trim")
# The states of a video that has a final version to trim.
TRIM_STATES: Final = ("review", "approved")
# Less than this is a slip of the hand, not a rule of any network.
MIN_TRIM_S: Final = 1


class CutTool(MediaTool, Protocol):
    def cut(
        self,
        source: str,
        target: str,
        rate: Fraction,
        first: int,
        last: int,
        heard: Callable[[int], None],
    ) -> None: ...

    def version(self) -> str: ...


@dataclass(frozen=True)
class Cut:
    """What is going to be made, once nothing refuses it."""

    video: VideoSheet
    # The version that is trimmed, and the untrimmed render its picture comes from.
    parent: Mapping[str, Any]
    made: Provenance
    source: Mapping[str, Any]
    trim: Trim
    profile: Profile

    @property
    def seconds(self) -> float:
        return (self.trim.end_frame - self.trim.first_frame) / self.made.fps


@dataclass(frozen=True)
class Trimmer:
    locate: Callable[[str, str], VideoSheet]
    document: Callable[[str, str], Mapping[str, Any]]
    media: Callable[[], CutTool]
    work: Callable[[str], WorkFolder]
    records: Records
    videos: VideoStore
    # The turn of the renders of a video: one at a time, drawn or trimmed.
    turn: Callable[[str, str], AbstractContextManager[None]]
    now: Callable[[], str]
    version: str

    def trim(
        self, order: Order, render_id: str, in_s: float, out_s: float, *, dry_run: bool
    ) -> CommandResult:
        cut = self._prepare(order, render_id, in_s, out_s)
        if dry_run:
            return self._plan(order, cut)
        self.videos.writable(order.project_id, order.video_id)
        media = self.media()
        # Before anything moves: a missing tool changes nothing.
        tools = {"ffmpeg": media.version(), "mcc": self.version}
        with self.turn(order.project_id, order.video_id):
            # Read again with the turn: another render may have changed it.
            cut = self._prepare(order, render_id, in_s, out_s)
            self.videos.sweep(order)
            work = self.work(order.project_id)
            with work.attempt(order.project_id, order.video_id, {}) as folder:
                output = self._encode(cut, media, folder)
                output, measures, sound, mark = measure(
                    media, self.records, folder, output, cut.made.fps, False
                )
                quality = self._control(order, cut, work, folder, output, measures, mark)
                _progress(100)
                return self._keep(order, cut, output, measures, mark, tools, sound, quality)

    def _prepare(self, order: Order, render_id: str, in_s: float, out_s: float) -> Cut:
        """Everything that can refuse a trim before encoding; writes nothing."""
        video = self.locate(order.project_id, order.video_id)
        document = self.document(order.project_id, order.video_id)
        if document["kind"] != "generated":
            raise CommandError(
                WRONG_VIDEO_KIND,
                "Solo se recorta así un vídeo generado.",
                "El material real se recorta en su montaje.",
                details={"kind": document["kind"]},
            )
        if document["status"] not in TRIM_STATES:
            raise CommandError(
                INVALID_TRANSITION,
                f"Un vídeo en {document['status']} no se puede recortar.",
                "Se recorta la última versión final de un vídeo en `review` o `approved`.",
                details={"from": document["status"], "allowed": list(TRIM_STATES)},
            )
        parent = require_current_final(dict(document), render_id)
        made = self._made(video, parent)
        trim = _part(made, in_s, out_s)
        by_id = {r["render_id"]: r for r in document["renders"]}
        source = by_id.get(trim.source_render_id)
        # Hashed here: a file that is not the registered one is not encoded.
        if (
            source is None
            or self.records.digest(_folder(video), source["path"]) != (source["sha256"])
        ):
            raise CommandError(
                RENDER_CHANGED,
                "El archivo de la versión de origen falta o no es el que se registró.",
                "Recupéralo, por ejemplo con `mcc sync pull`, o vuelve a renderizar el vídeo.",
                details={"render_id": trim.source_render_id},
            )
        # An unknown profile is said before encoding, as `video render` does.
        profile = profile_for(
            f"{video.project_folder.rstrip('/')}/project.yaml", video.output_profile, made.aspect
        )
        return Cut(video, parent, made, source, trim, profile)

    def _made(self, video: VideoSheet, parent: Mapping[str, Any]) -> Provenance:
        """How that version was made; without it there is nothing to say of the new one."""
        made = self.records.provenance(_folder(video), record_name(parent["path"]))
        if (
            made is None
            or made.kind != "final"
            or (made.project_id, made.video_id) != (video.project_id, video.video_id)
            or (made.render_id, made.output_sha256) != (parent["render_id"], parent["sha256"])
            or made.measures.frames is None
        ):
            raise CommandError(
                EVIDENCE_MISSING,
                "No consta cómo se hizo esa versión: no se puede recortar.",
                "Una versión importada o sin su archivo de procedencia se recorta tras volver a "
                "hacerla con `mcc video render`.",
                details={"evidence": "provenance", "render_id": parent["render_id"]},
            )
        return made

    def _plan(self, order: Order, cut: Cut) -> CommandResult:
        data = {
            "changed": False,
            **_facts(order, cut),
            "status": cut.video.status,
            "plan": {
                "creates": ["renders/vNNN.mp4", "renders/vNNN.json"],
                "from": cut.video.status,
                "to": "review",
            },
        }
        return CommandResult(data=data, text="Se recortaría: no se ha escrito nada.")

    def _encode(self, cut: Cut, media: CutTool, folder: Path) -> Path:
        source, output = Path(_folder(cut.video)) / cut.source["path"], folder / "render.mp4"
        try:
            media.cut(
                str(source),
                str(output),
                Fraction(cut.made.fps),
                cut.trim.first_frame,
                cut.trim.end_frame,
                # The sound and the control come after.
                lambda percent: _progress(percent * 9 // 10),
            )
        except VideoUnreadable as error:
            raise CommandError(
                RENDER_FAILED,
                f"No se ha podido recortar: {error}.",
                "Repite la orden; si sigue, comprueba `mcc doctor --profile studio`.",
            ) from error
        if self.records.digest(_folder(cut.video), cut.source["path"]) != cut.source["sha256"]:
            raise CommandError(
                RENDER_CHANGED,
                "La versión de origen ha cambiado mientras se recortaba: se descarta.",
                "Repite la orden.",
                details={"render_id": cut.trim.source_render_id},
            )
        return output

    def _control(
        self,
        order: Order,
        cut: Cut,
        work: WorkFolder,
        folder: Path,
        output: Path,
        measures: Measures,
        mark: str,
    ) -> QualityRecord:
        made, profile = cut.made, cut.profile
        failures = judge(measures, profile, cut.seconds, made.fps)
        record = QualityRecord(
            order.project_id,
            order.video_id,
            self.now(),
            made.fingerprint,
            profile.name,
            mark,
            measures,
            failures,
        )
        if not failures:
            return record
        # Nothing is written of it in the video: its versions and its control are the same.
        listed = "; ".join(f"{f.code}: {f.message}" for f in failures)
        raise CommandError(
            QUALITY_FAILED,
            f"El recorte no pasa el control de calidad: {listed}.",
            "La versión anterior sigue igual. Si falla el volumen, prueba con otro tramo; si no, "
            "vuelve a hacer el vídeo con `mcc video render`.",
            details={
                "failures": [asdict(failure) for failure in failures],
                "measures": asdict(measures),
                "path": work.keep(folder, output),
                "profile": profile.name,
                "expected_frames": cut.trim.end_frame - cut.trim.first_frame,
            },
        )

    def _keep(
        self,
        order: Order,
        cut: Cut,
        output: Path,
        measures: Measures,
        sha256: str,
        tools: Mapping[str, str],
        settings: Mapping[str, Any],
        quality: QualityRecord,
    ) -> CommandResult:
        made, created_at = cut.made, self.now()

        def provenance(render_id: str, version: int, mark: str) -> bytes:
            return self.records.provenance_bytes(
                Provenance(
                    order.project_id,
                    order.video_id,
                    render_id,
                    version,
                    "final",
                    created_at,
                    made.fingerprint,
                    made.engine,
                    made.pieces,
                    made.aspect,
                    made.fps,
                    made.inputs,
                    tools,
                    settings,
                    measures,
                    quality.profile,
                    mark,
                    cut.parent["render_id"],
                    cut.trim,
                )
            )

        stored = self.videos.store(
            order,
            NewRender(
                str(output),
                "final",
                measures.duration_s or 0.0,
                sha256,
                provenance,
                cut.parent["render_id"],
            ),
            TRIM_STATES,
        )
        warnings = stored.warnings
        try:
            # Only now is it the last control of a final render of the video.
            self.records.write_quality(_folder(cut.video), quality)
        except CommandError as error:
            # The version is registered: saying that the order failed would be false. Its own
            # provenance keeps the measures and the profile that it passed.
            warnings = (
                *warnings,
                WarningInfo(
                    "QUALITY_NOT_WRITTEN",
                    f"El recorte está guardado, pero no su `qa/quality.json`: {error.message}",
                ),
            )
        entry = stored.data["render"]
        data: dict[str, Any] = {
            "changed": True,
            **_facts(order, cut),
            "render": entry,
            "path": f"{_folder(cut.video)}/{entry['path']}",
            "provenance": record_name(entry["path"]),
            "status": stored.data["video"]["status"],
            "measures": asdict(measures),
            "quality": {"profile": quality.profile, "passed": True},
        }
        text = f"Recorte guardado en {data['path']}: el vídeo está en {data['status']}."
        return CommandResult(data=data, text=text, warnings=warnings)


def _part(made: Provenance, in_s: float, out_s: float) -> Trim:
    """The frames asked, counted in the untrimmed render (E10-REQ-04.4, 04.7 and 05.1)."""
    frames = made.measures.frames or 0
    reason = None
    first = end = 0
    if not (isfinite(in_s) and isfinite(out_s)):
        reason = "la entrada y la salida son segundos"
    else:
        first, end = (nearest_frame(value, Fraction(made.fps)) for value in (in_s, out_s))
        if in_s < 0 or end > frames:
            reason = f"la versión va de 0 a {frames / made.fps:.3f} segundos"
        elif end - first < MIN_TRIM_S * made.fps:
            reason = f"el tramo debe durar al menos {MIN_TRIM_S} segundo"
        elif (first, end) == (0, frames):
            reason = "ese tramo es el vídeo entero"
    if reason is not None:
        raise CommandError(
            TRIM_INVALID,
            f"El tramo no vale: {reason}.",
            "Corrige `--in` y `--out`, en segundos de esa versión.",
            details={"duration_s": round(frames / made.fps, 3), "min_s": MIN_TRIM_S},
        )
    if made.trim is None:
        return Trim(made.render_id, first, end)
    begins = made.trim.first_frame
    return Trim(made.trim.source_render_id, begins + first, begins + end)


def _facts(order: Order, cut: Cut) -> dict[str, Any]:
    return {
        "video_id": order.video_id,
        "kind": "final",
        "parent_render_id": cut.parent["render_id"],
        "trim": asdict(cut.trim),
        "duration_s": round(cut.seconds, 3),
    }


def _folder(video: VideoSheet) -> str:
    return video.folder.rstrip("/")


def _progress(percent: int) -> None:
    _log.info("trim", extra={"progress": ("trim", percent)})
