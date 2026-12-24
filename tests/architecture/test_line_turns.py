"""`project_turn` adds bytes it does not check, so only the spend ledger may use it."""

import ast
from pathlib import Path

SOURCE = Path(__file__).parents[2] / "src" / "mcc"
ALLOWED = {"integrations/adapters/outbound/ledger.py"}


def _uses(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and any(a.name == "project_turn" for a in node.names):
            return True
        if isinstance(node, ast.Attribute) and node.attr == "project_turn":
            return True
    return False


def test_only_the_spend_ledger_takes_a_turn_to_add_lines() -> None:
    users = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        # `workspace` defines it and publishes it.
        if path.relative_to(SOURCE).parts[0] != "workspace" and _uses(path)
    }

    assert users == ALLOWED
