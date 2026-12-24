"""`studio/` of the repository: engines, pieces, templates and the npm packages."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Final

from mcc.shared.api import TOOL_MISSING, CommandError
from mcc.studio.adapters.outbound.files import read_plain
from mcc.studio.application.compose import Source
from mcc.studio.domain.composition import invalid

_LIMIT: Final = 4 * 1024 * 1024
ENGINE_FILE: Final = "motor.js"
PIECES_FILE: Final = "pieces.json"
GSAP_FILE: Final = "node_modules/gsap/dist/gsap.min.js"
# The latin file of the variable typeface: the very bytes the current system uses.
FONT_FILE: Final = (
    "node_modules/@fontsource-variable/bricolage-grotesque/files/"
    "bricolage-grotesque-latin-wght-normal.woff2"
)


class StudioFolder:
    def __init__(self, repository: Callable[[], Path]) -> None:
        self._repository = repository

    def engines(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                folder.name
                for folder in (self._root() / "engine").iterdir()
                if folder.is_dir() and not folder.is_symlink() and _plain(folder / ENGINE_FILE)
            )
        )

    def pieces(self) -> tuple[str, ...]:
        return tuple(sorted(f.stem for f in (self._root() / "pieces").glob("*.js") if _plain(f)))

    def incompatible(self) -> tuple[tuple[str, ...], ...]:
        source = self._own(PIECES_FILE)
        try:
            groups = json.loads(source.content)["incompatible"]
            return tuple(tuple(str(name) for name in group) for group in groups)
        except (ValueError, KeyError, TypeError, RecursionError) as error:
            raise invalid(source.path, "no es válido", "Recupéralo del repositorio.") from error

    def engine(self, version: str) -> Source:
        return self._own(f"engine/{version}/{ENGINE_FILE}")

    def template(self, version: str) -> Source:
        return self._own(f"templates/{version}.html")

    def piece(self, name: str) -> Source:
        return self._own(f"pieces/{name}.js")

    def package(self) -> Source:
        return self._own("package.json")

    def lockfile(self) -> Source:
        return self._own("package-lock.json")

    def gsap(self) -> Source:
        # npm may link packages, so these two are not held to the rule of the links.
        path = self._root() / GSAP_FILE
        try:
            return Source(str(path), path.read_bytes())
        except OSError as error:
            raise _missing(path) from error

    def font(self) -> Source:
        path = self._root() / FONT_FILE
        try:
            return Source(str(path), path.read_bytes())
        except OSError as error:
            raise invalid(
                str(path),
                "no está, y el proyecto no trae su tipografía",
                "Instala las dependencias con `npm ci --ignore-scripts --prefix studio`.",
            ) from error

    def _root(self) -> Path:
        root = self._repository().resolve() / "studio"
        if not ((root / "engine").is_dir() and (root / "pieces").is_dir()):
            raise CommandError(
                TOOL_MISSING,
                f"No está el estudio en «{root}».",
                "Ejecuta `mcc` desde el repositorio.",
                details={"path": str(root)},
            )
        return root

    def _own(self, name: str) -> Source:
        root = self._root()
        content = read_plain(str(root), name, _LIMIT)
        if content is None:
            raise invalid(str(root / name), "no existe", "Recupéralo del repositorio.")
        return Source(str(root / name), content)


def _plain(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _missing(path: Path) -> CommandError:
    return CommandError(
        TOOL_MISSING,
        f"Falta «{path}»: las dependencias del estudio no están instaladas.",
        "Instálalas con `npm ci --ignore-scripts --prefix studio`; mcc no lo hace.",
        details={"path": str(path)},
    )
