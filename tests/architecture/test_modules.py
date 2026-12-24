"""AD-2: every module has the standard shape and is only imported through its facade."""

import ast
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"

PACKAGES = ("", "domain", "application", "adapters", "adapters/inbound", "adapters/outbound")
SHAPE = (
    *(f"{package}/__init__.py".lstrip("/") for package in PACKAGES),
    "api.py",
    "wiring.py",
)
# Nothing else may hold code at the root of a module: no contract would cover it.
ROOT_ENTRIES = ("__init__.py", "api.py", "wiring.py", "domain", "application", "adapters")
# A second facade, and who alone may import it (import-linter has the same rule).
RESTRICTED = {("workspace", "adoption_api"): "migration"}


def shape_problems(src: Path) -> list[str]:
    """Missing and stray pieces of every module of `mcc`, as `mcc.<module>: <problem>`."""
    modules = sorted(
        path
        for path in (src / "mcc").iterdir()
        if path.name not in ("__init__.py", "__pycache__")
        and (path.is_dir() or path.suffix == ".py")
    )
    missing = [
        f"mcc.{module.stem}: falta {piece}"
        for module in modules
        for piece in SHAPE
        if not (module / piece).is_file()
    ]
    return missing + [
        f"mcc.{module.name}: sobra {entry}"
        for module in modules
        if module.is_dir()
        for entry in _stray_entries(module)
    ]


def _stray_entries(module: Path) -> list[str]:
    """Python files and packages at a module's root that the shape does not allow."""
    return [
        f"{entry.name}/" if entry.is_dir() else entry.name
        for entry in sorted(module.iterdir())
        if entry.name not in (*ROOT_ENTRIES, "__pycache__")
        and RESTRICTED.get((module.name, entry.name.removesuffix(".py"))) is None
        and (any(entry.rglob("*.py")) if entry.is_dir() else entry.suffix == ".py")
    ]


def _is_module(src: Path, parts: list[str]) -> bool:
    path = src.joinpath(*parts)
    return path.is_dir() or path.with_suffix(".py").is_file()


def _imports(src: Path, file: Path) -> list[tuple[int, list[str]]]:
    """Every (line, imported module parts) of a file, with relative imports resolved."""
    package = list(file.relative_to(src).parts[:-1])
    found: list[tuple[int, list[str]]] = []
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name.split(".")) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            base += node.module.split(".") if node.module else []
            for alias in node.names:
                target = [*base, alias.name]
                found.append((node.lineno, target if _is_module(src, target) else base))
    return found


def _is_allowed(importer: str, target: list[str]) -> bool:
    if len(target) < 2 or target[0] != "mcc" or target[1] == importer:
        return True
    if target[1:3] == ["shared", "domain"]:
        return True
    # `cli` is the composition root: the only caller of the other modules' wiring.
    public = ("api", "wiring") if importer == "cli" else ("api",)
    if len(target) == 3 and RESTRICTED.get((target[1], target[2])) == importer:
        return True
    return len(target) == 3 and target[2] in public


def facade_problems(src: Path) -> list[str]:
    """Imports that reach inside another module, as `<file>:<line> importa <module>`."""
    problems = []
    for file in sorted((src / "mcc").rglob("*.py")):
        parts = file.relative_to(src / "mcc").parts
        importer = parts[0] if len(parts) > 1 else ""
        problems += [
            f"{file.relative_to(src).as_posix()}:{line} importa {'.'.join(target)}"
            for line, target in _imports(src, file)
            if not _is_allowed(importer, target)
        ]
    return problems


@pytest.fixture
def src(tmp_path: Path) -> Path:
    copy = tmp_path / "src"
    shutil.copytree(SRC, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def test_every_module_has_the_standard_shape() -> None:
    assert shape_problems(SRC) == []


def test_modules_are_only_imported_through_their_facade() -> None:
    assert facade_problems(SRC) == []


@pytest.mark.parametrize("piece", ["api.py", "wiring.py", "domain/__init__.py"])
def test_a_missing_piece_names_the_module_and_the_piece(src: Path, piece: str) -> None:
    (src / "mcc" / "shared" / piece).unlink()

    assert shape_problems(src) == [f"mcc.shared: falta {piece}"]


def test_a_loose_file_is_not_a_module(src: Path) -> None:
    (src / "mcc" / "helpers.py").touch()

    assert "mcc.helpers: falta api.py" in shape_problems(src)


@pytest.mark.parametrize(
    ("stray", "name"),
    [
        ("helpers.py", "helpers.py"),
        ("helpers/__init__.py", "helpers/"),
        ("helpers/process.py", "helpers/"),
        ("domain.py", "domain.py"),
    ],
)
def test_stray_code_at_a_module_root_is_rejected(src: Path, stray: str, name: str) -> None:
    """The layer and purity contracts do not see these, so `application` could use them."""
    file = src / "mcc" / "shared" / stray
    file.parent.mkdir(exist_ok=True)
    file.write_text("import subprocess\n", encoding="utf-8")
    (src / "mcc/shared/application/probe.py").write_text(
        "from mcc.shared import helpers\n", encoding="utf-8"
    )

    assert shape_problems(src) == [f"mcc.shared: sobra {name}"]


@pytest.mark.parametrize(
    ("statement", "target"),
    [
        (
            "from mcc.cli.application.version import report_version",
            "mcc.cli.application.version",
        ),
        ("from mcc.cli.application import version", "mcc.cli.application.version"),
        ("import mcc.cli.application.version", "mcc.cli.application.version"),
        ("from ...cli.application import version", "mcc.cli.application.version"),
        ("from mcc import cli", "mcc.cli"),
        ("from mcc.cli import wiring", "mcc.cli.wiring"),
    ],
)
def test_reaching_inside_another_module_names_file_and_line(
    src: Path, statement: str, target: str
) -> None:
    (src / "mcc/shared/application/probe.py").write_text(f"\n{statement}\n", encoding="utf-8")

    assert facade_problems(src) == [f"mcc/shared/application/probe.py:2 importa {target}"]


@pytest.mark.parametrize(
    ("file", "statement"),
    [
        ("cli/application/probe.py", "from mcc.shared.api import CommandResult"),
        ("cli/application/probe.py", "from mcc.shared import api"),
        ("cli/domain/probe.py", "from mcc.shared.domain.errors import EXIT_OK"),
        ("cli/probe.py", "from mcc.shared.wiring import ndjson_logging"),
        ("cli/probe.py", "from .application.version import report_version"),
    ],
)
def test_the_allowed_imports_pass(src: Path, file: str, statement: str) -> None:
    (src / "mcc" / file).write_text(f"{statement}\n", encoding="utf-8")

    assert facade_problems(src) == []


@pytest.mark.parametrize("importer", ["cli", "shared"])
def test_only_the_migration_reaches_the_adoption_facade(src: Path, importer: str) -> None:
    (src / "mcc" / importer / "probe.py").write_text(
        "from mcc.workspace import adoption_api\n", encoding="utf-8"
    )

    assert facade_problems(src) == [f"mcc/{importer}/probe.py:1 importa mcc.workspace.adoption_api"]


def test_the_migration_may_reach_the_adoption_facade() -> None:
    assert _is_allowed("migration", ["mcc", "workspace", "adoption_api"])


ADOPTION = {"adopt_project", "adopt_video", "record_publication", "write_roots", "adoption"}


def test_no_other_module_names_what_adopts() -> None:
    """The wiring that `cli` may import does not hand out the adoption either."""
    found = [
        f"{file.relative_to(SRC).as_posix()}: {node.attr}"
        for file in (SRC / "mcc").rglob("*.py")
        if file.relative_to(SRC / "mcc").parts[0] not in ("workspace", "migration")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute) and node.attr in ADOPTION
    ]
    from mcc.workspace import api, wiring

    assert found == []
    assert not ADOPTION & set(api.__all__)
    assert not (ADOPTION - {"adoption"}) & set(vars(wiring))
