"""`brain grade`: change the grade of a learning only with the videos that justify it.

The figures are computed here, with `brain compare`, over the videos of the project and the
network of the learning (INV-13): no argument and no header can stand in for them. Only
`status` and `evidence` of the header change; the body stays byte for byte, the card is
written only if it is still the one read, and each change adds one event.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any

from mcc.brain.application.cards import (
    CREDENTIAL,
    CardCodec,
    card_invalid,
    read_card,
    with_videos,
)
from mcc.brain.application.compare import CompareVideos
from mcc.brain.application.new_card import FIX_ARGUMENT, BrainFolders
from mcc.brain.domain.cards import Card, CardType, card_file, is_card_id
from mcc.brain.domain.compare import UNNOTED
from mcc.brain.domain.grade import (
    COMPARED,
    DISCARDED,
    PROVEN,
    TARGETS,
    UNTRIED,
    Pair,
    Shortfall,
    Side,
    broken_proof,
    shortfall,
    swaps_a_discarded,
)
from mcc.shared.api import (
    INVALID_IDENTIFIER,
    INVALID_TRANSITION,
    LEARNING_NOT_FOUND,
    THRESHOLD_NOT_MET,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
    looks_secret,
    shown,
)
from mcc.workspace.api import ProjectChange, ProjectVideos, Written, sync_warnings

LEARNING_GRADED = "learning.graded"


@dataclass(frozen=True)
class Comparison:
    """What is compared; a return to `hipotesis` needs none."""

    field: str
    better: str
    than: str
    length_class: str
    metric: str


@dataclass(frozen=True)
class GradeOrder:
    project_id: str
    learning_id: str
    target: str
    comparison: Comparison | None
    reason: str | None
    actor: Actor
    request_id: str
    dry_run: bool


@dataclass(frozen=True)
class GradeLearning:
    folders: BrainFolders
    codec: CardCodec
    # The day in UTC.
    today: Callable[[], date]
    now: Callable[[], datetime]
    videos: Callable[[str], ProjectVideos]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]
    video_ids: Callable[[str], frozenset[str]]

    def grade(self, order: GradeOrder) -> CommandResult:
        if not is_card_id(order.learning_id):
            raise CommandError(
                INVALID_IDENTIFIER,
                "El identificador del aprendizaje no está en kebab-case.",
                "Usa el nombre del archivo de la ficha, sin `.md`.",
                details={"learning_id": shown(order.learning_id)},
            )
        file = card_file(CardType.LEARNING, order.learning_id, True)
        path = f"projects/{order.project_id}/brain/{file}"
        _check_arguments(order, path)
        folder = self.folders.project(order.project_id, writes=not order.dry_run)
        content = folder.read(file)
        if content is None:
            raise CommandError(
                LEARNING_NOT_FOUND,
                f"No existe el aprendizaje «{order.learning_id}» en ese proyecto.",
                "Mira los que hay con `mcc brain index --project <p>`.",
                details={"learning_id": order.learning_id},
            )
        card = read_card(
            self.codec, content, path, CardType.LEARNING, order.project_id, self.today()
        )
        _check_proof(order, card, path)
        card = with_videos(card, self.video_ids)
        current = card.effective_status
        if _is_done(order, card, current):
            return _result(order, path, current, None, ())
        # A grade written by hand may be put right, although it was already worth `hipotesis`.
        cleanup = order.target == current == UNTRIED
        if not cleanup and order.target not in TARGETS[current]:
            raise _not_allowed(current)
        entry = self._entry(order, card, current)
        if folder.archived:
            raise CommandError(
                INVALID_TRANSITION,
                f"El proyecto «{order.project_id}» está archivado: sus fichas no cambian.",
                "Cambia el grado en un proyecto que no lo esté.",
                details={"project_id": order.project_id},
            )
        parsed = self.codec.parse(content)
        header = dict(parsed.header)
        header["status"] = order.target
        header["evidence"] = [*card.evidence, entry]
        changed = self.codec.render(header, parsed.body)
        # What is about to be written is read as any card, size included.
        read_card(self.codec, changed, path, CardType.LEARNING, order.project_id, self.today())
        if order.dry_run:
            folder.check(file)
            return _result(order, path, current, entry, ())
        written = folder.write(file, changed, content)
        warnings: tuple[WarningInfo, ...] = ()
        if written.changed:
            change = ProjectChange(
                LEARNING_GRADED,
                order.learning_id,
                current,
                order.target,
                order.actor,
                order.request_id,
                order.reason,
            )
            warnings = self.note(order.project_id, change)
        return _result(order, path, current, entry, (written,), warnings)

    def _entry(self, order: GradeOrder, card: Card, current: str) -> dict[str, Any]:
        """The proof of the change, or the refusal if the videos do not give it."""
        scope = card.scope or {}
        entry: dict[str, Any] = {
            "date": self.today().isoformat(),
            "from": current,
            "to": order.target,
            "actor": order.actor.value,
        }
        if order.reason is not None:
            entry["reason"] = order.reason
        entry |= {key: scope.get(key) for key in ("project_id", "platform", "niche")}
        comparison = order.comparison
        if order.target == UNTRIED or comparison is None:
            return entry
        previous: Any = None
        if current != UNTRIED and order.target in (PROVEN, DISCARDED):
            previous = card.evidence[-1]
            if not _same(comparison, previous):
                raise _refused(
                    "different_comparison",
                    "Las pruebas anteriores comparan otra cosa: repite el campo, las "
                    "opciones, el tipo y la métrica, o vuelve a `hipotesis`.",
                    {key: previous[key] for key in COMPARED},
                )
        claim = (comparison.field, comparison.better, comparison.than)
        if swaps_a_discarded(card.evidence, *claim):
            raise _refused(
                "swapped_claim",
                "Este aprendizaje ya descartó lo contrario: no cambia de opción defendida. "
                "Anota la otra afirmación en un aprendizaje nuevo.",
            )
        platform = scope.get("platform")
        if platform is None:
            raise _refused("no_platform", "El aprendizaje no dice de qué red es.")
        found = self.videos(order.project_id)
        if found.niche is None:
            raise _refused("no_niche", "El proyecto no dice su nicho.")
        if scope.get("niche") not in (None, found.niche):
            raise _refused("other_niche", "El aprendizaje es de otro nicho que el proyecto.")
        total = self._measure(order.project_id, comparison, platform, found)
        entry |= {key: getattr(comparison, key) for key in COMPARED}
        new = None
        if order.target == PROVEN:
            used = {v for side in ("better", "than") for v in previous[side]["videos"]}
            unused = tuple(v for v in found.videos if v.video_id not in used)
            new = self._measure(
                order.project_id, comparison, platform, replace(found, videos=unused)
            )
        if short := shortfall(order.target, _pair(total), None if new is None else _pair(new)):
            raise _short(short)
        entry |= total
        return entry if new is None else entry | {"new": new}

    def _measure(
        self, project_id: str, comparison: Comparison, platform: str, videos: ProjectVideos
    ) -> dict[str, Any]:
        """Both options as `brain compare` sees those videos; broken data refuses."""
        compare = CompareVideos(lambda _: videos, self.now)
        found = compare.compare(
            project_id, comparison.field, comparison.metric, platform, comparison.length_class
        )
        data: Any = found.data
        if data["incomplete"]:
            excluded = [e for e in data["excluded"] if "line" in e]
            raise _refused(
                "incomplete_data",
                "La comparación tiene datos ilegibles. Míralos con `mcc brain compare`.",
                {"excluded": excluded, "codes": [w.code for w in found.warnings]},
            )
        rows = {o["value"]: o for group in data["groups"] for o in group["options"]}
        sides = {}
        for name, value in (("better", comparison.better), ("than", comparison.than)):
            row = rows.get(value, {"median": 0, "count": 0, "videos": []})
            sides[name] = {"value": value} | {k: row[k] for k in ("median", "count", "videos")}
        return sides


def _check_arguments(order: GradeOrder, path: str) -> None:
    texts = [("reason", order.reason)]
    if order.comparison is not None:
        texts += [("better", order.comparison.better), ("than", order.comparison.than)]
    for field, value in texts:
        if value is None:
            continue
        if field != "reason" and value == UNNOTED:
            reason = "son los vídeos sin anotar, no una opción"
            raise card_invalid(path, field, reason, FIX_ARGUMENT)
        if looks_secret(value):
            raise card_invalid(path, field, CREDENTIAL, FIX_ARGUMENT)
        if not value.strip() or not value.isprintable() or len(value) > 300:
            reason = "debe ser una línea de 1 a 300 caracteres"
            raise card_invalid(path, field, reason, FIX_ARGUMENT)


def _check_proof(order: GradeOrder, card: Card, path: str) -> None:
    """A grade whose proof is incomplete or impossible only goes back to `hipotesis`."""
    claimed = card.status != UNTRIED and card.evidence and card.evidence[-1]["to"] == card.status
    if order.target == UNTRIED or not claimed:
        return
    if broken := broken_proof(card.evidence):
        index, field = broken
        raise card_invalid(
            path,
            f"evidence.{index}.{field}",
            "falta o no puede ser en una prueba",
            "Vuelve a `hipotesis` con `mcc brain grade --to hipotesis --reason <motivo>`.",
        )


def _is_done(order: GradeOrder, card: Card, current: str) -> bool:
    """Whether the card already says what is asked, for the same comparison."""
    if order.target != current or card.status != current:
        return False
    if current == UNTRIED:
        return True
    comparison = order.comparison
    return comparison is not None and _same(comparison, card.evidence[-1])


def _same(comparison: Comparison, proof: Any) -> bool:
    return all(proof[key] == getattr(comparison, key) for key in COMPARED) and (
        proof["better"]["value"],
        proof["than"]["value"],
    ) == (comparison.better, comparison.than)


def _pair(sides: dict[str, Any]) -> Pair:
    better, than = (Side(sides[n]["count"], sides[n]["median"]) for n in ("better", "than"))
    return better, than


def _not_allowed(current: str) -> CommandError:
    targets = list(TARGETS[current])
    return CommandError(
        INVALID_TRANSITION,
        f"Desde `{current}` solo se puede pasar a: {', '.join(targets)}.",
        "Elige uno de esos destinos.",
        details={"status": current, "targets": targets},
    )


def _refused(reason: str, message: str, details: dict[str, Any] | None = None) -> CommandError:
    return CommandError(
        THRESHOLD_NOT_MET,
        message,
        "No se ha cambiado nada. Repite la orden cuando los datos lo permitan.",
        details={"reason": reason} | (details or {}),
    )


def _short(short: Shortfall) -> CommandError:
    if short.missing is not None:
        better, than = short.missing
        message = f"Faltan vídeos: {better} de la opción `--better` y {than} de `--than`."
        return _refused(short.reason, message, {"missing": {"better": better, "than": than}})
    messages = {
        "no_advantage": "La mediana de `--better` no llega a 1,5 veces la de `--than`.",
        "advantage_holds": "La ventaja llega a 1,5: no se puede descartar.",
    }
    return _refused(short.reason, messages[short.reason])


def _result(
    order: GradeOrder,
    path: str,
    current: str,
    entry: dict[str, Any] | None,
    written: tuple[Written, ...],
    warnings: tuple[WarningInfo, ...] = (),
) -> CommandResult:
    changed = any(write.changed for write in written)
    data: dict[str, Any] = {
        "changed": changed,
        "learning_id": order.learning_id,
        "path": path,
        "from": current,
        "status": order.target,
        "evidence": entry,
    }
    if order.dry_run:
        data["plan"] = {"writes": [] if entry is None else [path]}
    if entry is None:
        text = f"«{path}» ya está en `{current}`: no cambia."
    else:
        verb = "Pasaría" if order.dry_run else "Pasa"
        text = f"«{path}»: {verb} de `{current}` a `{order.target}`."
        if "better" in entry:
            text += " " + "; ".join(
                f"{json.dumps(side['value'], ensure_ascii=False)}: mediana {side['median']:g}, "
                f"{side['count']} vídeos"
                for side in (entry["better"], entry["than"])
            )
    return CommandResult(data=data, text=text, warnings=sync_warnings(*written) + warnings)
