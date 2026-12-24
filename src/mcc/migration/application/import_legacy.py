"""`mcc migrate legacy`: read the legacy folder and adopt what it holds (E02-REQ-01.6).

The source is only read. Everything is read before the first write to the store, so that a
source that cannot be understood leaves nothing.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import PurePosixPath
from typing import Any, Protocol

from mcc.migration.application import import_knowledge as cards_of_brain
from mcc.migration.application.import_knowledge import Brain, Placed
from mcc.migration.application.source import FoundFile, LegacySource, Unreadable
from mcc.migration.domain import knowledge, legacy
from mcc.shared.api import (
    LEGACY_SOURCE_INVALID,
    SOURCE_OVERLAPS_STORE,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.shared.api import looks_secret_strict as looks_secret
from mcc.workspace.adoption_api import (
    AccountSeed,
    AdoptedMeasurements,
    AdoptedProject,
    AdoptedVideo,
    BudgetSeed,
    GrantSeed,
    ProjectSeed,
    VideoFile,
    VideoSeed,
)

RECORD_EXCLUDED = "RECORD_EXCLUDED"
FIELD_DROPPED = "FIELD_DROPPED"
PUBLICATION_CHANGED = "PUBLICATION_CHANGED"
UNMATCHED_PUBLICATION = "UNMATCHED_PUBLICATION"
IMPORT_INCOMPLETE = "IMPORT_INCOMPLETE"
MEASUREMENT_CHANGED = "MEASUREMENT_CHANGED"


class Store(Protocol):
    def write_roots(self) -> tuple[str, tuple[str, ...]]: ...

    def usable_inside_source(self, store: str) -> bool:
        """Whether a store inside the source is empty or already a store."""
        ...

    def project(self, seed: ProjectSeed, request_id: str, dry_run: bool) -> AdoptedProject: ...

    def video(self, seed: VideoSeed, request_id: str, dry_run: bool) -> AdoptedVideo: ...

    def publication(
        self,
        project_id: str,
        stem: str,
        facts: Mapping[str, Any],
        request_id: str,
        dry_run: bool,
    ) -> AdoptedVideo | None:
        """Record a publication on the video adopted from a card; None if there is none."""
        ...

    def measurements(
        self,
        project_id: str,
        account_id: str,
        stem: str,
        source: str,
        rows: Sequence[Mapping[str, Any]],
        request_id: str,
        dry_run: bool,
    ) -> AdoptedMeasurements | None:
        """Append what the video adopted from a card lacks; None if there is none."""
        ...


@dataclass(frozen=True)
class _Prepared:
    seed: VideoSeed
    entry: dict[str, Any]
    records: tuple[int, ...]


@dataclass(frozen=True)
class ImportLegacy:
    # Opens a folder; raises `LEGACY_SOURCE_INVALID` if it is not one.
    open_source: Callable[[str, str], LegacySource]
    store: Store
    brain: Brain
    today: Callable[[], date]

    def run(self, folder: str, request_id: str, dry_run: bool, with_general: bool) -> CommandResult:
        store_root, work = self.store.write_roots()
        source = self.open_source(folder, store_root)
        self._require_apart(source.root, store_root, work)
        if with_general:
            self._require_brain_apart(source.root)
        for name in (legacy.DAILY, legacy.CARDS):
            if not source.is_dir(name):
                raise _invalid_source(name, "missing_folder")
        routine = _routine(source)
        excluded: list[dict[str, Any]] = []
        queue = [e for _, e in _register(source, legacy.QUEUE, legacy.queue_entry, excluded)]
        published = [
            replace(p, number=number)
            for number, p in _register(source, legacy.PUBLISHED, legacy.publication, excluded)
        ]
        card_names = source.names(legacy.CARDS, ".json")
        cards = _cards(source, card_names, excluded)
        found_knowledge = cards_of_brain.read(source)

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
        # Cards that did not come in, but whose video may be here from an earlier import.
        stems = {e.card for e in queue} | {
            PurePosixPath(e["source"]).stem for e in excluded if "#" not in e["source"]
        }
        stems = {s for s in stems - {c.stem for c in cards} if legacy.is_card_stem(s)}
        for item in prepared:
            try:
                result = self.store.video(item.seed, request_id, dry_run)
            except CommandError as error:
                # Only the code: a message may repeat what the record holds.
                failed.append(_excluded(item.entry["source"], error.code))
                continue
            adopted.append(result)
            videos.append(item.entry | _outcome(item, result))
        unwritten = self._measurements(
            seed, cards, project.niche or seed.niche, videos + failed, request_id, dry_run
        )
        matched = {number for item in prepared for number in item.records}
        for stem in sorted(stems):
            trace = legacy.trace(stem, None, queue, published, _Files(source).prints(stem, queue))
            matched.update(trace.records)
            if trace.publication not in ("published", "sent_unknown"):
                continue
            path = f"{legacy.CARDS}/{stem}.json"
            facts = {"source": path, "publication": trace.publication, "url": trace.url}
            try:
                found = self.store.publication(routine.project_id, stem, facts, request_id, dry_run)
            except CommandError as error:
                failed.append(_excluded(path, error.code))
                continue
            if found is None:
                continue
            adopted.append(found)
            report = next((e for e in excluded if e["source"] == path), None)
            if report is None:
                report = _excluded(path, "no_video_card")
                excluded.append(report)
            report["publication"] = trace.publication
            report |= _previous(found, trace.publication)
        excluded += failed
        unmatched = [_unmatched(p) for p in published if p.number not in matched]
        videos = sorted(videos + excluded, key=lambda v: v["source"])
        used = {v["mp4"]["path"] for v in videos if v.get("mp4")}
        unused = [
            f"{legacy.DAILY}/{name}"
            for name in source.names(legacy.DAILY, ".mp4")
            if f"{legacy.DAILY}/{name}" not in used and not looks_secret(name)
        ]
        target = cards_of_brain.Target(
            # The project says its niche; one that names none takes that of its videos.
            project.niche or seed.niche,
            knowledge.Marks(
                routine.handle,
                project.name or seed.name,
                routine.project_id,
                (source.root, source.given),
                slugs=_slugs(card_names, queue),
                posts=_posts(cards, queue, published),
            ),
        )
        placed = cards_of_brain.place(
            self.brain,
            found_knowledge,
            target,
            videos,
            card_names,
            request_id,
            with_general=with_general,
            dry_run=dry_run,
        )
        findings = _Findings(
            excluded,
            unused,
            unmatched,
            routine.dropped,
            len(failed) + unwritten.failures,
            unwritten,
        )
        return _report(source.root, project, seed, videos, adopted, findings, placed, dry_run)

    def _measurements(
        self,
        seed: ProjectSeed,
        cards: Sequence[legacy.Card],
        niche: str | None,
        videos: Sequence[dict[str, Any]],
        request_id: str,
        dry_run: bool,
    ) -> "_Measured":
        """Append those of each card to its video, and say in its entry what became of each."""
        entries = {v["source"]: v for v in videos}
        today = self.today()
        results: list[AdoptedMeasurements] = []
        failures = 0
        for card in cards:
            found = legacy.measurements(card, today)
            source = f"{legacy.CARDS}/{card.stem}.json"
            entry = entries[source]
            total = len(found.rows) + len(found.excluded)
            # A list that cannot be read says nothing about what was removed from it.
            unreadable = any(e["index"] is None for e in found.excluded)
            result, reason = None, None
            if entry["outcome"] in ("conflict", "excluded"):
                reason = "video_not_imported"
            elif found.rows and (card.niche is None or niche is None):
                reason = "no_niche"
            elif found.rows and card.niche != niche:
                reason = "other_niche"
            elif dry_run and entry["outcome"] == "imported":
                result = AdoptedMeasurements(len(found.rows)) if found.rows else None
            elif not unreadable:
                # Asked with no rows too: what is stored may be gone from the source.
                try:
                    result = self.store.measurements(
                        seed.project_id,
                        seed.account.account_id,
                        card.stem,
                        source,
                        found.rows,
                        request_id,
                        dry_run,
                    )
                    reason = None if result else "video_not_imported"
                except CommandError as error:
                    reason = error.code
                    failures += 1
            removed = result is not None and bool(result.removed_at_source)
            if not total and not removed and reason in (None, "video_not_imported"):
                continue
            excluded = list(found.excluded)
            if reason is not None:
                # None of them came in; one already left out keeps its own reason.
                own = {e["index"]: e["reason"] for e in excluded}
                if None not in own:
                    excluded = [{"index": i, "reason": own.get(i, reason)} for i in range(total)]
                if not total:
                    excluded = [{"index": None, "reason": reason}]
            if result is not None:
                results.append(result)
            entry["measurements"] = _measurement_report(
                result,
                len(found.rows),
                excluded,
                found.invalid if reason is None else [],
                found.unknown if reason is None else [],
            )
        return _Measured(tuple(results), failures)

    def _require_brain_apart(self, source: str) -> None:
        """The general cards are written in the repository, which may not cross the source."""
        root = self.brain.general_root()
        if root is None:
            return
        at, general = PurePosixPath(source), PurePosixPath(root)
        if general.is_relative_to(at):
            raise _overlap(root, "brain_inside_source")
        if at.is_relative_to(general):
            raise _overlap(root, "source_inside_brain")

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


def _slugs(card_names: Sequence[str], queue: Sequence[legacy.QueueEntry]) -> tuple[str, ...]:
    """The slugs of every video the source knows, whether it comes in or not."""
    stems = {name.removesuffix(".json") for name in card_names} | {e.card for e in queue}
    # A stem is `<yyyy>-<mm>-<dd>-<slug>`.
    return tuple(sorted(s[11:] for s in stems if legacy.is_card_stem(s)))


def _posts(
    cards: Sequence[legacy.Card],
    queue: Sequence[legacy.QueueEntry],
    published: Sequence[legacy.Publication],
) -> tuple[str, ...]:
    links = [c.url for c in cards] + [e.url for e in queue] + [p.url for p in published]
    return tuple(sorted({link for link in links if link}))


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
) -> list[tuple[int, T]]:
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
            entries.append((number, parse(item)))
        except legacy.Excluded as error:
            excluded.append(_excluded(f"{name}#{number}", error.reason, error.field))
    return entries


def _cards(
    source: LegacySource, names: Sequence[str], excluded: list[dict[str, Any]]
) -> list[legacy.Card]:
    cards = []
    for number, name in enumerate(names):
        data: object = None
        # A file name can hold a secret too.
        shown = f"{legacy.CARDS}/#{number}" if looks_secret(name) else f"{legacy.CARDS}/{name}"
        try:
            data = source.data(f"{legacy.CARDS}/{name}")
            cards.append(legacy.card(name, data))
        except Unreadable as error:
            excluded.append(_excluded(shown, error.reason))
        except legacy.Excluded as error:
            entry = _excluded(shown, error.reason, error.field)
            if lost := legacy.left_out(data, error.reason):
                entry["measurements"] = _measurement_report(None, 0, lost, [], [])
            excluded.append(entry)
    return cards


class _Files:
    """Looks each candidate up once; a video is hashed by pieces and may be large."""

    def __init__(self, source: LegacySource) -> None:
        self._source = source
        self._seen: dict[str, tuple[FoundFile | None, str | None]] = {}

    def look(self, candidate: str) -> tuple[FoundFile | None, str | None]:
        """The file, or why it cannot be taken; both None if there is none."""
        if candidate not in self._seen:
            self._seen[candidate] = self._look(candidate)
        return self._seen[candidate]

    def _look(self, candidate: str) -> tuple[FoundFile | None, str | None]:
        path = PurePosixPath(candidate)
        if path.is_absolute() or ".." in path.parts:
            return None, "mp4_outside_source"
        if _secret_path(candidate):
            return None, _SECRET_PATH
        try:
            found = self._source.file(candidate)
        except Unreadable as error:
            return None, f"mp4_{error.reason}"
        # A link may lead into a folder whose name must not be copied either.
        if found is not None and _secret_path(found.path):
            return None, _SECRET_PATH
        return found, None

    def prints(self, stem: str, queue: Sequence[legacy.QueueEntry]) -> frozenset[str]:
        looked = (self.look(c)[0] for c in legacy.card_files(stem, queue))
        return frozenset(f.sha256 for f in looked if f is not None)


_SECRET_PATH = "mp4_secret_like_path"


def _secret_path(path: str) -> bool:
    return any(looks_secret(part) for part in PurePosixPath(path).parts)


def _prepare(
    source: LegacySource,
    routine: legacy.Routine,
    card: legacy.Card,
    queue: Sequence[legacy.QueueEntry],
    published: Sequence[legacy.Publication],
    grant: GrantSeed | None,
) -> _Prepared:
    files = _Files(source)
    trace = legacy.trace(card.stem, card.url, queue, published, files.prints(card.stem, queue))
    found, reason = _locate(files, trace)
    path = f"{legacy.CARDS}/{card.stem}.json"
    dropped = list(card.dropped)
    if any(files.look(c)[1] == _SECRET_PATH for c in trace.candidates):
        dropped.append("video")
    kept: dict[str, Any] = {
        "source": path,
        "publication": trace.publication,
        "url": trace.url,
        "format": card.format,
        "hook": card.hook,
        "video": None if found is None else found.path,
    }
    if trace.publication == "published" and card.published_on is not None:
        kept["published_on"] = card.published_on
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
    entry: dict[str, Any] = {
        "source": path,
        "publication": trace.publication,
        "mp4": mp4,
        "reason": reason,
    }
    if dropped:
        entry["dropped_fields"] = dropped
    return _Prepared(seed, entry, trace.records)


def _locate(files: _Files, trace: legacy.Trace) -> tuple[FoundFile | None, str | None]:
    """The first candidate that is what was published; else why there is none."""
    reason = "mp4_not_found"
    for candidate in trace.candidates:
        found, problem = files.look(candidate)
        if found is None:
            reason = problem or reason
        elif trace.sha256 is not None and found.sha256 != trace.sha256:
            reason = "mp4_differs_from_published"
        else:
            return found, None
    return None, reason


def _previous(result: AdoptedVideo, publication: str) -> dict[str, Any]:
    """What the store said before, only if the source now says something else."""
    before = result.previous_publication
    return {} if before is None or before == publication else {"previous_publication": before}


def _unmatched(record_: legacy.Publication) -> dict[str, Any]:
    name = record_.file
    return {
        "source": f"{legacy.PUBLISHED}#{record_.number}",
        "state": record_.state,
        "file": None if name is None or looks_secret(name) else name,
        "url": record_.url,
    }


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
    } | _previous(result, item.entry["publication"])


def _excluded(source: str, reason: str, field: str | None = None) -> dict[str, Any]:
    entry = {"source": source, "outcome": "excluded", "reason": reason}
    return entry if field is None else entry | {"field": field}


def _measurement_report(
    result: AdoptedMeasurements | None,
    rows: int,
    excluded: list[dict[str, Any]],
    invalid: list[dict[str, Any]],
    unknown: list[dict[str, Any]],
) -> dict[str, Any]:
    done = result or AdoptedMeasurements()
    rest = len(done.source_changed) + len(done.measured_by_mcc)
    return {
        "added": done.added,
        "unchanged": rows - done.added - rest if result else 0,
        "source_changed": list(done.source_changed),
        "removed_at_source": list(done.removed_at_source),
        "measured_by_mcc": list(done.measured_by_mcc),
        "excluded": excluded,
        "invalid": invalid,
        "unknown_fields": unknown,
    }


@dataclass(frozen=True)
class _Measured:
    results: tuple[AdoptedMeasurements, ...]
    # Cards whose measurements could not be written.
    failures: int


@dataclass(frozen=True)
class _Findings:
    """What the report says besides the videos that came in."""

    excluded: Sequence[Mapping[str, Any]]
    unused: list[str]
    unmatched: list[dict[str, Any]]
    # Fields of the routine that were left out.
    dropped: tuple[str, ...]
    failures: int
    measured: _Measured


def _report(
    source: str,
    project: AdoptedProject,
    seed: ProjectSeed,
    videos: list[dict[str, Any]],
    adopted: Sequence[AdoptedVideo],
    findings: _Findings,
    placed: Placed,
    dry_run: bool,
) -> CommandResult:
    measured = findings.measured
    changed = project.changed or placed.changed or any(v.changed for v in adopted)
    changed = changed or (not dry_run and any(r.added for r in measured.results))
    failures = findings.failures + placed.failures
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
        "files_without_card": findings.unused,
        "unmatched_publications": findings.unmatched,
        "dropped_fields": list(findings.dropped),
        "failures": failures,
        "knowledge": list(placed.entries),
        "summary": cards_of_brain.summary(placed.entries),
    }
    if dry_run:
        creates = list(project.creates)
        for video in videos:
            if video["outcome"] != "imported":
                continue
            creates.append(f"{video['folder']}/video.json")
            if video["mp4"]:
                creates.append(f"{video['folder']}/renders/v001.mp4")
            if video.get("measurements", {}).get("added"):
                account = seed.account.account_id
                creates.append(f"{video['folder']}/metrics/{account}.jsonl")
        creates += [
            k["destination"]
            for k in placed.entries
            # A video file has its own lines above.
            if k["outcome"] == "imported" and k["destination"].endswith(".md")
        ]
        data["plan"] = {"creates": creates}
    warnings = [
        WarningInfo(RECORD_EXCLUDED, f"{e['source']}: {e['reason']}.") for e in findings.excluded
    ]
    warnings += [
        WarningInfo(RECORD_EXCLUDED, f"{k['source']}: {k['reason']}.")
        for k in placed.entries
        if _is_problem(k)
    ]
    warnings += cards_of_brain.warnings(placed, seed.project_id)
    warnings += _measurement_warnings(videos)
    if failures:
        warnings.insert(
            0,
            WarningInfo(
                IMPORT_INCOMPLETE,
                f"La importación está incompleta: {failures} vídeo(s) o ficha(s) han fallado.",
            ),
        )
    warnings += [
        WarningInfo(
            PUBLICATION_CHANGED,
            f"{v['source']}: la publicación en el origen ha cambiado de "
            f"{v['previous_publication']} a {v['publication']}.",
        )
        for v in videos
        if "previous_publication" in v
    ]
    warnings += [
        WarningInfo(UNMATCHED_PUBLICATION, f"{u['source']}: publicación sin ficha.")
        for u in findings.unmatched
    ]
    dropped = [(legacy.ROUTINE, f) for f in findings.dropped]
    dropped += [(v["source"], f) for v in videos for f in v.get("dropped_fields", ())]
    warnings += [
        WarningInfo(FIELD_DROPPED, f"{where}: no se copia «{field}», parece una credencial.")
        for where, field in dropped
    ]
    synced = all(v.synced for v in adopted) and all(r.synced for r in measured.results)
    if not (project.synced and placed.synced and synced):
        warnings.append(
            WarningInfo("WRITE_NOT_SYNCED", "Algún cambio no se ha podido asegurar en disco.")
        )
    recorded = all(v.history_recorded for v in adopted) and all(
        r.history_recorded for r in measured.results
    )
    if not (project.history_recorded and recorded):
        warnings.append(
            WarningInfo("EVENT_NOT_RECORDED", "Algún cambio no se ha anotado en el historial.")
        )
    counts = {o: sum(v["outcome"] == o for v in videos) for o in {v["outcome"] for v in videos}}
    summary = ", ".join(f"{name}: {number}" for name, number in sorted(counts.items()))
    head = "Ensayo: no se ha escrito nada." if dry_run else "Importación terminada."
    lines = [head, f"Vídeos — {summary or 'ninguno'}."]
    lines += [f"{v['source']}: {v['outcome']} {v.get('reason') or ''}".rstrip() for v in videos]
    lines += [
        f"{k['source']}: {k['outcome']} {k['destination'] or k['reason']}" for k in placed.entries
    ]
    return CommandResult(data=data, text="\n".join(lines), warnings=tuple(warnings))


def _measurement_warnings(videos: Sequence[Mapping[str, Any]]) -> list[WarningInfo]:
    """One line per card and reason: what did not come in, or changed at the source."""
    warnings = []
    for video in videos:
        report, source = video.get("measurements"), video["source"]
        if report is None:
            continue
        for reason in dict.fromkeys(e["reason"] for e in report["excluded"]):
            number = sum(e["reason"] == reason for e in report["excluded"])
            message = f"{source} (mediciones): {reason} ({number})."
            warnings.append(WarningInfo(RECORD_EXCLUDED, message))
        if report["invalid"]:
            fields = ", ".join(sorted({i["field"] for i in report["invalid"]}))
            message = f"{source} (mediciones): invalid_value en {fields}; quedan en null."
            warnings.append(WarningInfo(RECORD_EXCLUDED, message))
        if report["unknown_fields"]:
            number = len(report["unknown_fields"])
            message = f"{source} (mediciones): unknown_field ({number}); no se copian."
            warnings.append(WarningInfo(RECORD_EXCLUDED, message))
        for age in report["measured_by_mcc"]:
            message = (
                f"{source} (mediciones): measured_by_mcc, día {age}; mcc ya tiene sus cifras "
                "y la antigua no se añade."
            )
            warnings.append(WarningInfo(RECORD_EXCLUDED, message))
        for field, said in (
            ("source_changed", "cambian en el origen"),
            ("removed_at_source", "ya no están en el origen"),
        ):
            if report[field]:
                message = (
                    f"{source}: {said} las mediciones de los días {report[field]}; "
                    "se conservan las guardadas."
                )
                warnings.append(WarningInfo(MEASUREMENT_CHANGED, message))
    return warnings


def _is_problem(entry: Mapping[str, Any]) -> bool:
    """Whether a file of `cerebro/` was left out and nothing else has warned of it."""
    name = entry["source"].removeprefix(f"{knowledge.ROOT}/")
    # The video files are warned of with the videos.
    if name.startswith(f"{knowledge.VIDEO_FOLDER}/") and name.endswith(".json"):
        return False
    expected = {reason for reason, _ in knowledge.REPLACED.values()}
    return entry["outcome"] == "excluded" and entry["reason"] not in expected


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
