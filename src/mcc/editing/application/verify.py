"""`mcc media verify`: whether each original, or its copy, is still what was registered
(INV-4.1). It writes nothing and repairs nothing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mcc.editing.application.library import OpenLibrary, Volume
from mcc.editing.application.plan import require_here
from mcc.editing.domain.intake import printable
from mcc.shared.api import (
    ORIGINAL_CHANGED,
    ORIGINAL_MISSING,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import FootageSite


@dataclass(frozen=True)
class Verify:
    site: Callable[[str], FootageSite]
    opening: OpenLibrary
    volume: Callable[[Path], Volume]

    def run(self, project_id: str) -> CommandResult:
        site = self.site(project_id)
        require_here(site)
        problems: list[dict[str, str | None]] = []
        recorded: set[str] = set()
        assets = files = 0
        with self.opening(project_id, writes=False) as store:
            for document in store.inventories.read_all().values():
                # Not the name of the file: a copy left by a sync names the same folder.
                batch_id = document["batch_id"]
                for asset in document["assets"]:
                    assets += 1
                    for entry in asset["files"]:
                        files += 1
                        size, sha = entry["size_bytes"], entry["sha256"]
                        root = site.volumes.get(asset["volume"] or "")
                        if asset["storage"] == "copied":
                            path = f"{batch_id}/{entry.get('stored_as') or entry['path']}"
                            recorded.add(path)
                            state: str = store.library.state(path, size, sha)
                        elif root is None or not root.is_dir():
                            path, state = entry["path"], "volume_unavailable"
                        else:
                            path = entry["path"]
                            state = self.volume(root).state(path, size, sha)
                        if state != "ok":
                            problems.append(
                                {
                                    "asset_id": asset["asset_id"],
                                    "batch_id": batch_id,
                                    "volume": asset["volume"],
                                    "path": path,
                                    "status": state,
                                }
                            )
            # Copies or temporaries that nothing records: said, never removed.
            extra = [path for path in store.library.files() if path not in recorded]
        data = {
            "changed": False,
            "assets": assets,
            "files": files,
            "problems": problems,
            "extra": extra,
        }
        lines = [f"{files} archivos comprobados: {len(problems)} con problemas."]
        lines += [f"  {p['status']}: {printable(p['path'] or '')}" for p in problems]
        lines += [f"  sin registrar: {printable(path)}" for path in extra]
        text = "\n".join(lines)
        message = "Hay originales que faltan o han cambiado."
        hint = "Míralos en `data.problems`; recupéralos de otra copia: mcc no los toca."
        if any(p["status"] == "changed" for p in problems):
            raise CommandError(ORIGINAL_CHANGED, message, hint, data=data, text=text)
        if problems:
            raise CommandError(ORIGINAL_MISSING, message, hint, data=data, text=text)
        warnings = (
            (
                WarningInfo(
                    "UNRECORDED_FILES",
                    f"Hay {len(extra)} archivos en `library/raw` que ningún inventario nombra.",
                ),
            )
            if extra
            else ()
        )
        return CommandResult(data=data, warnings=warnings, text=text)
