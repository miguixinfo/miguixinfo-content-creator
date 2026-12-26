"""Review every folder of `integrations/` (story 9.3). Its code is parsed, never imported."""

import ast
import io
import os
import re
import tokenize
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Final

from mcc.integrations.adapters.outbound.declarations import (
    FOLDER,
    IntegrationFolders,
    declared_adapter,
    said,
    shown_path,
)
from mcc.integrations.domain.adapter_rules import (
    defines_function,
    forbidden_uses,
    inherited_contracts,
)
from mcc.integrations.domain.declaration import Problem, Skipped
from mcc.shared.api import has_secret_prefix, looks_secret, looks_secret_strict

MAX_CODE_BYTES: Final = 256 * 1024
# What may lie loose in `integrations/`.
_LOOSE: Final = ("AGENTS.md",)
# Runs that the strict detector would take for a key in a name such as `imagegeneration002`.
_IDENTIFIER: Final = re.compile(r"[a-z0-9_.-]+")
_HEX: Final = re.compile(r"[0-9a-f]{16,}")
_UNBROKEN: Final = re.compile(r"[a-z0-9]{32,}")
_PARSE_ERRORS: Final = (OSError, SyntaxError, ValueError, RecursionError, MemoryError)


class IntegrationReview:
    """The folders of the repository at `repository`; `store` is that of the content, if any."""

    def __init__(self, repository: Path, store: Callable[[], str | None]) -> None:
        self._repository = repository
        self._folders = IntegrationFolders(repository, store)

    def review(self) -> tuple[list[str], list[Problem]]:
        """The folders reviewed and every breach found in them."""
        base = self._repository / FOLDER
        if not base.is_symlink() and not base.exists():
            return [], []
        if base.is_symlink() or not base.is_dir():
            return [], [_entry(FOLDER, FOLDER, "debe ser una carpeta real, no un enlace")]
        if reason := self._folders.closed():
            return [], [_entry(FOLDER, FOLDER, reason)]
        names: list[str] = []
        problems: list[Problem] = []
        for entry in sorted(base.iterdir()):
            path = shown_path(entry)
            mac_file = entry.name == ".DS_Store" and entry.is_file() and not entry.is_symlink()
            if mac_file or entry.name == "__pycache__":
                continue
            if entry.is_symlink():
                problems.append(_entry(path, path, "es un enlace"))
            elif entry.is_file() and entry.name in _LOOSE:
                continue
            elif not entry.is_dir() or entry.name.startswith("."):
                problems.append(_entry(path, path, "no se espera aquí: va en una carpeta"))
            elif not entry.name.startswith("_"):
                names.append(said(entry.name))
                try:
                    problems += self._folder(entry)
                except OSError:
                    problems.append(_entry(path, path, "no se puede leer la carpeta"))
        return names, problems

    def _folder(self, folder: Path) -> Iterator[Problem]:
        name = shown_path(folder)

        def problem(field: str, message: str, file: str) -> Problem:
            return Problem(name, field, f"{name}/{file}", message)

        found = self._folders.find(folder.name)
        if isinstance(found, Skipped):
            for field, message in found.problems:
                yield problem(field, message, "integration.yaml")
            if not found.problems:
                # Such as a folder inside the store: nothing else in it is read.
                yield problem("entry", found.reason, "")
                return
        adapter = declared_adapter(folder)
        code, links = _files(folder)
        for link in links:
            yield problem("entry", "es un enlace", _relative(link, folder))
        entry_file, _, function = (adapter or "").partition(":")
        if adapter and folder / entry_file not in code:
            yield problem("adapter", "nombra un archivo que no existe", entry_file)
        contract = False
        for file in code:
            shown = _relative(file, folder)
            # pytest runs `test_*.py`: a contract inherited in `conftest.py` tests nothing.
            is_contract_test = file.name.startswith("test_")
            is_test = is_contract_test or file.name == "conftest.py"
            is_adapter = adapter is not None and file == folder / entry_file
            if is_test and not is_adapter:
                contract = contract or (is_contract_test and self._uses_contract(file))
                continue
            try:
                source = _source(file)
                tree = ast.parse(source)
                secrets = sorted(set(_secret_lines(source, tree)))
            except _PARSE_ERRORS:
                yield problem("adapter", "no se puede leer como Python (máximo 256 KiB)", shown)
                continue
            for line in secrets:
                what = "tiene forma de credencial; escribe solo su nombre"
                yield problem("credential", f"línea {line}: {what}", shown)
            for line, used in forbidden_uses(tree):
                yield problem("imports", f"línea {line}: no se admite `{said(used)}`", shown)
            if is_adapter and not defines_function(tree, function):
                yield problem("adapter", f"no define la función `{said(function)}`", shown)
        if adapter and not contract:
            what = "ningún `test_*.py` hereda el contrato de su puerto, de `tests/support/`"
            yield problem("tests", what, "")

    def _uses_contract(self, test: Path) -> bool:
        try:
            used = list(inherited_contracts(ast.parse(_source(test))))
        except _PARSE_ERRORS:
            return False
        return any(self._exists(module, name) for module, name in used)

    def _exists(self, module: str, name: str) -> bool:
        try:
            tree = ast.parse(_source(self._repository / "tests" / "support" / f"{module}.py"))
        except _PARSE_ERRORS:
            return False
        return any(isinstance(node, ast.ClassDef) and node.name == name for node in tree.body)


def _entry(folder: str, path: str, message: str) -> Problem:
    return Problem(folder, "entry", path, message)


def _relative(file: Path, folder: Path) -> str:
    return "/".join(said(part) for part in file.relative_to(folder).parts)


def _files(folder: Path) -> tuple[list[Path], list[Path]]:
    """(Python files, links) inside a folder; no link is followed."""
    code: list[Path] = []
    links: list[Path] = []

    def fail(error: OSError) -> None:
        raise error

    for root, folders, files in os.walk(folder, onerror=fail):
        folders[:] = [name for name in folders if name != "__pycache__"]
        for name in [*folders, *files]:
            path = Path(root, name)
            if path.is_symlink():
                links.append(path)
            elif name.endswith(".py") and path.is_file():
                code.append(path)
    return sorted(code), sorted(links)


def _source(file: Path) -> bytes:
    """Bytes: the parser reads the declared encoding, as an import would."""
    if file.is_symlink():
        raise OSError("link")
    with file.open("rb") as stream:
        content = stream.read(MAX_CODE_BYTES + 1)
    if len(content) > MAX_CODE_BYTES:
        raise ValueError("too big")
    return content


def _secret_lines(source: bytes, tree: ast.AST) -> Iterator[int]:
    """The lines with something shaped like a credential, in a text or in a comment."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str | bytes):
            value = node.value
            if _is_key(value if isinstance(value, str) else value.decode("latin-1")):
                yield node.lineno
    try:
        for token in tokenize.tokenize(io.BytesIO(source).readline):
            if token.type == tokenize.COMMENT and looks_secret(token.string):
                yield token.start[0]
    except tokenize.TokenError as error:
        raise SyntaxError("unreadable") from error


def _is_key(value: str) -> bool:
    """Prose by known shapes; a single word, such as a token or an address, strictly."""
    if looks_secret(value):
        return True
    if len(value.split()) != 1:
        return False
    return has_secret_prefix(value) or any(
        looks_secret_strict(p) and (has_secret_prefix(p) or not _is_identifier(p))
        for p in value.split("/")
    )


def _is_identifier(word: str) -> bool:
    """Lowercase and digits, as the name of a model: not hexadecimal and no very long run."""
    return (
        _IDENTIFIER.fullmatch(word) is not None
        and _HEX.search(word) is None
        and _UNBROKEN.search(word) is None
    )
