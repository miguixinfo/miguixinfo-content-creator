"""Regenerate the contracts and fail if the versioned folder differs.

Usage: check_contracts.py DIRECTORY. It never writes to DIRECTORY.
"""

import sys
from collections.abc import Sequence
from pathlib import Path

from mcc.shared.wiring import contract_documents


def differences(directory: Path) -> list[str]:
    expected = {document.name: document.content for document in contract_documents()}
    found = {file.name: file for file in directory.glob("*.json")}
    problems = [f"{name}: falta" for name in expected.keys() - found.keys()]
    problems += [f"{name}: ya no se genera" for name in found.keys() - expected.keys()]
    problems += [
        f"{name}: no coincide con el código"
        for name in expected.keys() & found.keys()
        if found[name].read_bytes() != expected[name]
    ]
    return sorted(problems)


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 1:
        print("contracts: indica la carpeta de esquemas", file=sys.stderr)
        return 1
    problems = differences(Path(arguments[0]))
    for problem in problems:
        print(f"contracts: {problem}", file=sys.stderr)
    if problems:
        print("contracts: regenera con `uv run mcc schema export`", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
