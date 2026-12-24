"""`mcc migrate legacy`: read the legacy folder and adopt what it holds (E02-REQ-01.6).

The source is only read. Everything is read before the first write to the store, so that a
source that cannot be understood leaves nothing.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Protocol

from mcc.migration.domain import legacy
from mcc.migration.domain.secrets import looks_secret
from mcc.shared.api import (
    LEGACY_SOURCE_INVALID,
    SOURCE_OVERLAPS_STORE,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import (
    AccountSeed,
    AdoptedProject,
    AdoptedVideo,
    BudgetSeed,
    GrantSeed,
    ProjectSeed,
    VideoFile,
    VideoSeed,
)

RECORD_EXCLUDED = "RECORD_EXCLUDED"


class Unreadable(Exception):
    """A file that is there but cannot be used; `reason` never repeats its content."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class FoundFile:
    path: str
    size_bytes: int
    sha256: str


class LegacySource(Protocol):
    """The legacy folder. It has no way to write."""

    @property
    def root(self) -> str:
        """The resolved folder."""
        ...

    def is_dir(self, path: str) -> bool: ...

    def text(self, path: str) -> str | None:
        """None if there is no such file."""
        ...

    def data(self, path: str) -> object:
        """The JSON of a file; None if there is no such file."""
        ...

    def names(self, folder: str, suffix: str) -> list[str]:
        """The names of one folder, not of those inside it."""
        ...

    def file(self, path: str) -> FoundFile | None:
        """A file inside the source, hashed by pieces; None if there is none."""
        ...


class Store(Protocol):
    def write_roots(self) -> tuple[str, tuple[str, ...]]: ...

    def usable_inside_source(self, store: str) -> bool:
        """Whether a store inside the source is empty or already a store."""
        ...

    def project(self, seed: ProjectSeed, request_id: str, dry_run: bool) -> AdoptedProject: ...

    def video(self, seed: VideoSeed, request_id: str, dry_run: bool) -> AdoptedVideo: ...


@dataclass(frozen=True)
class _Prepared:
    seed: VideoSeed
    entry: dict[str, Any]


@dataclass(frozen=True)
class ImportLegacy:
    # Opens a folder; raises `LEGACY_SOURCE_INVALID` if it is not one.
    open_source: Callable[[str, str], LegacySource]
    store: Store

    def run(self, folder: str, request_id: str, dry_run: bool) -> CommandResult:
        store_root, work = self.store.write_roots()
        source = self.open_source(folder, store_root)
        self._require_apart(source.root, store_root, work)
        for name in (legacy.DAILY, legacy.CARDS):
            if not source.is_dir(name):
                raise _invalid_source(name, "missing_folder")
        routine = _routine(source)
        excluded: list[dict[str, Any]] = []
        queue = _register(source, legacy.QUEUE, legacy.queue_entry, excluded)
        published = _register(source, legacy.PUBLISHED, legacy.publication, excluded)
        cards = _cards(source, excluded)

        grant = None
        budgets: tuple[BudgetSeed, ...] = ()
        if (at := routine.decided_at) is not None:
            grant = GrantSeed(at, routine.source)
            if routine.daily_credits is not None and routine.monthly_credits is not None:
                budgets = (
                    BudgetSeed(
                        legacy.SPEECH_PROVIDER,
                        legacy.SPEECH_UNIT,
                        routine.daily_credits,
                        routine.monthly_credits,
                        at,
                        routine.source,
                    ),
                )
        prepared = [_prepare(source, routine, c, queue, published, grant) for c in cards]
        known = {c.stem for c in cards} | {
            PurePosixPath(e["source"]).stem for e in excluded if "#" not in e["source"]
        }
        for number, entry in enumerate(queue):
            if entry.card not in known:
                excluded.append(_excluded(f"{legacy.QUEUE}#{number}", "no_video_card"))

        seed = ProjectSeed(
            project_id=routine.project_id,
            name=routine.handle,
            niche=legacy.niche_of(cards),
            excluded_topics=routine.excluded_topics,
            account=AccountSeed(
                account_id=routine.account_id,
                platform="instagram",
                handle=routine.handle,
                timezone=legacy.TIMEZONE,
                credential_ref=legacy.CREDENTIAL_REF,
                runner="cloud",
                max_per_day=routine.max_per_day,
                stale_after_h=legacy.STALE_AFTER_H,
            ),
            grant=grant,
            budgets=budgets,
        )
        project = self.store.project(seed, request_id, dry_run)
        videos, adopted, failed = [], [], []
        for item in prepared:
            try:
                result = self.store.video(item.seed, request_id, dry_run)
            except CommandError as error:
                # Only the code: a message may repeat what the record holds.
                failed.append(_excluded(item.entry["source"], error.code))
                continue
            adopted.append(result)
            videos.append(item.entry | _outcome(item, result))
        excluded += failed
        videos = sorted(videos + excluded, key=lambda v: v["source"])
        used = {v["mp4"]["path"] for v in videos if v.get("mp4")}
        unused = [
            f"{legacy.DAILY}/{name}"
            for name in source.names(legacy.DAILY, ".mp4")
            if f"{legacy.DAILY}/{name}" not in used and not looks_secret(name)
        ]
        return _report(source.root, project, seed, videos, adopted, excluded, unused, dry_run)

    def _require_apart(self, source: str, store: str, work: Sequence[str]) -> None:
        """Nothing that an order writes may be, hold or sit in what is read."""
        at, root = PurePosixPath(source), PurePosixPath(store)
        for folder in map(PurePosixPath, work):
            if folder.is_relative_to(at):
                raise _overlap(str(folder), "work_folder_inside_source")
        if at.is_relative_to(root):
            raise _overlap(store, "source_inside_store")
        if not root.is_relative_to(at):
            return
        if root.relative_to(at).parts[0] in legacy.SOURCE_FOLDERS:
            raise _overlap(store, "store_inside_a_source_folder")
        if not self.store.usable_inside_source(store):
            raise _overlap(store, "store_is_not_a_new_folder")


def _routine(source: LegacySource) -> legacy.Routine:
    try:
        text = source.text(legacy.ROUTINE)
        if text is None:
            raise _invalid_source(legacy.ROUTINE, "missing_file")
        return legacy.routine(text)
    except Unreadable as error:
        raise _invalid_source(legacy.ROUTINE, error.reason) from error
    except legacy.Excluded as error:
        raise _invalid_source(legacy.ROUTINE, error.reason) from error


def _register[T](
    source: LegacySource,
    name: str,
    parse: Callable[[object], T],
    excluded: list[dict[str, Any]],
) -> list[T]:
    """A list that says what was published. Without it, videos would be misjudged: stop."""
    try:
        data = source.data(name)
    except Unreadable as error:
        raise _invalid_source(name, error.reason) from error
    if data is None:
        return []
    if not isinstance(data, list):
        raise _invalid_source(name, "invalid_record")
    entries = []
    for number, item in enumerate(data):
        try:
            entries.append(parse(item))
        except legacy.Excluded as error:
            excluded.append(_excluded(f"{name}#{number}", error.reason, error.field))
    return entries


def _cards(source: LegacySource, excluded: list[dict[str, Any]]) -> list[legacy.Card]:
    cards = []
    for number, name in enumerate(source.names(legacy.CARDS, ".json")):
        # A file name can hold a secret too.
        shown = f"{legacy.CARDS}/#{number}" if looks_secret(name) else f"{legacy.CARDS}/{name}"
        try:
            cards.append(legacy.card(name, source.data(f"{legacy.CARDS}/{name}")))
        except Unreadable as error:
            excluded.append(_excluded(shown, error.reason))
        except legacy.Excluded as error:
            excluded.append(_excluded(shown, error.reason, error.field))
    return cards


def _prepare(
    source: LegacySource,
    routine: legacy.Routine,
    card: legacy.Card,
    queue: Sequence[legacy.QueueEntry],
    published: Sequence[legacy.Publication],
    grant: GrantSeed | None,
) -> _Prepared:
    trace = legacy.trace(card, queue, published)
    found, reason = _locate(source, trace)
    path = f"{legacy.CARDS}/{card.stem}.json"
    kept: dict[str, Any] = {
        "source": path,
        "publication": trace.publication,
        "url": card.url,
        "format": card.format,
        "hook": card.hook,
        "video": None if found is None else found.path,
    }
    file = None
    if found is not None:
        file = VideoFile(f"{source.root}/{found.path}", found.sha256, card.duration_s)
    seed = VideoSeed(
        project_id=routine.project_id,
        account_id=routine.account_id,
        date=card.date,
        slug=card.slug,
        title=card.title,
        length_class=card.length_class,
        legacy=kept,
        file=file,
        delivered=trace.delivered,
        grant=grant,
    )
    mp4 = None
    if found is not None:
        mp4 = {"path": found.path, "size_bytes": found.size_bytes, "sha256": found.sha256}
    entry = {"source": path, "publication": trace.publication, "mp4": mp4, "reason": reason}
    return _Prepared(seed, entry)


def _locate(source: LegacySource, trace: legacy.Trace) -> tuple[FoundFile | None, str | None]:
    """The first candidate that is what was published; else why there is none."""
    reason = "mp4_not_found"
    for candidate in trace.candidates:
        path = PurePosixPath(candidate)
        if path.is_absolute() or ".." in path.parts or looks_secret(path.name):
            reason = "mp4_outside_source"
            continue
        try:
            found = source.file(candidate)
        except Unreadable as error:
            reason = f"mp4_{error.reason}"
            continue
        if found is None:
            continue
        if trace.sha256 is not None and found.sha256 != trace.sha256:
            reason = "mp4_differs_from_published"
            continue
        return found, None
    return None, reason


def _outcome(item: _Prepared, result: AdoptedVideo) -> dict[str, Any]:
    reason = item.entry["reason"]
    if result.outcome == "kept_changed":
        reason = "changed_by_mcc"
    elif result.outcome == "conflict":
        reason = "another_video_has_that_folder" if result.status else "project_archived"
    return {
        "outcome": result.outcome,
        "status": result.status or None,
        "video_id": result.video_id,
        "folder": result.folder,
        "reason": reason,
        "differences": list(result.differences),
    }


def _excluded(source: str, reason: str, field: str | None = None) -> dict[str, Any]:
    entry = {"source": source, "outcome": "excluded", "reason": reason}
    return entry if field is None else entry | {"field": field}


def _report(
    source: str,
    project: AdoptedProject,
    seed: ProjectSeed,
    videos: list[dict[str, Any]],
    adopted: Sequence[AdoptedVideo],
    excluded: Sequence[Mapping[str, Any]],
    unused: list[str],
    dry_run: bool,
) -> CommandResult:
    changed = project.changed or any(v.changed for v in adopted)
    data: dict[str, Any] = {
        "changed": changed,
        "source": source,
        "project": {"project_id": seed.project_id, "outcome": project.project},
        "account": {
            "account_id": seed.account.account_id,
            "outcome": project.account,
            "enabled": project.enabled,
            "runner": project.runner,
        },
        "authorization": {
            "outcome": project.authorization,
            "source": None if seed.grant is None else seed.grant.source,
        },
        "budgets": [
            {"provider": provider, "unit": unit, "outcome": outcome}
            for provider, unit, outcome in project.budgets
        ],
        "videos": videos,
        "files_without_card": unused,
    }
    if dry_run:
        creates = list(project.creates)
        for video in videos:
            if video["outcome"] != "imported":
                continue
            creates.append(f"{video['folder']}/video.json")
            if video["mp4"]:
                creates.append(f"{video['folder']}/renders/v001.mp4")
        data["plan"] = {"creates": creates}
    warnings = [WarningInfo(RECORD_EXCLUDED, f"{e['source']}: {e['reason']}.") for e in excluded]
    if not project.synced or not all(v.synced for v in adopted):
        warnings.append(
            WarningInfo("WRITE_NOT_SYNCED", "Algún cambio no se ha podido asegurar en disco.")
        )
    if not all(v.history_recorded for v in adopted):
        warnings.append(
            WarningInfo("EVENT_NOT_RECORDED", "Algún vídeo no se ha anotado en el historial.")
        )
    counts = {o: sum(v["outcome"] == o for v in videos) for o in {v["outcome"] for v in videos}}
    summary = ", ".join(f"{name}: {number}" for name, number in sorted(counts.items()))
    head = "Ensayo: no se ha escrito nada." if dry_run else "Importación terminada."
    lines = [head, f"Vídeos — {summary or 'ninguno'}."]
    lines += [f"{v['source']}: {v['outcome']} {v.get('reason') or ''}".rstrip() for v in videos]
    return CommandResult(data=data, text="\n".join(lines), warnings=tuple(warnings))


def _invalid_source(path: str, reason: str) -> CommandError:
    return CommandError(
        LEGACY_SOURCE_INVALID,
        f"La carpeta antigua no se puede importar: «{path}» ({reason}).",
        "Comprueba `--from` y ese archivo. No se ha escrito nada.",
        details={"path": path, "reason": reason},
    )


def _overlap(path: str, reason: str) -> CommandError:
    return CommandError(
        SOURCE_OVERLAPS_STORE,
        f"«{path}» se cruza con la carpeta que se va a leer ({reason}).",
        "Usa como almacén una carpeta nueva, fuera de las que usa el sistema antiguo.",
        details={"path": path, "reason": reason},
    )
