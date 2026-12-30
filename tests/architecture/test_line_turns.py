"""`project_turn` adds bytes it does not check, so who uses it checks them against its model:
the spend ledger and the rehearsals of the handover."""

import ast
from pathlib import Path

SOURCE = Path(__file__).parents[2] / "src" / "mcc"
ALLOWED = {
    "integrations/adapters/outbound/ledger.py",
    "migration/adapters/outbound/shadow_file.py",
}


def _uses(path: Path, name: str = "project_turn") -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and any(a.name == name for a in node.names):
            return True
        if isinstance(node, ast.Attribute) and node.attr == name:
            return True
    return False


def test_only_who_checks_its_lines_takes_a_turn_to_add_them() -> None:
    users = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        # `workspace` defines it and publishes it.
        if path.relative_to(SOURCE).parts[0] != "workspace" and _uses(path)
    }

    assert users == ALLOWED


def test_only_the_rehearsal_sees_an_account_as_on() -> None:
    """Whoever sends would send with the account off (INV-6)."""
    users = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if _uses(path, "rehearsed_permission") or _uses(path, "RehearsedManifests")
    }

    assert users == {"workspace/api.py", "workspace/wiring.py", "publishing/wiring.py"}
    text = (SOURCE / "publishing" / "wiring.py").read_text(encoding="utf-8")
    body = text.split("def shadow_decision(", 1)[1].split("\n\n\ndef ", 1)[0]
    # Once to import it and once in the rehearsal.
    assert (text.count("rehearsed_permission"), body.count("rehearsed_permission")) == (2, 1)
