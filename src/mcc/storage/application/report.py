"""The answer of `mcc sync status`, from what was looked at."""

from collections import Counter
from typing import Any

from mcc.shared.api import CommandResult, WarningInfo
from mcc.storage.application.status import Looked
from mcc.storage.domain.compare import Change, Difference, FileState
from mcc.storage.domain.exclusions import Reason

_GROUPS = ("local_only", "remote_only", "differs", "deleted_both")
_LABELS = {
    "local_only": "Solo en local",
    "remote_only": "Solo en la nube",
    "differs": "Distintos",
    "deleted_both": "Borrados en los dos lados",
    "excluded": "Fuera",
}


def report(looked: Looked, unit: str, offset: int, limit: int) -> CommandResult:
    """At most `limit` entries from `offset`: the differences first, then what is left out."""
    differences = looked.comparison.differences
    excluded = looked.comparison.excluded
    totals: dict[str, dict[str, int]] = {}
    for difference in differences:
        total = totals.setdefault(difference.change.value, {"files": 0, "bytes": 0})
        state = difference.local or difference.remote
        total["files"] += 1
        total["bytes"] += state.size_bytes if state else 0
    reasons = Counter(exclusion.reason.value for exclusion in excluded)
    page: dict[str, list[dict[str, Any]]] = {name: [] for name in (*_GROUPS, "excluded")}
    for difference in differences[offset : offset + limit]:
        page[_group(difference)].append(_item(difference))
    start = max(0, offset - len(differences))
    end = max(0, offset + limit - len(differences))
    page["excluded"] = [{"path": e.path, "reason": e.reason.value} for e in excluded[start:end]]
    more = offset + limit < len(differences) + len(excluded)
    cursor = str(offset + limit) if more else None
    summary = {"differences": totals, "excluded": dict(sorted(reasons.items()))}
    data = {"configured": True, "unit": unit, "summary": summary, **page, "next_cursor": cursor}
    lines = [f"{name}: {t['files']} archivos, {t['bytes']} bytes" for name, t in totals.items()]
    for name, items in page.items():
        if items:
            lines.append(f"{_LABELS[name]}:")
            lines += [f"  {i['path']} ({i.get('change') or i['reason']})" for i in items]
    if not differences:
        lines.insert(0, "No hay diferencias.")
    if cursor:
        lines.append(f"Hay más: repite la orden con `--cursor {cursor}`.")
    return CommandResult(data=data, text="\n".join(lines))


def warnings(looked: Looked) -> list[WarningInfo]:
    found: list[WarningInfo] = []
    copies = [e.path for e in looked.comparison.excluded if e.reason is Reason.CONFLICT_COPY]
    if copies:
        found.append(
            WarningInfo(
                "CONFLICT_COPY",
                "ATENCIÓN: hay segundas copias de registros de gasto o de historial "
                f"({', '.join(copies[:5])}). No se copian y hay que mirarlas a mano: un archivo "
                "de más en `spend/` bloquea el gasto.",
            )
        )
    if looked.absent:
        found.append(
            WarningInfo(
                "REMOTE_FOLDER_ABSENT",
                f"La nube aún no tiene la carpeta {', '.join(looked.absent)}: se toma por vacía. "
                "Si ya se había subido algo, revisa la cuenta y la carpeta antes de seguir.",
            )
        )
    if looked.base_ignored:
        found.append(
            WarningInfo(
                "SYNC_BASE_IGNORED",
                "No se puede leer la base de la última sincronización: lo distinto sale como "
                "conflicto.",
            )
        )
    return found


def _group(difference: Difference) -> str:
    if difference.change is Change.REMOTE_DUPLICATE:
        return "local_only" if difference.local else "remote_only"
    if difference.local and difference.remote:
        return "differs"
    if difference.local:
        return "local_only"
    return "remote_only" if difference.remote else "deleted_both"


def _item(difference: Difference) -> dict[str, Any]:
    item: dict[str, Any] = {
        "path": difference.path,
        "change": difference.change.value,
        "local": _state(difference.local),
        "remote": _state(difference.remote),
        "base": difference.base.value,
    }
    if difference.spellings:
        item["spellings"] = list(difference.spellings)
    return item


def _state(state: FileState | None) -> dict[str, Any] | None:
    return None if state is None else {"sha256": state.sha256, "size_bytes": state.size_bytes}
