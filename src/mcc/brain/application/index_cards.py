"""`brain index`: check the cards of a scope, list them and write `INDEX.md` (E03-REQ-03.5).

A card that cannot be read or is not valid is reported and left out; the rest goes on. No
card is ever written, nor is the index of an archived project.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Any

from mcc.brain.application.cards import (
    CREDENTIAL,
    CardCodec,
    VideoIds,
    card_invalid,
    read_card,
    with_videos,
)
from mcc.brain.application.new_card import BrainFolders
from mcc.brain.domain.cards import Card, is_card_id, is_stale
from mcc.brain.domain.figures import has_unsourced_figure, unsourced_lines
from mcc.brain.domain.index import GROUPS, TEMPLATES, Entry, render, row, type_of
from mcc.shared.api import (
    CARD_INVALID,
    PATH_OUTSIDE_PROJECT,
    REDACTED,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
)
from mcc.workspace.api import TextStore, Written, sync_warnings

INDEX = "INDEX.md"
STALE_CARD = "STALE_CARD"
INDEX_NOT_REFRESHED = "INDEX_NOT_REFRESHED"
UNBACKED_GRADE = "UNBACKED_GRADE"
# A path whose every part is an identifier says nothing that its card wrote.
PLAIN_PATH = re.compile(r"(?:[a-z0-9-]+/)*[a-z0-9-]+(?:\.md)?")


@dataclass(frozen=True)
class IndexCards:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]
    video_ids: VideoIds

    def index(self, project_id: str | None, dry_run: bool) -> CommandResult:
        folder = (
            self.folders.general()
            if project_id is None
            else self.folders.project(project_id, writes=not dry_run)
        )
        base = "brain/" if project_id is None else f"projects/{project_id}/brain/"
        path = base + INDEX
        # Refuses a `brain/` or an index that leads elsewhere, before anything is read.
        folder.check(INDEX)
        # Read before the cards: whoever writes it meanwhile is not overwritten.
        previous = folder.read(INDEX)
        entries, rows, failures = scan_scope(
            self.codec, folder, project_id, base, self.today(), self.video_ids
        )
        content = render(rows, project_id).encode("utf-8")
        outdated = content != previous

        written: list[Written] = []
        if outdated and not dry_run and not folder.archived:
            written = [folder.write(INDEX, content, previous)]
        items = [_item(entry, base) for entry in entries]
        data: dict[str, Any] = {
            "changed": any(write.changed for write in written),
            "path": path,
            "items": items,
            "invalid": [
                {"path": failure.details["path"], "field": failure.details.get("field")}
                | {"code": failure.code, "message": failure.message}
                for failure in failures
            ],
        }
        if dry_run:
            data["plan"] = {"writes": [path] if outdated else []}

        warnings = tuple(stale_warning(entry, base) for entry in entries if entry.stale)
        warnings += tuple(
            unbacked_warning(entry, base)
            for entry in entries
            if entry.card.effective_status != entry.card.status
        )
        # An archived project is only listed: time alone must not make the order fail.
        if folder.archived:
            if dry_run:
                data["plan"] = {"writes": []}
            if outdated:
                warnings += (_archived_warning(path),)
        lines = [f"{item['path']} ({item['status']}): {item['summary']}" for item in items]
        lines += [warning.message for warning in warnings]
        lines += [failure.message for failure in failures]
        text = "\n".join(lines) or "No hay fichas."

        if failures:
            first = failures[0]
            raise CommandError(
                first.code,
                first.message,
                first.hint,
                details=first.details,
                data=data,
                text=text,
            )
        return CommandResult(data=data, text=text, warnings=(*warnings, *sync_warnings(*written)))


def scan_scope(
    codec: CardCodec,
    folder: TextStore,
    project_id: str | None,
    base: str,
    today: date,
    video_ids: VideoIds,
    groups: tuple[str, ...] = GROUPS,
) -> tuple[list[Entry], list[str], list[CommandError]]:
    """The valid cards of `groups` by path, their rows and what is wrong with the others."""
    found: list[tuple[Entry, str]] = []
    failures: list[CommandError] = []
    files: list[str] = []
    for group in groups:
        try:
            files += folder.names(group)
            for name in folder.others(group):
                # The folders of cards are gone through on their own.
                if group or name not in (*GROUPS, TEMPLATES):
                    failures.append(_unknown(name, base))
        except CommandError as error:
            failures.append(_at(error, base + group))
    video_ids = cache(video_ids)
    for file in sorted(files):
        try:
            entry = _entry(codec, folder, file, project_id, base, today, video_ids)
            if entry is None:
                continue
            line = row(entry)
            # What the escapes make of a text is looked at too.
            if looks_secret(line):
                raise card_invalid(base + file, "summary", CREDENTIAL)
            found.append((entry, line))
        except CommandError as error:
            failures.append(error)
    return [entry for entry, _ in found], [line for _, line in found], failures


def _entry(
    codec: CardCodec,
    folder: TextStore,
    file: str,
    project_id: str | None,
    base: str,
    today: date,
    video_ids: VideoIds,
) -> Entry | None:
    """None if the file is gone since it was listed."""
    path = base + file
    # A name is shown in every answer, so it is looked at first.
    if looks_secret(file):
        raise _secret_name(file, base)
    if not file.endswith(".md"):
        raise card_invalid(path, None, "la extensión no es `.md` en minúsculas")
    card_type = type_of(file, project_id is not None)
    if card_type is None:
        raise card_invalid(path, None, "no está en la carpeta de su tipo en este ámbito")
    if not is_card_id(file.rpartition("/")[2].removesuffix(".md")):
        raise card_invalid(path, None, "el nombre del archivo no está en kebab-case")
    try:
        content = folder.read(file)
    except CommandError as error:
        raise _at(error, path) from error
    if content is None:
        return None
    card = read_card(codec, content, path, card_type, project_id, today)
    card = with_videos(card, video_ids)
    return Entry(
        file,
        card,
        is_stale(card.card_type, card.updated, card.expires_after_days, today),
        _estimates(card),
    )


def _estimates(card: Card) -> tuple[int, ...]:
    summary = [card.summary_line] if has_unsourced_figure(card.summary) else []
    return (*summary, *unsourced_lines(card.body, card.first_body_line))


def _at(error: CommandError, path: str) -> CommandError:
    """What the folder refused, named as the rest of the answer names it.

    Only the two codes of the contract come out: whatever else the folder says is a card
    that cannot be read.
    """
    message, details = f"No se puede leer «{path}».", {"path": path}
    if error.code == PATH_OUTSIDE_PROJECT:
        hint = "Quita lo que ocupa ese nombre; mcc no lo ha seguido ni cambiado."
        return CommandError(PATH_OUTSIDE_PROJECT, message, hint, details=details)
    hint = error.hint
    if error.code != CARD_INVALID:
        hint = "Revisa los permisos de ese archivo o carpeta."
    return CommandError(CARD_INVALID, message, hint, details=details)


def _secret_name(name: str, base: str) -> CommandError:
    hidden = f"{base}{name.rpartition('/')[0]}/{REDACTED}".replace("//", "/")
    return card_invalid(hidden, None, "su nombre " + CREDENTIAL)


def _unknown(name: str, base: str) -> CommandError:
    """A folder or link where no card goes: what it holds would be lost in silence."""
    if looks_secret(name):
        return _secret_name(name, base)
    return card_invalid(
        base + name, None, "no es una carpeta de fichas: lo que hay dentro no se lee"
    )


def _item(entry: Entry, base: str) -> dict[str, Any]:
    card = entry.card
    declared = {} if card.effective_status == card.status else {"declared_status": card.status}
    return declared | {
        "type": card.card_type.value,
        "name": card.name,
        "status": card.effective_status,
        "updated": card.updated.isoformat(),
        "summary": card.summary,
        "path": base + entry.file,
        "stale": entry.stale,
        "estimates": list(entry.estimates),
    }


def _archived_warning(path: str) -> WarningInfo:
    message = f"«{path}» no se ha actualizado: el proyecto está archivado."
    return WarningInfo(INDEX_NOT_REFRESHED, message)


def unbacked_warning(entry: Entry, base: str) -> WarningInfo:
    """E03-REQ-10.9. A name that is no identifier could be any text, so it is not said."""
    path = base + entry.file
    what = f"«{path}»" if PLAIN_PATH.fullmatch(path) else f"un aprendizaje de «{base}»"
    why = " (evidence_video_missing)" if entry.card.videos_missing else ""
    message = (
        f"El grado de {what} no tiene pruebas que lo sostengan: cuenta como `hipotesis`{why}. "
        "Cámbialo con `mcc brain grade`."
    )
    return WarningInfo(UNBACKED_GRADE, message)


def stale_warning(entry: Entry, base: str) -> WarningInfo:
    updated = entry.card.updated.isoformat()
    message = f"«{base}{entry.file}» pide revisión: sus datos son del {updated}."
    return WarningInfo(STALE_CARD, message)
