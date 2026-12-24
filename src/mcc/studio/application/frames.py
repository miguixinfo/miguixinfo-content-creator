"""`mcc video frames`: the sheet of a composition, the note that it was looked at, and the
proof that `production` to `render` asks for (E04-REQ-08 and 09).

A long script takes several sheets, each with a contiguous range of its seconds. A sheet and
a note are bound to the fingerprint of the composition and to the bytes of every sheet. The
fingerprint is worked out again every time it is asked for. Known limit: who writes `qa/` by
hand can make up a note, as with an approval (story 2.7).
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
    MAX_PAGES,
    NOTE_FILE,
    QA,
    SHEET_NAME,
    Failure,
    Observation,
    Reviewed,
    Reviewer,
    ReviewNote,
    SheetRecord,
    covers,
    frame_seconds,
    happened,
    judge,
    pages,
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

    def next_names(self, folder: str, count: int) -> tuple[str, ...]: ...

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
        ranges = pages(seconds, MAX_FRAMES)
        if dry_run:
            names = self.qa.next_names(folder, len(ranges))
            data["plan"] = {
                "creates": [
                    f"{QA}/{file}"
                    for name in names
                    for file in (name, f"{name.removesuffix('.jpg')}.json")
                ]
            }
            listed = ", ".join(f"{QA}/{name}" for name in names)
            text = f"Se crearía {listed} con {len(seconds)} fotogramas."
            return CommandResult(data=data, text=text, warnings=built.warnings)
        # Before drawing: an archived project takes no sheet.
        self.writable(project_id, video_id)
        width, height, _ = SIZES[built.aspect]
        sampler = self.sampler(project_id)
        samples: list[Sample] = []
        # Each failure once: what happens while loading happens for every sheet.
        failures: dict[Failure, None] = {}
        for part in ranges:
            sample = sampler.sample(built.files, part, width, height, FONT_FAMILY)
            failures |= dict.fromkeys(judge(sample.observation, width, height))
            samples.append(sample)
        if failures:
            raise _failed(tuple(failures))
        sheets: list[dict[str, Any]] = []
        with self.turn(project_id, video_id):
            for part, sample in zip(ranges, samples, strict=True):
                record = SheetRecord(
                    project_id, video_id, built.fingerprint, sha256(sample.sheet), part
                )
                name = self.qa.add(folder, sample.sheet, record)
                sheets.append(
                    {
                        "sheet": f"{QA}/{name}",
                        "path": f"{folder}/{QA}/{name}",
                        "sheet_sha256": record.sheet_sha256,
                        "width": sample.size[0],
                        "height": sample.size[1],
                        "seconds": list(part),
                    }
                )
        # The first sheet is also said at the top: most videos have no other.
        data |= {key: value for key, value in sheets[0].items() if key != "seconds"}
        data |= {"changed": True, "sheets": sheets}
        paths = ", ".join(page["path"] for page in sheets)
        options = " ".join(f"--sheet {page['sheet']}" for page in sheets)
        text = (
            f"{len(seconds)} fotogramas en {len(sheets)} hoja(s): {paths}\n"
            f"Mira todas y anótalo con `mcc video frames {video_id} --project {project_id} "
            f"--reviewed-by <quién> {options}`."
        )
        return CommandResult(data=data, text=text, warnings=built.warnings)

    def review(
        self,
        project_id: str,
        video_id: str,
        sheets: Sequence[str],
        reviewed_by: Reviewer,
        *,
        dry_run: bool,
    ) -> CommandResult:
        video = self.composer.locate(project_id, video_id)
        folder = video.folder.rstrip("/")
        names = sorted({_sheet_name(folder, sheet) for sheet in sheets}, key=_number)
        records = [self._record_of(video, name) for name in names]
        built = self.composer.build(video)
        for name, record in zip(names, records, strict=True):
            if record.fingerprint != built.fingerprint:
                raise CommandError(
                    SHEET_STALE,
                    "La composición ha cambiado después de la hoja: no se anota la revisión.",
                    "Genera otra hoja con `mcc video frames`, mírala y anota esa.",
                    details={"sheet": f"{QA}/{name}", "fingerprint": built.fingerprint},
                )
        if not covers(_all_seconds(records), _phrase_seconds(built)):
            raise CommandError(
                SHEET_INCOMPLETE,
                "No hay un fotograma de cada frase en lo mirado: no basta para revisar.",
                "Genera las hojas sin `--at`, míralas y anótalas con un `--sheet` por cada una.",
                details={"sheets": [f"{QA}/{name}" for name in names]},
            )
        note = ReviewNote(
            project_id,
            video_id,
            reviewed_by,
            self.now(),
            built.fingerprint,
            tuple(
                Reviewed(f"{QA}/{name}", record.sheet_sha256)
                for name, record in zip(names, records, strict=True)
            ),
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
                text = f"Revisión de {', '.join(s.sheet for s in note.sheets)} anotada."
        return CommandResult(data=data, text=text, warnings=built.warnings)

    def reviewed(self, video: VideoSheet) -> bool:
        """Whether a note holds for the composition of the video as it is now. Anything that
        cannot be read or does not match means no; only a missing tool is said as such."""
        folder = video.folder.rstrip("/")
        try:
            note = self.qa.note(folder)
            if (
                note is None
                or (note.project_id, note.video_id) != (video.project_id, video.video_id)
                or not happened(note.reviewed_at, self.now())
            ):
                return False
            records = [
                self._record_of(video, _sheet_name(folder, seen.sheet)) for seen in note.sheets
            ]
            built = self.composer.build(video)
        except CommandError as error:
            if error.code == TOOL_MISSING:
                raise
            return False
        return (
            note.fingerprint == built.fingerprint
            and all(
                record.fingerprint == built.fingerprint and record.sheet_sha256 == seen.sheet_sha256
                for seen, record in zip(note.sheets, records, strict=True)
            )
            and covers(_all_seconds(records), _phrase_seconds(built))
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
            note = self.qa.note(folder)
        except CommandError:
            # A note that cannot be understood counts for nothing and is written again.
            return None
        return note if note is not None and happened(note.reviewed_at, self.now()) else None


def _same(earlier: ReviewNote, note: ReviewNote) -> bool:
    return asdict(earlier) | {"reviewed_at": ""} == asdict(note) | {"reviewed_at": ""}


def _phrase_seconds(built: Built) -> tuple[float, ...]:
    return frame_seconds((p.start_s, p.end_s) for p in built.timings.phrases)


def _all_seconds(records: Sequence[SheetRecord]) -> tuple[float, ...]:
    return tuple(second for record in records for second in record.seconds)


def _number(name: str) -> int:
    found = SHEET_NAME.fullmatch(name)
    return int(found[1]) if found else 0


def _seconds(at: Sequence[float], built: Built) -> tuple[float, ...]:
    end = built.timings.duration_s
    if not all(math.isfinite(second) and 0 <= second <= end for second in at):
        raise _usage(f"`--at` va de 0 a {end} segundos.")
    seconds = tuple(sorted({round(s, 3) for s in at})) if at else _phrase_seconds(built)
    most = MAX_FRAMES * MAX_PAGES
    if len(seconds) > most:
        raise _usage(f"Las hojas de un vídeo suman como mucho {most} fotogramas.")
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
