"""`mcc migrate export-registry`: the way back to the old system (story 5.10, part a).

The old register plus what `mcc` sent, in a new file that is not in the old folder. Every
line that is there stays as it is: one that the import left out counts too (INV-7).
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

from mcc.migration.application.import_legacy import register_of, routine_of
from mcc.migration.application.source import LegacySource
from mcc.migration.domain import legacy, registry
from mcc.publishing.api import SentPublication
from mcc.shared.api import LEGACY_SOURCE_INVALID, CommandError, CommandResult, WarningInfo
from mcc.workspace.api import AccountPublishing

STILL_ENABLED: Final = "ACCOUNT_STILL_ENABLED"
WITHOUT_FINGERPRINT: Final = "EXPORT_WITHOUT_FINGERPRINT"
QUEUE_PENDING: Final = "LEGACY_QUEUE_PENDING"


@dataclass(frozen=True)
class ExportOrder:
    folder: str
    project_id: str
    account_id: str
    # The file to write.
    target: str


class Destination(Protocol):
    def place(self, target: str, outside: Sequence[str]) -> str:
        """The resolved path; raises `OUTPUT_PATH_INVALID` if it is in one of `outside`."""
        ...

    def write(self, path: str, content: bytes) -> bool:
        """False if the same file is there. It never replaces another."""
        ...


@dataclass(frozen=True)
class ExportRegistry:
    account: Callable[[str], AccountPublishing]
    open_source: Callable[[str], LegacySource]
    # The folder of the content store.
    store: Callable[[], str]
    sent: Callable[[str], tuple[SentPublication, ...]]
    destination: Destination

    def run(self, order: ExportOrder) -> CommandResult:
        account = self.account(order.account_id)
        source = self.open_source(order.folder)
        # Before anything else of the source is read.
        path = self.destination.place(order.target, (source.root, self.store()))
        routine = routine_of(source, (order.project_id, order.account_id))
        lines = self._there(source)
        kept = len(lines)
        names, added, blind = set(), [], []
        for publication in self.sent(order.account_id):
            new = _line(publication)
            names.add(new["archivo"])
            shown = {
                "project_id": publication.project_id,
                "publication_id": publication.publication_id,
                "file": new["archivo"],
                "state": new["estado"],
            }
            if new["huella"] is None:
                blind.append(shown)
            if not registry.covered(new, lines):
                lines.append(new)
                added.append(shown)
        pending = self._pending(source, names, (routine.handle, routine.account_id))
        data = {
            "account_id": order.account_id,
            "path": path,
            "lines": len(lines),
            "kept": kept,
            "added": added,
            "without_fingerprint": blind,
            "queue_pending": pending,
        }
        changed = self.destination.write(path, _dump(lines))
        text = f"{path}: {kept} líneas del registro antiguo y {len(added)} de mcc."
        return CommandResult(
            {"changed": changed, **data}, text, warnings=_warnings(account, blind, pending)
        )

    def _there(self, source: LegacySource) -> list[dict[str, Any]]:
        """The lines of the old register. Without one, what `mcc` sent is all that is known."""
        lines: list[dict[str, Any]] = []
        for number, raw, _ in register_of(source, legacy.PUBLISHED, lambda item: item, []):
            if not isinstance(raw, dict):
                raise CommandError(
                    LEGACY_SOURCE_INVALID,
                    f"La línea {number} de {legacy.PUBLISHED} no es un registro.",
                    "Corrígela a mano en la carpeta antigua; mcc no la cambia.",
                    details={"path": legacy.PUBLISHED, "reason": "invalid_record"},
                )
            lines.append({"huella": None} | raw)
        return lines

    def _pending(
        self, source: LegacySource, names: set[str], account: tuple[str, str]
    ) -> list[dict[str, Any]]:
        """What the old queue would still try, though it went out: it stops what is behind."""
        return [
            {"card": entry.card, "scheduled": entry.when}
            for _, raw, entry in register_of(source, legacy.QUEUE, legacy.queue_entry, [])
            if not entry.published
            and not legacy.of_another_account(raw, *account)
            and names & {f"{entry.card}.mp4", (entry.video or "").rsplit("/", 1)[-1]}
        ]


def _line(publication: SentPublication) -> dict[str, Any]:
    return registry.line(
        sha256=publication.sha256,
        file=registry.file_name(publication.folder),
        container=publication.remote_handle,
        certain=publication.certain,
        at=publication.at,
        day_only=publication.time_unknown,
        post_id=publication.post_id,
        url=publication.url,
    )


def _dump(lines: Sequence[dict[str, Any]]) -> bytes:
    """As the old publisher writes it."""
    try:
        return json.dumps(lines, ensure_ascii=False, indent=1).encode("utf-8")
    except UnicodeEncodeError as error:
        raise CommandError(
            LEGACY_SOURCE_INVALID,
            f"{legacy.PUBLISHED} tiene un texto que no se puede escribir.",
            "Corrígelo a mano en la carpeta antigua; mcc no lo cambia.",
            details={"path": legacy.PUBLISHED, "reason": "not_utf8"},
        ) from error


def _warnings(
    account: AccountPublishing, blind: Sequence[object], pending: Sequence[object]
) -> tuple[WarningInfo, ...]:
    found = []
    if account.enabled:
        found.append(
            WarningInfo(
                STILL_ENABLED,
                "La cuenta sigue encendida: lo que mcc publique después no estará en el archivo.",
            )
        )
    if blind:
        found.append(
            WarningInfo(
                WITHOUT_FINGERPRINT,
                f"{len(blind)} publicaciones no tienen huella: el sistema antiguo no reconocería "
                "su vídeo.",
            )
        )
    if pending:
        found.append(
            WarningInfo(
                QUEUE_PENDING,
                f"{len(pending)} vídeos ya enviados siguen sin enlace en {legacy.QUEUE}: ponlo "
                "antes de quitar la pausa.",
            )
        )
    return tuple(found)
