"""The cards of `cerebro/`, each to its scope, and a line of report for every file.

`read` takes everything before the first write to the store; `place` writes what is new.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Protocol

from mcc.brain.api import AdoptedCard, CardSeed, CardType
from mcc.migration.application.source import LegacySource, Unreadable
from mcc.migration.domain import knowledge, legacy
from mcc.shared.api import CommandError, WarningInfo
from mcc.shared.api import looks_secret_strict as looks_secret

CARD_MOVED_SCOPE = "CARD_MOVED_SCOPE"
SOURCE_MISSING = "SOURCE_MISSING"
INDEX_OUTDATED = "INDEX_OUTDATED"
EXPECTED_EXCLUSIONS = "EXPECTED_EXCLUSIONS"
EVENT_NOT_RECORDED = "EVENT_NOT_RECORDED"

# What an imported card may say it comes from; a header is data and may say anything.
_ORIGIN = re.compile(
    rf"{knowledge.ROOT}/((?:{'|'.join(knowledge.CARD_FOLDERS)})/[a-z0-9]+(?:-[a-z0-9]+)*\.md)"
)


class Brain(Protocol):
    def general_root(self) -> str | None:
        """The resolved `brain/` of the repository, or None if there is none."""
        ...

    def card(self, seed: CardSeed, write: bool, dry_run: bool) -> AdoptedCard: ...

    def imported(self, project_id: str | None) -> list[tuple[str, str]]:
        """The imported cards of a scope: the source each names and where it is."""
        ...

    def record(self, seed: CardSeed, request_id: str) -> bool:
        """Note in the history a card of a project; False if it could not."""
        ...


@dataclass(frozen=True)
class Found:
    """One file or folder of the source: a card read, or the line that reports it."""

    # Inside `cerebro/`, as the report says it.
    name: str
    entry: Mapping[str, Any] | None = None
    card: knowledge.LegacyCard | None = None
    text: str = ""
    sha256: str = ""


@dataclass(frozen=True)
class Placed:
    """The report of the knowledge and what it took."""

    entries: tuple[dict[str, Any], ...]
    changed: bool
    failures: int
    synced: bool
    # The sources of the cards that came in and are not in the history.
    unrecorded: tuple[str, ...] = ()
    # Scopes where a card was written: None is the general one.
    written: frozenset[str | None] = frozenset()


def read(source: LegacySource) -> list[Found]:
    """`cerebro/` and its known folders, one level each. Nothing else is opened."""
    found: list[Found] = []
    for name, kind in _listed(source, "", found):
        if kind == "folder" and name in knowledge.FOLDERS:
            for inner, inner_kind in _listed(source, name, found):
                found.append(_file(source, f"{name}/{inner}", inner_kind))
        elif kind == "outside" and name in knowledge.FOLDERS:
            found.append(_line(f"{name}/", "outside_source"))
        else:
            found.append(_file(source, name, kind))
    return found


def _listed(source: LegacySource, folder: str, found: list[Found]) -> list[tuple[str, str]]:
    path = f"{knowledge.ROOT}/{folder}".rstrip("/")
    try:
        return source.entries(path)
    except Unreadable as error:
        found.append(_line(f"{folder}/", error.reason))
        return []


def _line(
    name: str, reason: str, field: str | None = None, replaced_by: str | None = None
) -> Found:
    entry: dict[str, Any] = {
        "source": f"{knowledge.ROOT}/{name}",
        "outcome": "excluded",
        "destination": None,
        "reason": reason,
    }
    if field is not None:
        entry["field"] = field
    if replaced_by is not None:
        entry["replaced_by"] = replaced_by
    return Found(name, entry)


def _file(source: LegacySource, name: str, kind: str) -> Found:
    folder, _, file = name.rpartition("/")
    # A file name can hold a secret too; video files are numbered as their report does.
    hidden = looks_secret(file)
    if folder == knowledge.VIDEO_FOLDER and file.endswith(".json"):
        # Its line comes from the report of the videos.
        return Found(name)
    if kind == "folder":
        return _line(f"{'#' if hidden else name}/", "unknown_folder")
    if hidden:
        return _line(f"{folder}/#".lstrip("/"), "secret_like_name")
    if name in knowledge.REPLACED:
        reason, replaced_by = knowledge.REPLACED[name]
        return _line(name, reason, replaced_by=replaced_by)
    if folder not in knowledge.CARD_FOLDERS or not file.endswith(".md"):
        return _line(name, "unknown_file")
    if kind == "outside":
        return _line(name, "outside_source")
    try:
        text = source.text(f"{knowledge.ROOT}/{name}")
        if text is None:
            return _line(name, "broken_link")
        card = knowledge.card(text, folder == knowledge.LEARNINGS)
    except Unreadable as error:
        return _line(name, error.reason)
    except knowledge.Refused as error:
        return _line(name, error.reason, error.field)
    return Found(name, None, card, text, hashlib.sha256(text.encode("utf-8")).hexdigest())


@dataclass(frozen=True)
class Target:
    """The project that is being imported, as far as the cards care."""

    niche: str | None
    marks: knowledge.Marks

    @property
    def project_id(self) -> str:
        return self.marks.project_id


def place(
    brain: Brain,
    found: Sequence[Found],
    target: Target,
    videos: Sequence[Mapping[str, Any]],
    card_names: Sequence[str],
    request_id: str,
    *,
    with_general: bool,
    dry_run: bool,
) -> Placed:
    """`videos` is the report of the videos and `card_names` the names they were read from."""
    entries: list[dict[str, Any]] = []
    changed, failures, synced = False, 0, True
    unrecorded: list[str] = []
    written: set[str | None] = set()
    # What earlier runs left in each scope, read before this one writes.
    own, general = brain.imported(target.project_id), brain.imported(None)
    reported = {v["source"]: v for v in videos}
    for item in found:
        if item.card is None:
            if item.entry is not None:
                entries.append(dict(item.entry))
            elif (line := _video(item.name, reported, card_names)) is not None:
                entries.append(line)
            continue
        source = f"{knowledge.ROOT}/{item.name}"
        seed = _seed(item, item.card, target)
        # A card never gets a second copy in the other scope: a human decides which stays.
        other = general if seed is None or seed.project_id is not None else own
        elsewhere = next((path for origin, path in other if origin == source), None)
        if elsewhere is not None:
            entries.append(
                {
                    "source": source,
                    "outcome": "source_changed",
                    "destination": None if seed is None else seed.path,
                    "reason": "moved_scope",
                    "existing_at": elsewhere,
                }
            )
            continue
        if seed is None:
            entries.append(dict(_line(item.name, "no_place_in_scope").entry or {}))
            continue
        write = seed.project_id is not None or with_general
        try:
            result = brain.card(seed, write, dry_run)
        except CommandError as error:
            # Only the code: a message may repeat what the card holds.
            failures += 1
            result = AdoptedCard("excluded", seed.path, error.code)
        outcome, reason = result.outcome, result.reason
        if outcome == "pending":
            outcome = reason = "pending_general"
        entry: dict[str, Any] = {
            "source": source,
            "outcome": outcome,
            "destination": None if outcome == "excluded" else result.path,
            "reason": reason,
        }
        if result.field is not None:
            entry["field"] = _legacy_field(result.field)
        entries.append(entry)
        changed = changed or result.changed
        synced = synced and result.synced
        if result.changed:
            written.add(seed.project_id)
            if seed.project_id is not None and not _recorded(brain, seed, request_id):
                unrecorded.append(source)
    entries += _missing(found, [*own, *general])
    entries.sort(key=lambda e: e["source"])
    return Placed(tuple(entries), changed, failures, synced, tuple(unrecorded), frozenset(written))


def _recorded(brain: Brain, seed: CardSeed, request_id: str) -> bool:
    """The card is already written: a failure here may not take the report with it."""
    try:
        return brain.record(seed, request_id)
    except CommandError:
        return False


def _missing(found: Sequence[Found], imported: Sequence[tuple[str, str]]) -> list[dict[str, Any]]:
    """The imported cards whose source is gone. They are only said, never removed."""
    names = {item.name for item in found}
    # What is in a folder that could not be opened is not known to be gone.
    closed = tuple(f"{folder}/" for folder in knowledge.CARD_FOLDERS if f"{folder}/" in names)
    entries = []
    for origin, path in imported:
        match = _ORIGIN.fullmatch(origin)
        if match is None or looks_secret(origin.rpartition("/")[2]):
            continue
        name = match[1]
        if name in names or name.startswith(closed) or "/" in names:
            continue
        entries.append(
            {
                "source": origin,
                "outcome": "source_missing",
                "destination": path,
                "reason": "source_missing",
            }
        )
    return entries


def summary(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """How many files had each outcome and reason."""
    counted = Counter((e["outcome"], e["reason"]) for e in entries)
    ordered = sorted(counted.items(), key=lambda item: (item[0][0], item[0][1] or ""))
    return [
        {"outcome": outcome, "reason": reason, "count": count}
        for (outcome, reason), count in ordered
    ]


def warnings(placed: Placed, project_id: str) -> list[WarningInfo]:
    """What whoever reads the report has to act on or know about."""
    said = []
    for entry in placed.entries:
        if entry["reason"] == "moved_scope":
            wanted = entry["destination"] or "ninguno"
            said.append(
                WarningInfo(
                    CARD_MOVED_SCOPE,
                    f"{entry['source']}: ya está en «{entry['existing_at']}» y ahora le tocaría "
                    f"«{wanted}». No se ha copiado: decide cuál queda.",
                )
            )
        elif entry["outcome"] == "source_missing":
            said.append(
                WarningInfo(
                    SOURCE_MISSING,
                    f"{entry['source']}: ya no está en el origen; "
                    f"«{entry['destination']}» se conserva.",
                )
            )
    said += [
        WarningInfo(EVENT_NOT_RECORDED, f"{source}: la ficha no se ha anotado en el historial.")
        for source in placed.unrecorded
    ]
    for scope, folder, flag in (
        (project_id, f"projects/{project_id}/brain/", f"--project {project_id}"),
        (None, "brain/", "--general"),
    ):
        if scope in placed.written:
            said.append(
                WarningInfo(
                    INDEX_OUTDATED,
                    f"El INDEX.md de {folder} está atrasado: ejecuta `mcc brain index {flag}`.",
                )
            )
    expected = {reason for reason, _ in knowledge.REPLACED.values()}
    dropped = Counter(e["reason"] for e in placed.entries if e["reason"] in expected)
    if dropped:
        listed = ", ".join(f"{reason} ({count})" for reason, count in sorted(dropped.items()))
        said.append(
            WarningInfo(
                EXPECTED_EXCLUSIONS, f"No entran porque otra cosa hace su trabajo: {listed}."
            )
        )
    return said


def _legacy_field(field: str) -> str:
    return next((old for old, new in knowledge.FIELDS.items() if new == field), field)


def _seed(item: Found, card: knowledge.LegacyCard, target: Target) -> CardSeed | None:
    """None if the card is about the project and a project has no place for it."""
    folder, _, file = item.name.rpartition("/")
    card_id = file.removesuffix(".md")
    card_type = CardType(knowledge.CARD_FOLDERS[folder])
    if item.name == knowledge.VOICE_FILE:
        card_type = CardType.VOICE
    active = card_type == CardType.NICHE and card_id == target.niche
    own = (
        active
        or card_type in (CardType.LEARNING, CardType.VOICE)
        or knowledge.names_the_account(f"{item.name}\n{item.text}", target.marks)
    )
    # A project keeps one niche, which is its own.
    if own and card_type == CardType.NICHE and not active:
        return None
    return CardSeed(
        card_type,
        card_id,
        target.project_id if own else None,
        card.name,
        card.status,
        card.updated,
        card.summary,
        card.body,
        f"{knowledge.ROOT}/{item.name}",
        item.sha256,
        card.platform,
        card.niche,
    )


def _video(
    name: str, reported: Mapping[str, Mapping[str, Any]], card_names: Sequence[str]
) -> dict[str, Any] | None:
    """The line of a video file: the folder of its video is its destination."""
    file = PurePosixPath(name).name
    shown = file
    if looks_secret(file) and file in card_names:
        shown = f"#{card_names.index(file)}"
    source = f"{legacy.CARDS}/{shown}"
    video = reported.get(source)
    if video is None:
        return None
    entry: dict[str, Any] = {
        "source": source,
        "outcome": video["outcome"],
        "destination": video.get("folder"),
        "reason": video.get("reason"),
    }
    if video.get("folder") is not None:
        entry["not_copied"] = list(knowledge.NOT_COPIED)
    return entry
