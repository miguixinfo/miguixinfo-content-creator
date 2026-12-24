"""`brain new`: one card from its template, in the folder of its scope (E03-REQ-03)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from mcc.brain.application.cards import (
    CREDENTIAL,
    BadCard,
    CardCodec,
    VideoIds,
    card_invalid,
    read_card,
    with_videos,
)
from mcc.brain.domain.cards import STATES, Card, CardType, card_file, is_card_id
from mcc.shared.api import (
    ALREADY_EXISTS,
    BRAIN_NOT_FOUND,
    INVALID_IDENTIFIER,
    INVALID_TRANSITION,
    CommandError,
    CommandResult,
    looks_secret,
)
from mcc.workspace.api import TextStore, Written, sync_warnings

FIX_ARGUMENT = "Corrige el argumento y repite la orden; no se ha escrito nada."


class BrainFolders(Protocol):
    def general(self) -> TextStore:
        """`brain/` of the repository, which also holds the templates."""
        ...

    def project(self, project_id: str, writes: bool) -> TextStore: ...


@dataclass(frozen=True)
class NewCard:
    """What the order says. Repeating it is not a change, whenever it is repeated."""

    card_type: CardType
    card_id: str
    name: str
    summary: str
    # None for the general scope.
    project_id: str | None
    platform: str | None = None
    niche: str | None = None

    @property
    def scope(self) -> dict[str, str | None] | None:
        if self.card_type != CardType.LEARNING:
            return None
        return {"project_id": self.project_id, "platform": self.platform, "niche": self.niche}

    def header(self, today: date) -> dict[str, Any]:
        header: dict[str, Any] = {
            "schema_version": 1,
            "name": self.name,
            "status": STATES[self.card_type][0],
            "updated": today.isoformat(),
            "summary": self.summary,
        }
        return header if self.scope is None else header | {"scope": self.scope}

    def differences(self, card: Card) -> list[str]:
        scope = None
        if card.scope is not None:
            scope = {key: card.scope.get(key) for key in ("project_id", "platform", "niche")}
        pairs = {
            "name": (self.name, card.name),
            "summary": (self.summary, card.summary),
            "scope": (self.scope, scope),
        }
        return [field for field, (asked, found) in pairs.items() if asked != found]


@dataclass(frozen=True)
class NewCards:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]
    video_ids: VideoIds

    def create(self, new: NewCard, dry_run: bool) -> CommandResult:
        _check_identifiers(new)
        file = card_file(new.card_type, new.card_id, new.project_id is not None)
        project = "" if new.project_id is None else f"projects/{new.project_id}/"
        path = f"{project}brain/{file}"
        today = self.today()
        header = new.header(today)
        self._check_texts(new, header, path)

        repository = self.folders.general()
        folder = (
            repository
            if new.project_id is None
            else self.folders.project(new.project_id, writes=not dry_run)
        )
        existing = folder.read(file)
        written: list[Written] = []
        if existing is not None:
            card = with_videos(self._read(existing, path, new, today), self.video_ids)
            if fields := new.differences(card):
                raise CommandError(
                    ALREADY_EXISTS,
                    f"Ya existe la ficha «{path}» con otra cabecera.",
                    "Usa otro identificador o edita la ficha a mano.",
                    details={"path": path, "fields": fields},
                )
        else:
            if folder.archived:
                raise CommandError(
                    INVALID_TRANSITION,
                    f"El proyecto «{new.project_id}» está archivado: no admite fichas nuevas.",
                    "Crea la ficha en otro proyecto.",
                    details={"project_id": new.project_id},
                )
            content = self.codec.render(header, self._template(repository, new.card_type))
            # What the template brings is checked too, before anything is written.
            card = self._read(content, path, new, today)
            if dry_run:
                folder.check(file)
            else:
                written = [folder.write(file, content, None)]
        changed = any(write.changed for write in written)
        data: dict[str, Any] = {
            "changed": changed,
            "card": {
                "type": new.card_type.value,
                "name": card.name,
                "status": card.effective_status,
                "updated": card.updated.isoformat(),
                "summary": card.summary,
                "path": path,
            },
        }
        if dry_run:
            data["plan"] = {"creates": [] if existing is not None else [path]}
            text = f"Se crearía «{path}»." if existing is None else "No se crearía nada."
        else:
            text = f"Ficha «{path}» creada." if changed else f"«{path}» ya existía: no cambia."
        return CommandResult(data=data, text=text, warnings=sync_warnings(*written))

    def _check_texts(self, new: NewCard, header: dict[str, Any], path: str) -> None:
        for field, value in (("name", new.name), ("summary", new.summary)):
            if looks_secret(value):
                raise card_invalid(path, field, CREDENTIAL, FIX_ARGUMENT)
        try:
            self.codec.check(header)
        except BadCard as error:
            raise card_invalid(path, error.field, error.reason, FIX_ARGUMENT) from error

    def _read(self, content: bytes, path: str, new: NewCard, today: date) -> Card:
        return read_card(self.codec, content, path, new.card_type, new.project_id, today)

    def _template(self, repository: TextStore, card_type: CardType) -> str:
        name = f"templates/{card_type}.md"
        content = repository.read(name)
        try:
            if content is not None:
                return "\n" + content.decode("utf-8")
        except UnicodeDecodeError:
            pass
        raise CommandError(
            BRAIN_NOT_FOUND,
            f"Falta la plantilla «brain/{name}» o no es texto UTF-8.",
            "Recupérala del repositorio.",
            details={"path": f"brain/{name}"},
        )


def _check_identifiers(new: NewCard) -> None:
    values = {"card_id": new.card_id, "platform": new.platform, "niche": new.niche}
    for field, value in values.items():
        if value is None:
            continue
        # Never repeated: what is not an identifier could be anything.
        if looks_secret(value):
            raise card_invalid("brain", field, CREDENTIAL, FIX_ARGUMENT)
        if not is_card_id(value):
            raise CommandError(
                INVALID_IDENTIFIER,
                f"El valor de `{field}` no está en kebab-case.",
                "Usa minúsculas sin acentos, números y guiones sueltos, hasta 64 caracteres.",
                details={"field": field},
            )
