"""`mcc migrate studio`: bring the old studio into one project (E04-REQ-01).

The source is only read, and all of it before the first write to the store. Nothing of the
store is written over: the same content is left alone and another one is a conflict. No
video changes: a script without one gets a new video in `idea`.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import PurePosixPath
from typing import Any, Protocol

from mcc.migration.application.source import LegacySource, Unreadable
from mcc.migration.domain import studio
from mcc.shared.api import (
    LEGACY_SOURCE_INVALID,
    SOURCE_OVERLAPS_STORE,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
    looks_secret_strict,
)
from mcc.workspace.adoption_api import AddedFile, AdoptedVideo, StoredVideo, VideoSeed

RECORD_EXCLUDED = "RECORD_EXCLUDED"
IMPORT_CONFLICT = "IMPORT_CONFLICT"
IMPORT_INCOMPLETE = "IMPORT_INCOMPLETE"
SCRIPT_NEEDS_ATTENTION = "SCRIPT_NEEDS_ATTENTION"
FIELD_DROPPED = "FIELD_DROPPED"

COPIED = "copied"
IDENTICAL = "identical"
EXCLUDED = "excluded"
CONFLICT = "conflict"

# Where a video imported from the old cards says it comes from.
_CARDS = "cerebro/videos/"
# The most that is read of each kind of file.
_SCRIPT_BYTES = 256 * 1024
_CODE_BYTES = 1024 * 1024
_FONT_BYTES = 5 * 1024 * 1024
_VOICE_BYTES = 32 * 1024 * 1024
# What is left out and is expected to be: no warning says it.
_EXPECTED = frozenset(
    {
        "notes",
        "from_npm",
        "replaced",
        "before_engine",
        "replaced_by_mcc",
        "in_repository",
        "built_from_body",
    }
)


class Store(Protocol):
    def write_roots(self) -> tuple[str, tuple[str, ...]]: ...

    def videos(self, project_id: str, writes: bool) -> tuple[StoredVideo, ...]:
        """`PROJECT_NOT_FOUND` if there is no such project."""
        ...

    def video(self, seed: VideoSeed, request_id: str, dry_run: bool) -> AdoptedVideo: ...

    def file(self, project_id: str, path: str, content: bytes, dry_run: bool) -> AddedFile: ...


class Contracts(Protocol):
    """What the rest of `mcc` says of what is brought in."""

    def script_problems(self, path: str, content: bytes) -> list[dict[str, str]]:
        """Why `mcc script validate` would refuse it; empty if it would not."""
        ...

    def voice_problem(self, content: bytes) -> tuple[str | None, str]:
        """Why a stored voice is not whole, or None, and the text it is of."""
        ...

    def studio_file(self, path: str) -> bytes | None:
        """A file of `studio/` of the repository."""
        ...

    def repository(self) -> str | None:
        """The resolved folder of the repository."""
        ...


@dataclass
class _Script:
    name: str
    source: str
    converted: studio.Converted
    # The file of its scenes, and what it holds.
    scenes: tuple[str, bytes] | None = None
    pieces: tuple[str, ...] = ()
    content: bytes = b""
    problems: list[dict[str, str]] = field(default_factory=list)


@dataclass
class _Read:
    """The report, one entry per file, and what there is to write."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Where each goes inside the store, and its bytes.
    files: list[tuple[str, str, bytes]] = field(default_factory=list)
    scripts: list[_Script] = field(default_factory=list)

    def leave(self, path: str, reason: str, replaced_by: str | None = None) -> None:
        entry: dict[str, Any] = {
            "source": path,
            "outcome": EXCLUDED,
            "destination": None,
            "reason": reason,
        }
        if replaced_by is not None:
            entry["replaced_by"] = replaced_by
        self.entries[path] = entry


@dataclass(frozen=True)
class ImportStudio:
    open_source: Callable[[str, str], LegacySource]
    store: Store
    contracts: Contracts
    today: Callable[[], date]

    def run(self, folder: str, project_id: str, request_id: str, dry_run: bool) -> CommandResult:
        store_root, work = self.store.write_roots()
        source = self.open_source(folder, store_root)
        self._require_apart(source.root, store_root, work)
        # Before anything else is read: a project that is not there stops the order.
        videos = self.store.videos(project_id, not dry_run)
        if not source.is_dir(studio.VIDEOS):
            raise CommandError(
                LEGACY_SOURCE_INVALID,
                "La carpeta de `--from` no es un estudio antiguo: le falta «videos/».",
                "Indica la carpeta `estudio/`. No se ha escrito nada.",
                details={"path": studio.VIDEOS, "reason": "missing_folder"},
            )
        read = self._read(source)
        done = _Done(project_id, dry_run)
        for path, destination, content in read.files:
            self._add(done, read.entries[path], destination, content)
        self._videos(done, read, videos, request_id)
        return _report(source.root, done, read)

    def _require_apart(self, source: str, store: str, work: Sequence[str]) -> None:
        """What is read may not be, hold or sit in what an order writes, nor the repository."""
        at = PurePosixPath(source)
        others = [(store, "store"), *((folder, "work_folder") for folder in work)]
        if (repository := self.contracts.repository()) is not None:
            others.append((repository, "repository"))
        for folder, name in others:
            other = PurePosixPath(folder)
            if at.is_relative_to(other):
                raise _overlap(folder, f"source_inside_{name}")
            if other.is_relative_to(at):
                raise _overlap(folder, f"{name}_inside_source")

    # Reading.

    def _read(self, source: LegacySource) -> _Read:
        read = _Read()
        kinds: dict[str, studio.Kind] = {}
        for path in self._listed(source, read):
            name = path.rpartition("/")[2]
            kind = studio.kind_of(path)
            # A voice is named after its key, a long run of letters and digits.
            if kind.kind != studio.VOICE and looks_secret_strict(name):
                hidden = f"{path[: -len(name)]}#{len(read.entries)}"
                read.leave(hidden, "secret_like_name")
                continue
            kinds[path] = kind
        pieces: dict[str, str] = {}
        codes: dict[str, bytes] = {}
        for path, kind in kinds.items():
            if kind.kind == studio.LEFT:
                read.leave(path, kind.reason, kind.replaced_by)
            elif kind.kind == studio.MOTOR:
                self._in_repository(source, read, path, "engine/v1/motor.js", kind)
            elif kind.kind == studio.PIECE:
                content = self._in_repository(source, read, path, f"pieces/{kind.name}.js", kind)
                if content is not None:
                    codes[kind.name] = content
            elif kind.kind == studio.TYPEFACE:
                content = self._content(source, read, path, _FONT_BYTES)
                if content is not None:
                    self._take(read, path, "library/assets/f.woff2", content)
            elif kind.kind == studio.VOICE:
                self._voice(source, read, path, kind.name)
        for name in studio.PIECES.values():
            code = codes.get(name) or self.contracts.studio_file(f"pieces/{name}.js")
            if code is not None:
                codes[name] = code
                pieces[name] = code.decode("utf-8", "replace")
        self._scripts(source, read, kinds)
        self._scenes(source, read, kinds, pieces, codes)
        return read

    def _listed(self, source: LegacySource, read: _Read) -> list[str]:
        """The files of the studio and of its known folders, one level each."""
        found: list[str] = []
        for name, kind in self._entries(source, read, "."):
            if kind == "folder" and name in studio.FOLDERS:
                for inner, inner_kind in self._entries(source, read, name):
                    self._file_or_left(read, found, f"{name}/{inner}", inner_kind)
            else:
                self._file_or_left(read, found, name, kind)
        return found

    def _entries(self, source: LegacySource, read: _Read, folder: str) -> list[tuple[str, str]]:
        try:
            return source.entries(folder)
        except Unreadable as error:
            read.leave(f"{folder}/", error.reason)
            return []

    def _file_or_left(self, read: _Read, found: list[str], path: str, kind: str) -> None:
        if kind == "file":
            found.append(path)
            return
        reason = "outside_source" if kind == "outside" else "unknown_folder"
        name = path.rpartition("/")[2]
        if looks_secret_strict(name):
            path = f"{path[: -len(name)]}#{len(read.entries)}"
        read.leave(f"{path}/" if kind == "folder" else path, reason)

    def _content(self, source: LegacySource, read: _Read, path: str, limit: int) -> bytes | None:
        try:
            content = source.content(path, limit)
        except Unreadable as error:
            read.leave(path, error.reason)
            return None
        if content is None:
            read.leave(path, "broken_link")
        return content

    def _text(self, source: LegacySource, read: _Read, path: str, limit: int) -> bytes | None:
        """A file that is copied as text: UTF-8 and with nothing that looks like a secret."""
        content = self._content(source, read, path, limit)
        if content is None:
            return None
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            read.leave(path, "not_utf8")
            return None
        if looks_secret(text):
            # INV-2: the value is never said.
            read.leave(path, "secret_like_value")
            return None
        return content

    def _take(self, read: _Read, path: str, destination: str, content: bytes) -> None:
        read.entries[path] = {
            "source": path,
            "outcome": COPIED,
            "destination": destination,
            "reason": None,
        }
        read.files.append((path, destination, content))

    def _in_repository(
        self, source: LegacySource, read: _Read, path: str, own: str, kind: studio.Kind
    ) -> bytes | None:
        content = self._content(source, read, path, _CODE_BYTES)
        if content is None:
            return None
        same = content == self.contracts.studio_file(own)
        reason = "in_repository" if same else "differs_from_repository"
        read.leave(path, reason, kind.replaced_by)
        return content

    def _voice(self, source: LegacySource, read: _Read, path: str, name: str) -> None:
        content = self._content(source, read, path, _VOICE_BYTES)
        if content is None:
            return
        problem, text = self.contracts.voice_problem(content)
        if problem is not None:
            read.leave(path, "invalid_voice")
        elif looks_secret(text):
            read.leave(path, "secret_like_value")
        else:
            self._take(read, path, f"voice-cache/{name}", content)

    def _scripts(self, source: LegacySource, read: _Read, kinds: dict[str, studio.Kind]) -> None:
        names = {k.name: path for path, k in kinds.items() if k.kind == studio.SCRIPT}
        for name in studio.script_order(list(names)):
            path = names[name]
            content = self._text(source, read, path, _SCRIPT_BYTES)
            if content is None:
                continue
            try:
                converted = studio.convert(content)
            except studio.Invalid as error:
                read.leave(path, str(error))
                continue
            # Escapes are read by now: what they hid is looked at too.
            if looks_secret(studio.script_bytes(converted.document).decode("utf-8", "replace")):
                read.leave(path, "secret_like_value")
                continue
            read.scripts.append(_Script(name, path, converted))

    def _scenes(
        self,
        source: LegacySource,
        read: _Read,
        kinds: dict[str, studio.Kind],
        pieces: dict[str, str],
        codes: dict[str, bytes],
    ) -> None:
        scripts = {script.name: script for script in read.scripts}
        bodies = {k.name: p for p, k in kinds.items() if k.kind == studio.BODY}
        joined = {k.name: p for p, k in kinds.items() if k.kind == studio.SCENES}
        for name in studio.script_order(list(bodies.keys() | joined.keys())):
            script = scripts.get(name)
            path = bodies.get(name) or joined[name]
            built = joined.get(name) if name in bodies else None
            if script is None:
                for orphan in filter(None, (path, built)):
                    read.leave(orphan, "no_script")
                continue
            content = self._text(source, read, path, _CODE_BYTES)
            if content is not None:
                script.scenes = (path, content)
                if name in bodies:
                    script.pieces = studio.pieces_of(content.decode("utf-8"), pieces)
            if built is not None:
                # `N.js` is `cat piece body > N.js`: the body is what is kept.
                whole = self._content(source, read, built, _CODE_BYTES)
                if whole is not None:
                    expected = b"".join(codes[p] for p in script.pieces) + (content or b"")
                    reason = "built_from_body" if whole == expected else "differs_from_body"
                    read.leave(built, reason)
        for script in read.scripts:
            document = dict(script.converted.document)
            document["pieces"] = list(script.pieces)
            script.content = studio.script_bytes(document)
            script.problems = self.contracts.script_problems(script.source, script.content)
            if len(script.pieces) > 1:
                script.problems.append({"pointer": "/pieces", "reason": "no pueden ir juntas"})

    # Writing.

    def _videos(
        self,
        done: "_Done",
        read: _Read,
        videos: Sequence[StoredVideo],
        request_id: str,
    ) -> None:
        own = {video.source: video for video in videos if video.source is not None}
        legacy_source = {s.name: f"{studio.ORIGIN}/{s.source}" for s in read.scripts}
        cards: dict[str, list[StoredVideo]] = {}
        for video in videos:
            if video.source is not None and video.source.startswith(_CARDS):
                cards.setdefault(studio.title_key(video.title), []).append(video)
        claims: dict[str, int] = {}
        for script in read.scripts:
            if legacy_source[script.name] not in own:
                key = studio.card_title(script.converted.title)
                claims[key] = claims.get(key, 0) + 1
        for script in read.scripts:
            found = own.get(legacy_source[script.name])
            outcome = "existing"
            if found is None:
                key = studio.card_title(script.converted.title)
                candidates = cards.get(key, [])
                if len(candidates) == 1 and claims[key] == 1:
                    found, outcome = candidates[0], "matched"
                elif candidates:
                    self._without_video(read, script, "ambiguous_title")
                    continue
            if found is not None:
                line = {
                    "script": script.source,
                    "outcome": outcome,
                    "folder": f"videos/{found.folder}",
                    "video_id": found.video_id,
                    "status": found.status,
                }
                done.videos.append(line)
                folder = found.folder
            else:
                created = self._create(done, read, script, request_id)
                if created is None:
                    continue
                folder = created
            self._add_inputs(done, read, script, folder)

    def _create(self, done: "_Done", read: _Read, script: _Script, request_id: str) -> str | None:
        """A video in `idea` for a script without one; its folder."""
        converted = script.converted
        day = self.today().strftime("%Y%m%d")
        seed = VideoSeed(
            project_id=done.project_id,
            account_id="",
            date=day,
            slug=studio.slug(converted.title, script.name),
            title=converted.title,
            length_class=converted.length_class,
            # No card says whether it ever went out, so it is not said that it did not
            # (INV-7).
            legacy={"source": f"{studio.ORIGIN}/{script.source}", "publication": "unknown"},
            file=None,
            delivered=False,
            grant=None,
            idea=True,
        )
        try:
            result = self.store.video(seed, request_id, done.dry_run)
        except CommandError as error:
            done.failures += 1
            self._without_video(read, script, error.code)
            return None
        if result.outcome == "conflict":
            self._without_video(read, script, "another_video_has_that_folder", CONFLICT)
            return None
        done.changed = done.changed or result.changed
        done.synced = done.synced and result.synced
        done.recorded = done.recorded and result.history_recorded
        folder = result.folder.rpartition("/")[2]
        done.videos.append(
            {
                "script": script.source,
                # Another run may have made it since this one looked.
                "outcome": "created" if result.changed or done.dry_run else "existing",
                "folder": f"videos/{folder}",
                "video_id": result.video_id,
                "status": result.status,
            }
        )
        return folder

    def _without_video(
        self, read: _Read, script: _Script, reason: str, outcome: str = EXCLUDED
    ) -> None:
        paths = [script.source, *([script.scenes[0]] if script.scenes else [])]
        for path in paths:
            read.leave(path, reason)
            read.entries[path]["outcome"] = outcome

    def _add_inputs(self, done: "_Done", read: _Read, script: _Script, folder: str) -> None:
        converted = script.converted
        entry: dict[str, Any] = {
            "source": script.source,
            "outcome": COPIED,
            "destination": None,
            "reason": None,
            "pieces": list(script.pieces),
        }
        if script.problems:
            entry["problems"] = script.problems
        if converted.dropped:
            entry["dropped_fields"] = [
                {"field": "#" if looks_secret_strict(name) else name, "reason": why}
                for name, why in converted.dropped
            ]
        read.entries[script.source] = entry
        self._add(done, entry, f"videos/{folder}/script.json", script.content)
        if script.scenes is not None:
            path, content = script.scenes
            scenes: dict[str, Any] = {
                "source": path,
                "outcome": COPIED,
                "destination": None,
                "reason": None,
            }
            read.entries[path] = scenes
            self._add(done, scenes, f"videos/{folder}/scenes.js", content)

    def _add(self, done: "_Done", entry: dict[str, Any], path: str, content: bytes) -> None:
        shared = path.startswith("voice-cache/")
        entry["destination"] = f"shared/{path}" if shared else f"projects/{done.project_id}/{path}"
        try:
            added = self.store.file(done.project_id, path, content, done.dry_run)
        except CommandError as error:
            # Only the code: a message may repeat what the file holds.
            entry["outcome"], entry["reason"] = EXCLUDED, error.code
            done.failures += 1
            return
        entry["outcome"] = added.outcome
        if added.outcome == CONFLICT:
            entry["reason"] = "another_content_there"
        elif added.outcome == COPIED:
            done.creates.append(entry["destination"])
        done.changed = done.changed or added.changed
        done.synced = done.synced and added.synced


@dataclass
class _Done:
    project_id: str
    dry_run: bool
    changed: bool = False
    synced: bool = True
    recorded: bool = True
    failures: int = 0
    videos: list[dict[str, Any]] = field(default_factory=list)
    creates: list[str] = field(default_factory=list)


def _report(source: str, done: _Done, read: _Read) -> CommandResult:
    files = [read.entries[path] for path in sorted(read.entries)]
    summary = {
        outcome: sum(entry["outcome"] == outcome for entry in files)
        for outcome in (COPIED, IDENTICAL, EXCLUDED, CONFLICT)
    }
    data: dict[str, Any] = {
        "changed": done.changed,
        "source": source,
        "project_id": done.project_id,
        "files": files,
        "videos": done.videos,
        "summary": summary,
        "failures": done.failures,
    }
    if done.dry_run:
        creates = [
            f"projects/{done.project_id}/{video['folder']}/video.json"
            for video in done.videos
            if video["outcome"] == "created"
        ]
        data["plan"] = {"creates": creates + done.creates}
    warnings = []
    if done.failures:
        warnings.append(
            WarningInfo(
                IMPORT_INCOMPLETE,
                f"La importación está incompleta: han fallado {done.failures} escritura(s).",
            )
        )
    for entry in files:
        where, reason = entry["source"], entry["reason"]
        if entry["outcome"] == CONFLICT:
            message = f"{where}: no se toca «{entry['destination']}» ({reason})."
            warnings.append(WarningInfo(IMPORT_CONFLICT, message))
        elif entry["outcome"] == EXCLUDED and reason not in _EXPECTED:
            warnings.append(WarningInfo(RECORD_EXCLUDED, f"{where}: {reason}."))
        if problems := entry.get("problems"):
            said = "; ".join(f"{p['pointer']} {p['reason']}" for p in problems)
            warnings.append(WarningInfo(SCRIPT_NEEDS_ATTENTION, f"{where}: {said}."))
        for dropped in entry.get("dropped_fields", ()):
            if dropped["reason"] == "unknown_field":
                message = f"{where}: no se copia el campo «{dropped['field']}»."
                warnings.append(WarningInfo(FIELD_DROPPED, message))
    if not done.synced:
        warnings.append(
            WarningInfo("WRITE_NOT_SYNCED", "Algún cambio no se ha podido asegurar en disco.")
        )
    if not done.recorded:
        warnings.append(
            WarningInfo("EVENT_NOT_RECORDED", "Algún cambio no se ha anotado en el historial.")
        )
    head = (
        "Ensayo: no se ha escrito nada." if done.dry_run else "Importación del estudio terminada."
    )
    lines = [head, ", ".join(f"{name}: {number}" for name, number in summary.items()) + "."]
    lines += [
        f"{e['source']}: {e['outcome']} {e['destination'] or e['reason']}".rstrip() for e in files
    ]
    return CommandResult(data=data, text="\n".join(lines), warnings=tuple(warnings))


def _overlap(path: str, reason: str) -> CommandError:
    return CommandError(
        SOURCE_OVERLAPS_STORE,
        f"«{path}» se cruza con la carpeta que se va a leer ({reason}).",
        "Indica como `--from` la carpeta del estudio antiguo, fuera del almacén y del repositorio.",
        details={"path": path, "reason": reason},
    )
