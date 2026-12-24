"""`mcc video frames`: the sheet of a composition, the note that it was looked at, and the
proof that `production` to `render` asks for (E04-REQ-08 and 09).

A sheet and a note are bound to the fingerprint of the composition and to the bytes of the
sheet. The fingerprint is worked out again every time it is asked for. Known limit: who
writes `qa/` by hand can make up a note, as with an approval (story 2.7).
"""

import math
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from mcc.shared.api import (
    FRAMES_FAILED,
    SHEET_CHANGED,
    SHEET_INCOMPLETE,
    SHEET_NOT_FOUND,
    SHEET_STALE,
    TOOL_MISSING,
    USAGE_ERROR,
    CommandError,
    CommandResult,
)
from mcc.studio.application.compose import Built, Composer
from mcc.studio.domain.composition import SIZES, sha256
from mcc.studio.domain.frames import (
    FONT_FAMILY,
    MAX_FRAMES,
    NOTE_FILE,
    QA,
    SHEET_NAME,
    Failure,
    Observation,
    Reviewer,
    ReviewNote,
    SheetRecord,
    covers,
    frame_seconds,
    judge,
)
from mcc.workspace.api import VideoSheet


@dataclass(frozen=True)
class Sample:
    observation: Observation
    # The JPEG of the sheet and its size.
    sheet: bytes
    size: tuple[int, int]


class FrameSampler(Protocol):
    def sample(
        self,
        files: Mapping[str, bytes],
        seconds: Sequence[float],
        width: int,
        height: int,
        family: str,
    ) -> Sample:
        """Draws those seconds of the composition with the network blocked."""
        ...


class QaFolder(Protocol):
    """`qa/` of the folder of a video. Nothing is read or written through a link."""

    def sheet(self, folder: str, name: str) -> bytes | None: ...

    def record(self, folder: str, name: str) -> SheetRecord | None:
        """The record beside that sheet; `SHEET_CHANGED` if it cannot be understood."""
        ...

    def note(self, folder: str) -> ReviewNote | None: ...

    def next_name(self, folder: str) -> str: ...

    def add(self, folder: str, sheet: bytes, record: SheetRecord) -> str:
        """A new sheet with its record; earlier ones are never touched. Returns its name."""
        ...

    def write_note(self, folder: str, note: ReviewNote) -> dict[str, Any]: ...

    def note_document(self, note: ReviewNote) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Frames:
    composer: Composer
    # By project.
    sampler: Callable[[str], FrameSampler]
    qa: QaFolder
    # The folder of the video, refused if the project takes no writing.
    writable: Callable[[str, str], str]
    # One sheet at a time for each video.
    turn: Callable[[str, str], AbstractContextManager[None]]
    now: Callable[[], str]

    def sheet(
        self, project_id: str, video_id: str, at: Sequence[float], *, dry_run: bool
    ) -> CommandResult:
        video = self.composer.locate(project_id, video_id)
        built = self.composer.build(video)
        seconds = _seconds(at, built)
        folder = video.folder.rstrip("/")
        data: dict[str, Any] = {
            "changed": False,
            "video_id": video_id,
            "fingerprint": built.fingerprint,
            "seconds": list(seconds),
        }
        if dry_run:
            name = self.qa.next_name(folder)
            data["plan"] = {"creates": [f"{QA}/{name}", f"{QA}/{name.removesuffix('.jpg')}.json"]}
            text = f"Se crearía {QA}/{name} con {len(seconds)} fotogramas."
            return CommandResult(data=data, text=text, warnings=built.warnings)
        # Before drawing: an archived project takes no sheet.
        self.writable(project_id, video_id)
        width, height, _ = SIZES[built.aspect]
        sample = self.sampler(project_id).sample(built.files, seconds, width, height, FONT_FAMILY)
        failures = judge(sample.observation, width, height)
        if failures:
            raise _failed(failures)
        record = SheetRecord(project_id, video_id, built.fingerprint, sha256(sample.sheet), seconds)
        with self.turn(project_id, video_id):
            name = self.qa.add(folder, sample.sheet, record)
        data |= {
            "changed": True,
            "sheet": f"{QA}/{name}",
            "path": f"{folder}/{QA}/{name}",
            "sheet_sha256": record.sheet_sha256,
            "width": sample.size[0],
            "height": sample.size[1],
        }
        text = (
            f"Hoja con {len(seconds)} fotogramas en {data['path']}\n"
            f"Mírala y anótalo con `mcc video frames {video_id} --project {project_id} "
            f"--reviewed-by <quién> --sheet {QA}/{name}`."
        )
        return CommandResult(data=data, text=text, warnings=built.warnings)

    def review(
        self,
        project_id: str,
        video_id: str,
        sheet: str,
        reviewed_by: Reviewer,
        *,
        dry_run: bool,
    ) -> CommandResult:
        video = self.composer.locate(project_id, video_id)
        folder = video.folder.rstrip("/")
        name = _sheet_name(folder, sheet)
        record = self._record_of(video, name)
        built = self.composer.build(video)
        if record.fingerprint != built.fingerprint:
            raise CommandError(
                SHEET_STALE,
                "La composición ha cambiado después de la hoja: no se anota la revisión.",
                "Genera otra hoja con `mcc video frames`, mírala y anota esa.",
                details={"sheet": f"{QA}/{name}", "fingerprint": built.fingerprint},
            )
        if not covers(record.seconds, _phrase_seconds(built)):
            raise CommandError(
                SHEET_INCOMPLETE,
                "La hoja no tiene un fotograma de cada frase: no basta para revisar.",
                "Genera una hoja sin `--at`, mírala y anota esa.",
                details={"sheet": f"{QA}/{name}"},
            )
        note = ReviewNote(
            project_id,
            video_id,
            reviewed_by,
            self.now(),
            built.fingerprint,
            f"{QA}/{name}",
            record.sheet_sha256,
        )
        data: dict[str, Any] = {"changed": False, "video_id": video_id}
        if dry_run:
            data["plan"] = {"creates": [f"{QA}/{NOTE_FILE}"]}
            text = "La revisión se anotaría: no se ha escrito nada."
            return CommandResult(data=data, text=text, warnings=built.warnings)
        self.writable(project_id, video_id)
        with self.turn(project_id, video_id):
            earlier = self._note(folder)
            if earlier is not None and _same(earlier, note):
                data["review"] = self.qa.note_document(earlier)
                text = "La revisión ya estaba anotada."
            else:
                data["review"] = self.qa.write_note(folder, note)
                data["changed"] = True
                text = f"Revisión de {QA}/{name} anotada."
        return CommandResult(data=data, text=text, warnings=built.warnings)

    def reviewed(self, video: VideoSheet) -> bool:
        """Whether a note holds for the composition of the video as it is now. Anything that
        cannot be read or does not match means no; only a missing tool is said as such."""
        folder = video.folder.rstrip("/")
        try:
            note = self.qa.note(folder)
            if note is None or (note.project_id, note.video_id) != (
                video.project_id,
                video.video_id,
            ):
                return False
            name = _sheet_name(folder, note.sheet)
            record = self._record_of(video, name)
            built = self.composer.build(video)
        except CommandError as error:
            if error.code == TOOL_MISSING:
                raise
            return False
        return (
            note.fingerprint == record.fingerprint == built.fingerprint
            and note.sheet_sha256 == record.sheet_sha256
            and covers(record.seconds, _phrase_seconds(built))
        )

    def _record_of(self, video: VideoSheet, name: str) -> SheetRecord:
        """The record of a sheet of this video, whose bytes are still those."""
        folder = video.folder.rstrip("/")
        content = self.qa.sheet(folder, name)
        record = None if content is None else self.qa.record(folder, name)
        if content is None or record is None:
            raise _no_sheet()
        if (record.project_id, record.video_id) != (video.project_id, video.video_id) or (
            record.sheet_sha256 != sha256(content)
        ):
            raise CommandError(
                SHEET_CHANGED,
                f"«{QA}/{name}» no es la hoja que se generó para este vídeo.",
                "Genera otra hoja con `mcc video frames` y mira esa.",
                details={"sheet": f"{QA}/{name}"},
            )
        return record

    def _note(self, folder: str) -> ReviewNote | None:
        try:
            return self.qa.note(folder)
        except CommandError:
            # A note that cannot be understood counts for nothing and is written again.
            return None


def _same(earlier: ReviewNote, note: ReviewNote) -> bool:
    return asdict(earlier) | {"reviewed_at": ""} == asdict(note) | {"reviewed_at": ""}


def _phrase_seconds(built: Built) -> tuple[float, ...]:
    return frame_seconds((p.start_s, p.end_s) for p in built.timings.phrases)


def _seconds(at: Sequence[float], built: Built) -> tuple[float, ...]:
    end = built.timings.duration_s
    if not all(math.isfinite(second) and 0 <= second <= end for second in at):
        raise _usage(f"`--at` va de 0 a {end} segundos.")
    seconds = tuple(sorted({round(s, 3) for s in at})) if at else _phrase_seconds(built)
    if len(seconds) > MAX_FRAMES:
        raise _usage(f"Una hoja tiene como mucho {MAX_FRAMES} fotogramas: elige con `--at`.")
    return seconds


def _sheet_name(folder: str, sheet: str) -> str:
    """`qa/sheet-vNNN.jpg`, or the full path of one of this video."""
    name = sheet.removeprefix(f"{folder}/").removeprefix(f"{QA}/")
    if sheet in (f"{folder}/{QA}/{name}", f"{QA}/{name}") and SHEET_NAME.fullmatch(name):
        return name
    raise _no_sheet()


def _no_sheet() -> CommandError:
    # What was typed is not repeated: it could be anything.
    return CommandError(
        SHEET_NOT_FOUND,
        "Este vídeo no tiene esa hoja de fotogramas.",
        f"Indica la que devolvió `mcc video frames`, como `{QA}/sheet-v001.jpg`.",
    )


def _failed(failures: Sequence[Failure]) -> CommandError:
    listed = "; ".join(
        f"{f.code} {'al cargar' if f.second is None else f'en {f.second} s'}: {f.message}"
        for f in failures[:10]
    )
    more = f" y {len(failures) - 10} más" if len(failures) > 10 else ""
    return CommandError(
        FRAMES_FAILED,
        f"La composición falla: {listed}{more}.",
        "Corrige las escenas o la tipografía y vuelve a generar la hoja.",
        details={"failures": [asdict(failure) for failure in failures]},
    )


def _usage(reason: str) -> CommandError:
    return CommandError(
        USAGE_ERROR, "Uso incorrecto de la orden.", reason, details={"reason": reason}
    )
