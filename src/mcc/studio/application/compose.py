"""`mcc video compose`: join script, voice, pieces and scenes into one composition.

It reads the folder of one video of one project, the typeface of that project and `studio/`,
and writes only in the work folder (INV-13). Nothing of the video is changed.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from mcc.shared.api import CommandResult, WarningInfo
from mcc.studio.domain.composition import (
    AUDIO,
    FONT,
    GSAP,
    INDEX,
    PROJECT_FONT,
    SCENES_FILE,
    SIZES,
    Cue,
    check_code,
    fingerprint,
    invalid,
    page,
    sha256,
)
from mcc.studio.domain.declaration import check_declaration
from mcc.voice.api import (
    REVIEW_NAME,
    SCRIPT_FILE,
    TAIL_S,
    TIMINGS_NAME,
    ScriptSheet,
    Timings,
    audio_name,
    phrase_texts,
    script_sheet,
    voice_review,
    voice_timings,
)
from mcc.workspace.api import VideoSheet

_JSON_LIMIT = 4 * 1024 * 1024
_CODE_LIMIT = 1024 * 1024
_FONT_LIMIT = 5 * 1024 * 1024
_AUDIO_LIMIT = 200 * 1024 * 1024
# Rounding of the duration to hundredths.
_SAME_LENGTH_S = 0.02


@dataclass(frozen=True)
class Source:
    """The bytes of a file and where they were read from."""

    path: str
    content: bytes


@dataclass(frozen=True)
class Built:
    """A composition in memory: its files, its fingerprint and what it was made from."""

    engine: str
    pieces: tuple[str, ...]
    aspect: str
    fps: int
    timings: Timings
    files: Mapping[str, bytes]
    inputs: Mapping[str, str]
    fingerprint: str
    warnings: tuple[WarningInfo, ...]


@dataclass(frozen=True)
class Voice:
    timings: Timings
    # The bytes of `timings.json` and of the take.
    written: bytes
    audio: bytes
    warnings: tuple[WarningInfo, ...]


class Inputs(Protocol):
    def read(self, folder: str, name: str, limit: int) -> bytes | None:
        """A plain file under that folder, through no link; None if it is not there."""
        ...

    def wav_seconds(self, path: str, content: bytes) -> float:
        """How long a take lasts."""
        ...


class Studio(Protocol):
    """`studio/` of the repository."""

    def engines(self) -> Sequence[str]: ...

    def pieces(self) -> Sequence[str]: ...

    def incompatible(self) -> Sequence[Sequence[str]]:
        """The groups of pieces that cannot go in one composition."""
        ...

    def engine(self, version: str) -> Source: ...

    def template(self, version: str) -> Source: ...

    def piece(self, name: str) -> Source: ...

    def package(self) -> Source: ...

    def lockfile(self) -> Source: ...

    def gsap(self) -> Source:
        """From `studio/node_modules`; `TOOL_MISSING` if it is not installed."""
        ...

    def font(self) -> Source:
        """The default typeface, from `studio/node_modules`."""
        ...


class Compositions(Protocol):
    """The composition folders, in the work folder of this machine."""

    def path(self, project_id: str, video_id: str, fingerprint: str) -> str: ...

    def write(
        self, project_id: str, video_id: str, fingerprint: str, files: Mapping[str, bytes]
    ) -> bool:
        """All of them or none; False if the folder already held exactly those."""
        ...


@dataclass(frozen=True)
class Composer:
    locate: Callable[[str, str], VideoSheet]
    inputs: Inputs
    studio: Studio
    compositions: Callable[[str], Compositions]

    def build(self, sheet: VideoSheet) -> Built:
        """Reads everything the composition is made of; writes nothing."""
        folder = sheet.folder.rstrip("/")
        script_bytes = self._required(folder, SCRIPT_FILE, _JSON_LIMIT, "Escribe el guion.")
        script = self._script(f"{folder}/{SCRIPT_FILE}", script_bytes, sheet)
        scenes = self._required(folder, SCENES_FILE, _CODE_LIMIT, "Escribe las escenas.")
        check_code(f"{folder}/{SCENES_FILE}", scenes)
        voice = self._voice(folder, script)
        timings, audio = voice.timings, voice.audio

        font = self._font(sheet)
        gsap = self.studio.gsap()
        engine = self.studio.engine(script.engine)
        template = self.studio.template(script.engine)
        pieces = [self.studio.piece(name) for name in script.pieces]
        for piece in pieces:
            check_code(piece.path, piece.content)
        index = page(
            template.content,
            aspect=script.aspect,
            duration_s=timings.duration_s,
            cues=[
                Cue(p.start_s, p.end_s, p.text, p.paragraph, p.word_offsets_s)
                for p in timings.phrases
            ],
            engine=engine.content,
            pieces=[piece.content for piece in pieces],
            scenes=scenes,
        )
        files = {INDEX: index, AUDIO: audio, FONT: font.content, GSAP: gsap.content}
        used = {
            SCRIPT_FILE: script_bytes,
            SCENES_FILE: scenes,
            f"voice/{TIMINGS_NAME}": voice.written,
            f"studio/engine/{script.engine}/motor.js": engine.content,
            f"studio/templates/{script.engine}.html": template.content,
            "studio/package.json": self.studio.package().content,
            "studio/package-lock.json": self.studio.lockfile().content,
            **{
                f"studio/pieces/{name}.js": piece.content
                for name, piece in zip(script.pieces, pieces, strict=True)
            },
            **files,
        }
        inputs = {name: sha256(content) for name, content in used.items()}
        return Built(
            engine=script.engine,
            pieces=tuple(script.pieces),
            aspect=script.aspect,
            fps=script.fps,
            timings=timings,
            files=files,
            inputs=inputs,
            fingerprint=fingerprint(
                script.engine, script.pieces, script.aspect, script.fps, inputs
            ),
            warnings=voice.warnings,
        )

    def compose(self, project_id: str, video_id: str, *, dry_run: bool) -> CommandResult:
        built = self.build(self.locate(project_id, video_id))
        mark, files, inputs = built.fingerprint, built.files, built.inputs
        store = self.compositions(project_id)
        path = store.path(project_id, video_id, mark)
        changed = False if dry_run else store.write(project_id, video_id, mark, files)
        width, height, _ = SIZES[built.aspect]
        data: dict[str, Any] = {
            "changed": changed,
            "video_id": video_id,
            "engine": built.engine,
            "pieces": list(built.pieces),
            "aspect": built.aspect,
            "width": width,
            "height": height,
            "fps": built.fps,
            "duration_s": built.timings.duration_s,
            "fingerprint": mark,
            "path": path,
            "inputs": [{"path": name, "sha256": inputs[name]} for name in sorted(inputs)],
        }
        if dry_run:
            data["plan"] = {"creates": [f"{path}/{name}" for name in sorted(files)]}
        return CommandResult(
            data=data,
            warnings=built.warnings,
            text=f"Composición {'prevista' if dry_run else 'montada'} en {path}\nHuella: {mark}",
        )

    def _required(self, folder: str, name: str, limit: int, hint: str) -> bytes:
        content = self.inputs.read(folder, name, limit)
        if content is None:
            raise invalid(f"{folder}/{name}", "no existe", hint)
        return content

    def _script(self, path: str, content: bytes, sheet: VideoSheet) -> ScriptSheet:
        # The engine and the pieces come first, so that the answer lists those there are.
        try:
            declared = json.loads(content)
        except (ValueError, RecursionError):
            declared = None
        if isinstance(declared, dict):
            check_declaration(
                path,
                declared.get("engine", "v1"),
                declared.get("pieces"),
                self.studio.engines(),
                self.studio.pieces(),
                self.studio.incompatible(),
            )
        script = script_sheet(path, content)
        if script.aspect != sheet.aspect:
            raise invalid(
                path,
                f"dice {script.aspect} y el vídeo es {sheet.aspect}",
                "Pon en `aspect` del guion el formato de `video.json`.",
                field="/aspect",
            )
        return script

    def _voice(self, folder: str, script: ScriptSheet) -> Voice:
        """The times and the audio of the take that counts, checked against the script."""
        hint = "Genera la voz con `mcc voice take --execute`."
        base = f"{folder}/voice"
        reviewed = self.inputs.read(folder, f"voice/{REVIEW_NAME}", _JSON_LIMIT)
        review = None if reviewed is None else voice_review(f"{base}/{REVIEW_NAME}", reviewed)
        written = self._required(folder, f"voice/{TIMINGS_NAME}", _JSON_LIMIT, hint)
        timings = voice_timings(f"{base}/{TIMINGS_NAME}", written)
        said = [(phrase.text, phrase.paragraph) for phrase in timings.phrases]
        if said != list(phrase_texts(script.paragraphs, script.single_take)) or any(
            phrase.index != number or len(phrase.word_offsets_s) != len(phrase.text.split(" "))
            for number, phrase in enumerate(timings.phrases)
        ):
            raise invalid(
                f"{base}/{TIMINGS_NAME}",
                "no corresponde al texto actual del guion",
                "Rehaz la voz con `mcc voice take --execute`; lo que no ha cambiado está en "
                "la caché.",
            )
        name = audio_name(1 if review is None else review.take)
        audio = self._required(folder, f"voice/{name}", _AUDIO_LIMIT, hint)
        seconds = self.inputs.wav_seconds(f"{base}/{name}", audio)
        if abs(seconds + TAIL_S - timings.duration_s) > _SAME_LENGTH_S:
            raise invalid(f"{base}/{name}", "no es el audio de esos tiempos", hint)
        warnings: tuple[WarningInfo, ...] = ()
        if review is not None and review.verdict != "clean":
            warnings = (
                WarningInfo("TAKE_NOT_CLEAN", "La toma montada no ha pasado la revisión de voz."),
            )
        return Voice(timings, written, audio, warnings)

    def _font(self, sheet: VideoSheet) -> Source:
        own = self.inputs.read(sheet.project_folder, PROJECT_FONT, _FONT_LIMIT)
        if own is None:
            return self.studio.font()
        return Source(f"{sheet.project_folder.rstrip('/')}/{PROJECT_FONT}", own)
