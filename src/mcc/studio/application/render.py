"""`mcc video render`: draw the composition with HyperFrames in the work folder, measure the
file, and only then keep it as a new version (E04-REQ-10 and 11, AD-18).

A final render asks for the reviewed frames again, moves the video to `render`, and leaves it
in `review` if the file passes the quality control or in `production` if it does not. A file
that does not pass stays in the work folder and takes no version number. Also the proofs of
those two steps, read from what was written.
"""

import logging
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final, Protocol

from mcc.media.api import Loudness, Mastered, Probe, VideoUnreadable
from mcc.shared.api import (
    EVIDENCE_MISSING,
    INVALID_TRANSITION,
    QUALITY_FAILED,
    RENDER_CHANGED,
    RENDER_FAILED,
    REVISION_CONFLICT,
    TOOL_MISSING,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.studio.application.compose import Built, Composer
from mcc.studio.domain.quality import Measures, Profile, expected_frames, judge, profile_for
from mcc.studio.domain.render import (
    FINAL_STATES,
    PREVIEW_STATES,
    QUALITY_FILE,
    Provenance,
    QualityRecord,
    record_name,
    time_limit,
)
from mcc.workspace.api import NewRender, VideoSheet, VideoStatus

_log = logging.getLogger("mcc.studio.render")

# A render with no network namespace of its own: only the proxy stood between it and the network.
ISOLATION_PROXY_ONLY: Final = "ISOLATION_PROXY_ONLY"
_PROXY_ONLY: Final = (
    "Este sistema no da un espacio de red propio: al render solo lo ha aislado el *proxy*. No "
    "impide el UDP directo (WebTransport o WebRTC desde un marco o un *worker*) ni lo que haga "
    "un proceso que no use el *proxy*. Compruébalo con `mcc doctor --profile studio`."
)


class CompositionRenderer(Protocol):
    def tools(self) -> Mapping[str, str]:
        """The version of each tool; `TOOL_MISSING` if one is not there."""
        ...

    def render(
        self,
        folder: Path,
        *,
        fps: int,
        final: bool,
        seconds: float,
        progress: Callable[[int], None],
    ) -> tuple[Path, Mapping[str, Any]]:
        """Draws `folder/composition` with no network. Returns the file and the settings
        used; `RENDER_FAILED` if it cannot, takes over `seconds` or asks for the network."""
        ...


class MediaTool(Protocol):
    def probe(self, path: str) -> Probe: ...

    def loudness(self, path: str) -> Loudness: ...

    def master(self, source: str, target: str) -> Mastered: ...


class WorkFolder(Protocol):
    def attempt(
        self, project_id: str, video_id: str, files: Mapping[str, bytes]
    ) -> AbstractContextManager[Path]:
        """An empty folder with the composition in it, emptied on the way out except for
        a file that was rejected."""
        ...

    def keep(self, folder: Path, file: Path) -> str:
        """Keeps that file after the attempt; returns where."""
        ...


class Records(Protocol):
    def write_quality(self, folder: str, record: QualityRecord) -> None: ...

    def quality(self, folder: str) -> QualityRecord | None:
        """None if there is none or it cannot be understood."""
        ...

    def provenance(self, folder: str, name: str) -> Provenance | None: ...

    def provenance_bytes(self, provenance: Provenance) -> bytes: ...

    def file_sha256(self, path: Path) -> str:
        """That of a file of the work folder."""
        ...

    def digest(self, folder: str, path: str) -> str | None:
        """The SHA-256 of a render; None if it cannot be read through no link."""
        ...


def passed_control(records: "Records", folder: str, render: Mapping[str, Any]) -> bool:
    """Whether that very render is on record as a final one that passed its control: only
    then is its provenance written with a profile."""
    record = records.provenance(folder, record_name(render["path"]))
    return (
        record is not None
        and record.kind == "final"
        and record.profile is not None
        and (record.render_id, record.output_sha256) == (render["render_id"], render["sha256"])
    )


@dataclass(frozen=True)
class Order:
    project_id: str
    video_id: str
    request_id: str
    actor: str


class VideoStore(Protocol):
    """What the render asks `workspace` to write."""

    def writable(self, project_id: str, video_id: str) -> str: ...

    def sweep(self, order: Order) -> None:
        """Removes what a killed render left half copied among the renders of the video."""
        ...

    def move(self, order: Order, target: VideoStatus) -> None: ...

    def store(self, order: Order, new: NewRender, statuses: tuple[str, ...]) -> CommandResult: ...


@dataclass(frozen=True)
class Renderer:
    composer: Composer
    # The gate of `production` to `render` (story 7).
    reviewed: Callable[[VideoSheet], bool]
    # By project.
    renderer: Callable[[], CompositionRenderer]
    media: Callable[[], MediaTool]
    work: Callable[[str], WorkFolder]
    records: Records
    videos: VideoStore
    # One render at a time for each video.
    turn: Callable[[str, str], AbstractContextManager[None]]
    now: Callable[[], str]
    # That of `mcc`, which masters the sound.
    version: str

    def render(self, order: Order, *, preview: bool, dry_run: bool) -> CommandResult:
        video, built, profile = self._prepare(order, preview)
        if dry_run:
            return self._plan(order, video, built, preview)
        self.videos.writable(order.project_id, order.video_id)
        renderer = self.renderer()
        # Before anything moves: a missing tool changes nothing.
        tools = renderer.tools()
        with self.turn(order.project_id, order.video_id):
            # Read again with the turn: another render may have moved it.
            video, built, profile = self._prepare(order, preview)
            self.videos.sweep(order)
            if not preview and video.status == VideoStatus.PRODUCTION:
                self.videos.move(order, VideoStatus.RENDER)
            work = self.work(order.project_id)
            with work.attempt(order.project_id, order.video_id, built.files) as folder:
                output, settings = renderer.render(
                    folder,
                    fps=built.fps,
                    final=not preview,
                    seconds=time_limit(built.timings.duration_s),
                    progress=_progress,
                )
                output, measures, sound, mark = self._measure(folder, output, built.fps, preview)
                self._unchanged(order, built)
                if not preview:
                    self._control(
                        order, video, built, profile, work, folder, output, measures, mark
                    )
                settings = {**settings, **sound}
                warnings: tuple[WarningInfo, ...] = ()
                if settings.get("network") == "proxy":
                    settings["network_warning"] = ISOLATION_PROXY_ONLY
                    warnings = (WarningInfo(ISOLATION_PROXY_ONLY, _PROXY_ONLY),)
                stored = self._keep(
                    order,
                    built,
                    profile,
                    output,
                    mark,
                    measures,
                    preview,
                    {**tools, "mcc": self.version},
                    settings,
                )
                return replace(stored, warnings=(*warnings, *stored.warnings))

    def passed(self, video: VideoSheet, document: Mapping[str, Any]) -> bool:
        """`render` to `review`: the current final render passed, is still the file that
        passed, is that of the composition as it is now and was not rejected."""
        finals = [r for r in document["renders"] if r["kind"] == "final"]
        if not finals:
            return False
        current = max(finals, key=lambda r: r["version"])
        folder = video.folder.rstrip("/")
        record = self.records.provenance(folder, record_name(current["path"]))
        if (
            record is None
            or record.kind != "final"
            or record.profile is None
            or (record.project_id, record.video_id) != (video.project_id, video.video_id)
            or (record.render_id, record.version) != (current["render_id"], current["version"])
            or record.output_sha256 != current["sha256"]
            or self.records.digest(folder, current["path"]) != current["sha256"]
            or any(
                d["decision"] == "rejected" and d["render_id"] == current["render_id"]
                for d in document.get("decisions", [])
            )
        ):
            return False
        try:
            return self.composer.build(video).fingerprint == record.fingerprint
        except CommandError as error:
            if error.code == TOOL_MISSING:
                raise
            return False

    def failed(self, video: VideoSheet, document: Mapping[str, Any]) -> bool:
        """`render` to `production`: the last quality control of the video failed."""
        record = self.records.quality(video.folder.rstrip("/"))
        return (
            record is not None
            and (record.project_id, record.video_id) == (video.project_id, video.video_id)
            and not record.passed
        )

    def _prepare(self, order: Order, preview: bool) -> tuple[VideoSheet, Built, Profile]:
        """Everything that can refuse a render before drawing; writes nothing."""
        video = self.composer.locate(order.project_id, order.video_id)
        states = PREVIEW_STATES if preview else FINAL_STATES
        if video.status not in states:
            raise CommandError(
                INVALID_TRANSITION,
                f"Un vídeo en {video.status} no admite este render.",
                "El render final se pide en `production`, `render` o `approved`; desde "
                "`review` o `rejected`, vuelve antes a `production`.",
                details={"from": video.status, "allowed": list(states)},
            )
        profile = profile_for(
            f"{video.project_folder.rstrip('/')}/project.yaml", video.output_profile, video.aspect
        )
        built = self.composer.build(video)
        if not preview and not self.reviewed(video):
            raise CommandError(
                EVIDENCE_MISSING,
                "Falta la hoja de fotogramas revisada de esta composición para renderizar.",
                f"Genera la hoja con `mcc video frames {order.video_id} --project "
                f"{order.project_id}`, mírala y anótalo con `--reviewed-by` y `--sheet`.",
                details={"evidence": "reviewed_frames"},
            )
        return video, built, profile

    def _plan(self, order: Order, video: VideoSheet, built: Built, preview: bool) -> CommandResult:
        creates = ["renders/vNNN.mp4", "renders/vNNN.json"]
        if not preview:
            creates.append(f"qa/{QUALITY_FILE}")
        data: dict[str, Any] = {
            "changed": False,
            "video_id": order.video_id,
            "kind": "preview" if preview else "final",
            "fingerprint": built.fingerprint,
            "status": video.status,
            "plan": {"creates": creates, "from": video.status},
        }
        if not preview:
            data["plan"]["to"] = VideoStatus.REVIEW.value
        text = "Se renderizaría: no se ha escrito ni renderizado nada."
        return CommandResult(data=data, text=text, warnings=built.warnings)

    def _measure(
        self, folder: Path, output: Path, fps: int, preview: bool
    ) -> tuple[Path, Measures, dict[str, Any], str]:
        """The file to keep, with its sound corrected if it is a final one, its measures and
        its SHA-256, taken before measuring: only that file is registered."""
        media = self.media()
        sound: dict[str, Any] = {}
        try:
            found = media.probe(str(output))
            # With no picture there is nothing to master: the control says what is missing.
            if not preview and found.video is not None and found.audio is not None:
                final = folder / "final.mp4"
                mastered = media.master(str(output), str(final))
                output = final
                sound = {"gain_db": mastered.gain_db, "ceiling_db": mastered.ceiling_db}
            mark = self.records.file_sha256(output)
            found = media.probe(str(output))
            loudness = None if found.audio is None else media.loudness(str(output))
        except VideoUnreadable as error:
            raise CommandError(
                RENDER_FAILED,
                f"No se puede medir lo renderizado: {error}.",
                "Repite la orden; si sigue, comprueba `mcc doctor --profile studio`.",
            ) from error
        if self.records.file_sha256(output) != mark:
            raise CommandError(
                RENDER_CHANGED,
                "Lo renderizado ha cambiado mientras se medía: se descarta.",
                "Repite la orden.",
            )
        picture, audio = found.video, found.audio
        rate = None if picture is None else picture.average_rate
        return (
            output,
            Measures(
                bytes=found.size_bytes,
                video_streams=found.video_streams,
                audio_streams=found.audio_streams,
                video_codec=None if picture is None else picture.codec,
                video_profile=None if picture is None else picture.profile,
                pix_fmt=None if picture is None else picture.pix_fmt,
                width=None if picture is None else picture.width,
                height=None if picture is None else picture.height,
                nominal_rate=None if picture is None else picture.nominal_rate,
                average_rate=rate,
                frames=None if picture is None else picture.frames,
                duration_s=None if picture is None else round(picture.frames / fps, 3),
                container_duration_s=found.container_duration_s,
                video_duration_s=found.video_duration_s,
                audio_duration_s=found.audio_duration_s,
                audio_codec=None if audio is None else audio.codec,
                channels=None if audio is None else audio.channels,
                sample_rate=None if audio is None else audio.sample_rate,
                integrated_lufs=None if loudness is None else loudness.integrated_lufs,
                true_peak_dbtp=None if loudness is None else loudness.true_peak_db,
            ),
            sound,
            mark,
        )

    def _unchanged(self, order: Order, built: Built) -> None:
        """E04-REQ-10.7: what was drawn is still what the video says."""
        try:
            now = self.composer.build(self.composer.locate(order.project_id, order.video_id))
        except CommandError:
            now = None
        if now is None or now.fingerprint != built.fingerprint:
            raise CommandError(
                REVISION_CONFLICT,
                "La composición ha cambiado mientras se renderizaba: se descarta el resultado.",
                "Mira la hoja de la composición nueva y repite el render.",
                details={"fingerprint": built.fingerprint},
            )

    def _control(
        self,
        order: Order,
        video: VideoSheet,
        built: Built,
        profile: Profile,
        work: WorkFolder,
        folder: Path,
        output: Path,
        measures: Measures,
        mark: str,
    ) -> None:
        failures = judge(measures, profile, built.timings.duration_s, built.fps)
        record = QualityRecord(
            order.project_id,
            order.video_id,
            self.now(),
            built.fingerprint,
            profile.name,
            mark,
            measures,
            failures,
        )
        self.records.write_quality(video.folder.rstrip("/"), record)
        if not failures:
            return
        kept = work.keep(folder, output)
        now = self.composer.locate(order.project_id, order.video_id)
        if now.status == VideoStatus.RENDER:
            self.videos.move(order, VideoStatus.PRODUCTION)
        listed = "; ".join(f"{f.code}: {f.message}" for f in failures)
        raise CommandError(
            QUALITY_FAILED,
            f"El render no pasa el control de calidad: {listed}.",
            "Corrige la causa y repite `mcc video render`.",
            details={
                "failures": [asdict(failure) for failure in failures],
                "measures": asdict(measures),
                "path": kept,
                "profile": profile.name,
                "expected_frames": expected_frames(built.timings.duration_s, built.fps),
            },
        )

    def _keep(
        self,
        order: Order,
        built: Built,
        profile: Profile,
        output: Path,
        sha256: str,
        measures: Measures,
        preview: bool,
        tools: Mapping[str, str],
        settings: Mapping[str, Any],
    ) -> CommandResult:
        kind = "preview" if preview else "final"
        created_at = self.now()

        def provenance(render_id: str, version: int, mark: str) -> bytes:
            return self.records.provenance_bytes(
                Provenance(
                    order.project_id,
                    order.video_id,
                    render_id,
                    version,
                    kind,
                    created_at,
                    built.fingerprint,
                    built.engine,
                    built.pieces,
                    built.aspect,
                    built.fps,
                    built.inputs,
                    tools,
                    settings,
                    measures,
                    None if preview else profile.name,
                    mark,
                )
            )

        duration = measures.duration_s or 0.0
        stored = self.videos.store(
            order,
            NewRender(str(output), kind, duration, sha256, provenance),
            PREVIEW_STATES if preview else FINAL_STATES[1:],
        )
        entry = stored.data["render"]
        if not preview and stored.data["video"]["status"] == VideoStatus.RENDER:
            self.videos.move(order, VideoStatus.REVIEW)
        video = self.composer.locate(order.project_id, order.video_id)
        data: dict[str, Any] = {
            "changed": True,
            "video_id": order.video_id,
            "kind": kind,
            "fingerprint": built.fingerprint,
            "render": entry,
            "path": f"{video.folder.rstrip('/')}/{entry['path']}",
            "provenance": record_name(entry["path"]),
            "status": video.status,
            "measures": asdict(measures),
            "quality": None if preview else {"profile": profile.name, "passed": True},
        }
        text = f"Render {kind} guardado en {data['path']}: el vídeo está en {video.status}."
        return CommandResult(data=data, text=text, warnings=(*built.warnings, *stored.warnings))


def _progress(percent: int) -> None:
    _log.info("render", extra={"progress": ("render", percent)})
