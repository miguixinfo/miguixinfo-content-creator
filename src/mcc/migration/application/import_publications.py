"""The queue, what was published and the spare video, as publications (story 5.7).

It runs after the videos are in the store. Everything is read from the source; what is
written goes through the facades, one whole document at a time.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from mcc.migration.application.source import FoundFile, LegacySource, Unreadable
from mcc.migration.domain import legacy, queue
from mcc.publishing.api import Adopted, Legacy, text_problem
from mcc.shared.api import CommandError
from mcc.workspace.adoption_api import StoredVideo

# What leaves a video of the source without its place in the register of `mcc`.
_HELD = ("created", "updated", "unchanged", "kept_changed", "kept_sent")


class Publications(Protocol):
    def adopt(
        self,
        project_id: str,
        video_id: str,
        account_id: str,
        seed: Legacy,
        request_id: str,
        dry_run: bool,
    ) -> Adopted: ...

    def recorded(self, account_id: str) -> tuple[tuple[str, str, str], ...]:
        """(project, video, sha256) of what the account sent or has scheduled."""
        ...

    def limits(self, path: str, caption: str) -> tuple[tuple[str, ...] | None, float | None]: ...


@dataclass(frozen=True)
class Video:
    """One video of the source and where it is, or would be, in the store."""

    stem: str
    source: str
    # None in the dry run of a video that is not there yet.
    stored: StoredVideo | None
    # The state it has, or would have.
    status: str
    folder: str
    card_day: str | None
    trace: legacy.Trace
    mp4: FoundFile | None


@dataclass
class Imported:
    entries: list[dict[str, Any]] = field(default_factory=list)
    results: list[Adopted] = field(default_factory=list)
    creates: list[str] = field(default_factory=list)
    # (project, video, sha256) of what it wrote as sent or scheduled.
    taken: list[tuple[str, str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class ImportPublications:
    publications: Publications
    now: Callable[[], datetime]

    def run(
        self,
        source: LegacySource,
        project_id: str,
        account_id: str,
        videos: Sequence[Video],
        queued: Sequence[legacy.QueueEntry],
        published: Sequence[legacy.Publication],
        recorded: Sequence[tuple[str, str, str]],
        # Whether the standing authorization of the account is in force in `mcc`.
        authorized: bool,
        # Without the register nothing says that a pending one did not go out.
        register_missing: bool,
        request_id: str,
        dry_run: bool,
    ) -> Imported:
        done = Imported()
        now = self.now()
        # What went out first, then what waits, by its time: the order decides which of two
        # pending entries of one file is the duplicate.
        taken = {(p, v, sha) for p, v, sha in recorded}
        planned: list[tuple[tuple[int, str, str], Video, Legacy, list[str]]] = []
        for video in videos:
            entries = [e for e in queued if e.card == video.stem]
            records = [p for p in published if p.number in video.trace.records]
            mixed: list[str] = []
            if any(e.foreign for e in entries) or any(r.foreign for r in records):
                mixed = ["unknown_account"]
                entries = [e for e in entries if not e.foreign]
                records = [r for r in records if not r.foreign]
                # A send of this account is recorded whatever else the lines say.
                gone = video.trace.publication in ("published", "sent_unknown")
                if not (gone and (records or any(e.published for e in entries))):
                    done.entries.append(_entry(video, "excluded", mixed))
                    continue
                video = replace(video, trace=_own(video.trace, entries, records))
            if video.trace.publication in ("published", "sent_unknown"):
                seed, reasons = self._sent(source, video, entries, records, now)
                reasons += mixed
                order = 0
            else:
                seed, reasons = self._pending(source, video, entries, now)
                order = 1
                if seed.state == "scheduled" and not authorized:
                    seed = replace(seed, state="draft", scheduled_at=None)
                    reasons = [*reasons, "not_authorized"]
                if seed.state == "scheduled" and register_missing:
                    seed = replace(seed, state="draft", scheduled_at=None)
                    reasons = [*reasons, "register_missing"]
            key = (order, seed.scheduled_at or "9", video.source)
            planned.append((key, video, seed, reasons))
        for _, video, seed, reasons in sorted(planned, key=lambda item: item[0]):
            video_id = None if video.stored is None else video.stored.video_id
            own = (project_id, video_id)
            if seed.state == "scheduled" and any(
                sha == seed.sha256 and (p, v) != own for p, v, sha in taken
            ):
                seed = replace(seed, state="draft", scheduled_at=None)
                reasons = [*reasons, "duplicate_file"]
            if seed.state != "draft" and seed.sha256 is not None:
                taken.add((project_id, video_id or video.folder, seed.sha256))
                done.taken.append((project_id, video_id or video.folder, seed.sha256))
            try:
                if video_id is None:
                    result = _planned(seed)
                else:
                    result = self.publications.adopt(
                        project_id, video_id, account_id, seed, request_id, dry_run
                    )
            except CommandError as error:
                done.entries.append(_entry(video, "failed", [*reasons, error.code]))
                continue
            done.results.append(result)
            # It names its file, or Miguel said that it does not matter.
            if result.identified:
                reasons = [r for r in reasons if r != "no_fingerprint"]
            if result.outcome == "absent":
                if not reasons:
                    continue
            elif result.outcome == "created":
                done.creates.append(f"{video.folder}/publications/{account_id}.json")
            entry = _entry(video, result.outcome, reasons)
            entry["status"] = result.status
            entry["publication_id"] = result.publication_id
            done.entries.append(entry)
        done.entries.sort(key=lambda e: e["source"])
        return done

    def _sent(
        self,
        source: LegacySource,
        video: Video,
        entries: Sequence[legacy.QueueEntry],
        records: Sequence[legacy.Publication],
        now: datetime,
    ) -> tuple[Legacy, list[str]]:
        found = None if video.mp4 is None else video.mp4.sha256
        facts = queue.sent(video.trace, records, video.card_day, found)
        reasons = list(facts.reasons)
        reasons += ["extra_fingerprint"] * bool(facts.other_prints)
        reasons += ["broken_fingerprint"] * any(r.broken_print for r in records)
        # A text is only known if every line of the queue says the same one.
        entry, conflict = queue.pending_entry(entries)
        caption, scheduled = None, None
        if entry is not None and conflict is None:
            caption, problem = text_of(source, entry.text)
            reasons += [problem] if problem else []
            moment = queue.instant(entry.when)
            scheduled = None if moment is None else moment.isoformat()
        else:
            reasons.append(conflict or "text_unknown")
        state = "published" if video.trace.publication == "published" else "sending"
        seed = Legacy(
            state=state,
            render_id=_render_of(video, facts.sha256),
            sha256=facts.sha256,
            caption=caption,
            scheduled_at=scheduled,
            post_id=facts.post_id,
            url=facts.url,
            published_at=facts.published_at,
            time_unknown=facts.time_unknown,
            remote_handle=facts.remote_handle,
            seen_at=scheduled
            or now.astimezone(ZoneInfo(legacy.TIMEZONE)).isoformat("T", "seconds"),
        )
        return seed, reasons

    def _pending(
        self,
        source: LegacySource,
        video: Video,
        entries: Sequence[legacy.QueueEntry],
        now: datetime,
    ) -> tuple[Legacy, list[str]]:
        reserve = queue.RESERVE.fullmatch(video.stem) is not None
        entry, conflict = queue.pending_entry(entries)
        if entry is None and not reserve:
            return Legacy(state="absent"), []
        reasons: list[str] = [conflict] if conflict else []
        texts = (entry.text,) if entry is not None else queue.text_files(video.stem)
        for written in texts:
            caption, problem = text_of(source, written)
            if problem != "missing_text":
                break
        reasons += [problem] if problem else []
        scheduled = None
        if entry is not None:
            scheduled, late = queue.time_reason(entry.when, now)
            reasons += [late] if late else []
        # E05-REQ-01.4: without its file it is a draft that names none, so nothing sends it.
        if video.mp4 is None:
            return Legacy(state="draft", caption=caption), [*reasons, "no_video_file"]
        if entry is not None and entry.video not in (None, video.mp4.path):
            reasons.append("queued_video_missing")
        render = _render_of(video, video.mp4.sha256)
        if video.stored is not None and render is None:
            return Legacy(state="draft", caption=caption), [*reasons, "video_changed"]
        approved = (render, video.mp4.sha256)
        if video.status != "approved" or (
            video.stored is not None and video.stored.approved != approved
        ):
            reasons.append("not_approved")
        broken, _ = self.publications.limits(f"{source.root}/{video.mp4.path}", caption or "")
        if broken is None:
            reasons.append("not_measured")
        else:
            reasons += [f"limit:{rule}" for rule in broken if caption or rule != "caption_empty"]
        state = "draft" if reasons or entry is None else "scheduled"
        seed = Legacy(
            state=state,
            render_id=render or "planned",
            sha256=video.mp4.sha256,
            caption=caption,
            scheduled_at=scheduled if state == "scheduled" else None,
        )
        return seed, reasons


def _own(
    trace: legacy.Trace,
    entries: Sequence[legacy.QueueEntry],
    records: Sequence[legacy.Publication],
) -> legacy.Trace:
    """The trace without what the lines of another account say."""
    out = any(e.published for e in entries) or any(r.state == "publicado" for r in records)
    links = [*(e.url for e in entries), *(r.url for r in records)]
    return replace(
        trace,
        publication="published" if out else "sent_unknown",
        url=next((link for link in links if link), None),
        records=tuple(r.number for r in records),
    )


def _render_of(video: Video, sha256: str | None) -> str | None:
    renders = () if video.stored is None else video.stored.renders
    return next((render for render, found in reversed(renders) if found == sha256), None)


def text_of(source: LegacySource, path: str | None) -> tuple[str | None, str | None]:
    """The text of a publication, or why it cannot be taken. It is never repeated."""
    if path is None:
        return None, "missing_text"
    parts = path.split("/")
    if path.startswith("/") or ".." in parts:
        return None, "text_outside_source"
    try:
        text = source.text(path)
    except Unreadable as error:
        return None, f"text_{error.reason}"
    if text is None:
        return None, "missing_text"
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return None, "missing_text"
    if text_problem(text):
        return None, "text_not_storable"
    return text, None


def _planned(seed: Legacy) -> Adopted:
    """The dry run of a video that is not in the store yet: its publication would be new."""
    states = {"published": "published", "sending": "publishing"}
    if seed.state == "absent":
        return Adopted("absent", None, None)
    state = states.get(seed.state, seed.state)
    return Adopted("created", state, None, identified=seed.sha256 is not None)


def _entry(video: Video, outcome: str, reasons: Sequence[str]) -> dict[str, Any]:
    return {
        "source": video.source,
        "outcome": outcome,
        "status": None,
        "publication_id": None,
        "reasons": sorted(set(reasons)),
    }


def complete(states: Mapping[str, str], entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """The videos of the source that went out or wait and have no publication (E05-REQ-01.9).

    `states` says for each, by its source, what the old system did with it.
    """
    held = {e["source"] for e in entries if e["outcome"] in _HELD}
    return sorted(s for s, state in states.items() if state != "none" and s not in held)
