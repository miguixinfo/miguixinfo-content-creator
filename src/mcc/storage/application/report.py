"""The answer of `mcc sync status`, from what was looked at."""

from collections import Counter
from collections.abc import Iterable
from typing import Any

from mcc.shared.api import CommandResult, WarningInfo, printable
from mcc.storage.application.status import Looked
from mcc.storage.domain.compare import Change, Difference, FileState
from mcc.storage.domain.exclusions import Reason, shown_path

_GROUPS = ("local_only", "remote_only", "differs", "deleted_both")
# Only there when a cleanup took something out: without a mark, the answer is as before.
_CLEANED = Change.CLOUD_CLEANED.value
_LABELS = {
    "local_only": "Solo en local",
    "remote_only": "Solo en la nube",
    "differs": "Distintos",
    "deleted_both": "Borrados en los dos lados",
    "excluded": "Fuera",
    _CLEANED: "Quitados de la nube",
}


def report(looked: Looked, unit: str, offset: int, limit: int) -> CommandResult:
    """At most `limit` entries from `offset`: the differences first, then what is left out."""
    differences = looked.comparison.differences
    excluded = looked.comparison.excluded
    totals = _totals(differences)
    reasons = Counter(exclusion.reason.value for exclusion in excluded)
    page: dict[str, list[dict[str, Any]]] = {name: [] for name in (*_GROUPS, "excluded")}
    for difference in differences[offset : offset + limit]:
        page.setdefault(_group(difference), []).append(_item(difference))
    start = max(0, offset - len(differences))
    end = max(0, offset + limit - len(differences))
    page["excluded"] = [{"path": e.path, "reason": e.reason.value} for e in excluded[start:end]]
    more = offset + limit < len(differences) + len(excluded)
    cursor = str(offset + limit) if more else None
    summary = {"differences": totals, "excluded": dict(sorted(reasons.items()))}
    data = {"configured": True, "unit": unit, "summary": summary, **page, "next_cursor": cursor}
    lines = [_total_line(name, total) for name, total in totals.items()]
    for name, items in page.items():
        if items:
            lines.append(f"{_LABELS[name]}:")
            # A name of the cloud is data: it never writes on the terminal by itself.
            lines += [f"  {printable(i['path'])} ({i.get('change') or i['reason']})" for i in items]
    if not differences:
        lines.insert(0, "No hay diferencias.")
    if cursor:
        lines.append(f"Hay más: repite la orden con `--cursor {cursor}`.")
    return CommandResult(data=data, text="\n".join(lines))


def warnings(looked: Looked) -> list[WarningInfo]:
    found: list[WarningInfo] = []
    copies = [
        printable(e.path) for e in looked.comparison.excluded if e.reason is Reason.CONFLICT_COPY
    ]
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
    gone = [d.path for d in _cleaned(looked) if d.local is None]
    if gone:
        found.append(
            WarningInfo(
                "NO_LOCAL_COPY",
                f"Esta máquina no tiene copia de {len(gone)} archivos quitados de la nube "
                f"({_first(gone)}).",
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


def left_behind(looked: Looked) -> list[WarningInfo]:
    """What `push` has here and does not upload, whatever else it does (E06-REQ-11.8)."""
    kept = [d.path for d in _cleaned(looked) if d.local is not None]
    if not kept:
        return []
    return [
        WarningInfo(
            "CLOUD_CLEANED_NOT_PUSHED",
            f"Hay {len(kept)} archivos que no se suben porque constan quitados de la nube con una "
            f"limpieza ({_first(kept)}): se quedan aquí.",
        )
    ]


def render_notes(
    looked: Looked, planned: Iterable[str], travelling: Iterable[str]
) -> list[WarningInfo]:
    """E06-REQ-11.10: a `video.json` is in the order, and its render is not in the cloud.
    Only of one that does travel is it said that it travels."""
    manifests, moving = set(planned), set(travelling)
    notes = []
    for difference in _cleaned(looked):
        manifest = "/".join((*difference.path.split("/")[:2], "video.json"))
        if manifest not in manifests:
            continue
        text = (
            f"«{printable(shown_path(difference.path))}» no está en la nube: se quitó con una "
            "limpieza."
        )
        if manifest in moving:
            text += " El `video.json` que lo nombra viaja igual."
        notes.append(WarningInfo("RENDER_NOT_IN_CLOUD", text))
    return notes


def _cleaned(looked: Looked) -> list[Difference]:
    return [d for d in looked.comparison.differences if d.change is Change.CLOUD_CLEANED]


def _first(paths: list[str]) -> str:
    """The first of them, as they can be said back; the count is told apart."""
    names = ", ".join(printable(shown_path(path)) for path in sorted(paths)[:5])
    return names + (", …" if len(paths) > 5 else "")


def _totals(differences: tuple[Difference, ...]) -> dict[str, dict[str, int]]:
    """By kind, the files and the bytes that would travel; both sizes where neither side wins."""
    totals: dict[str, dict[str, int]] = {}
    for difference in differences:
        change = difference.change
        if change in (Change.CONFLICT, Change.KEPT_BOTH):
            sizes = {"local_bytes": difference.local, "remote_bytes": difference.remote}
        elif change is Change.PULL:
            sizes = {"bytes": difference.remote}
        else:
            sizes = {"bytes": difference.local or difference.remote}
        total = totals.setdefault(change.value, {"files": 0, **dict.fromkeys(sizes, 0)})
        total["files"] += 1
        for name, state in sizes.items():
            total[name] += state.size_bytes if state else 0
    return totals


def _total_line(name: str, total: dict[str, int]) -> str:
    if "bytes" in total:
        size = f"{total['bytes']} bytes"
    else:
        size = f"{total['local_bytes']} bytes en local y {total['remote_bytes']} en la nube"
    return f"{name}: {total['files']} archivos, {size}"


def _group(difference: Difference) -> str:
    if difference.change is Change.CLOUD_CLEANED:
        return _CLEANED
    if difference.change is Change.REMOTE_DUPLICATE:
        # The cloud has it, more than once: with a file here too, the sides differ.
        return "differs" if difference.local else "remote_only"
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
