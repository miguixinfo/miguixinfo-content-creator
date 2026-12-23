"""The error catalogue is complete (INV-11.6) and covers the code (E01-REQ-04.14)."""

import ast
import shutil
from pathlib import Path

from mcc.shared.domain import errors

SRC = Path(__file__).resolve().parents[2] / "src"
# Calls that create an error; their first argument (or `code=`) is the error code.
ERROR_TYPES = {"CommandError", "ErrorInfo"}


def _constants(tree: ast.Module) -> dict[str, str]:
    """Module-level `NAME = "text"` assignments."""
    found = {}
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        value = getattr(node, "value", None)
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found.update({t.id: value.value for t in targets if isinstance(t, ast.Name)})
    return found


def uncatalogued(src: Path) -> list[str]:
    """Error codes used in `src` that the catalogue lacks, as `<file>:<line> <code>`."""
    trees = {file: ast.parse(file.read_text(encoding="utf-8")) for file in src.rglob("*.py")}
    shared = _constants(trees[src / "mcc" / "shared" / "domain" / "errors.py"])
    known = {entry.code for entry in errors.CATALOG}
    problems = []
    for file, tree in sorted(trees.items()):
        names = shared | _constants(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, "id", getattr(node.func, "attr", None))
            if called not in ERROR_TYPES:
                continue
            given = [k.value for k in node.keywords if k.arg == "code"] + node.args[:1]
            argument = given[0]
            if isinstance(argument, ast.Attribute) and argument.attr == "code":
                continue  # Passes on the code of an error that was checked where it was made.
            if isinstance(argument, ast.Constant):
                code = str(argument.value)
            else:
                # An unknown name is reported as written.
                text = ast.unparse(argument)
                code = names.get(text.split(".")[-1], text)
            if code not in known:
                problems.append(f"{file.relative_to(src).as_posix()}:{node.lineno} {code}")
    return problems


def test_every_error_has_one_exit_code_between_1_and_9() -> None:
    codes = [entry.code for entry in errors.CATALOG]

    assert len(codes) == len(set(codes))
    assert all(1 <= entry.exit_code <= 9 for entry in errors.CATALOG)
    assert sorted(errors.EXIT_MEANINGS) == list(range(10))


def test_every_error_the_code_uses_is_in_the_catalogue() -> None:
    assert uncatalogued(SRC) == [], "Errores sin catalogar"


def test_an_uncatalogued_error_is_named(tmp_path: Path) -> None:
    src = tmp_path / "src"
    shutil.copytree(SRC, src, ignore=shutil.ignore_patterns("__pycache__"))
    (src / "mcc/shared/application/probe.py").write_text(
        'LOCAL = "BY_CONSTANT"\n'
        'CommandError("BY_LITERAL", "m", "h")\n'
        'ErrorInfo(code=LOCAL, message="m", hint="h")\n'
        "CommandError(UNKNOWN_NAME, 'm', 'h')\n",
        encoding="utf-8",
    )

    assert uncatalogued(src) == [
        "mcc/shared/application/probe.py:2 BY_LITERAL",
        "mcc/shared/application/probe.py:3 BY_CONSTANT",
        "mcc/shared/application/probe.py:4 UNKNOWN_NAME",
    ]
