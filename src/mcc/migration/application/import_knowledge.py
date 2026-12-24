"""The cards of `cerebro/`, each to its scope, and a line of report for every file.

`read` takes everything before the first write to the store; `place` writes what is new.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Protocol

from mcc.brain.api import AdoptedCard, CardSeed, CardType
from mcc.migration.application.source import LegacySource, Unreadable
from mcc.migration.domain import knowledge, legacy
from mcc.shared.api import CommandError
from mcc.shared.api import looks_secret_strict as looks_secret


class Brain(Protocol):
    def general_root(self) -> str | None:
        """The resolved `brain/` of the repository, or None if there is none."""
        ...

    def card(self, seed: CardSeed, write: bool, dry_run: bool) -> AdoptedCard: ...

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
    recorded: bool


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

    project_id: str
    handle: str
    niche: str | None
    # The legacy folder, as it may be named in a card.
    folders: tuple[str, ...]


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
    changed, failures, synced, recorded = False, 0, True, True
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
        if result.changed and seed.project_id is not None:
            recorded = brain.record(seed, request_id) and recorded
    entries.sort(key=lambda e: e["source"])
    return Placed(tuple(entries), changed, failures, synced, recorded)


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
        or knowledge.names_the_account(
            f"{item.name}\n{item.text}", target.handle, target.project_id, target.folders
        )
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
