"""What the code of an integration may use, read from its syntax tree (E09-REQ-03.4 and 03.5).

It stops carelessness, not someone who wants to get around it: the review of the PR is the guard.
"""

import ast
from collections.abc import Iterator
from typing import Final

# Closed on purpose: data, dates, text, `json`, `base64` and `hashlib`. No network, no
# processes, no environment and no files.
ALLOWED_STDLIB: Final = frozenset(
    {
        "__future__",
        "abc",
        "base64",
        "collections",
        "collections.abc",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "hashlib",
        "itertools",
        "json",
        "math",
        "operator",
        "re",
        "string",
        "textwrap",
        "typing",
        "unicodedata",
        "urllib.parse",
        "uuid",
        "zoneinfo",
    }
)
# Names that load or run what the imports do not show.
_DYNAMIC: Final = frozenset({"__builtins__", "__import__", "compile", "eval", "exec"})
_SUPPORT: Final = ("tests", "support")


def forbidden_uses(tree: ast.AST) -> list[tuple[int, str]]:
    """(line, what) of every import and name that an adapter may not use."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, a.name) for a in node.names if not _allowed(a.name)]
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            if not _allowed(module):
                joint = "" if module.endswith(".") else "."
                names = [f"{module}{joint}{a.name}" for a in node.names]
                found += [(node.lineno, name) for name in names if not _allowed(name)]
        elif isinstance(node, ast.Name) and node.id in _DYNAMIC:
            found.append((node.lineno, node.id))
    return sorted(found)


def _allowed(module: str) -> bool:
    parts = module.split(".")
    facade = len(parts) == 3 and parts[0] == "mcc" and parts[2] == "api"
    return facade or module in ALLOWED_STDLIB


def defines_function(tree: ast.Module, name: str) -> bool:
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    return any(isinstance(node, functions) and node.name == name for node in tree.body)


def inherited_contracts(tree: ast.Module) -> Iterator[tuple[str, str]]:
    """(module of `tests.support`, class) of each `…Contract` that a `Test…` class inherits."""
    names: dict[str, tuple[str, str]] = {}
    modules: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and not node.level:
            parts = tuple((node.module or "").split("."))
            for alias in node.names:
                local = alias.asname or alias.name
                if parts == _SUPPORT:
                    modules[local] = alias.name
                elif parts[:-1] == _SUPPORT:
                    names[local] = (parts[-1], alias.name)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name.startswith("Test")]
    for base in (base for node in classes for base in node.bases):
        found: tuple[str, str] | None = None
        if isinstance(base, ast.Name):
            found = names.get(base.id)
        elif isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
            module = modules.get(base.value.id)
            found = (module, base.attr) if module else None
        if found and found[1].endswith("Contract"):
            yield found
