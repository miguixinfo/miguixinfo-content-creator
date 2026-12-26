"""`mcc integrations validate`: every breach of the contract of every folder (E09-REQ-03)
and of the MCP configuration of the repository (E09-REQ-09)."""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Protocol

from mcc.integrations.domain.declaration import Problem
from mcc.shared.api import INTEGRATION_INVALID, CommandError, CommandResult


class Review(Protocol):
    def review(self) -> tuple[list[str], list[Problem]]:
        """The folders reviewed and their breaches. No code of an integration is run."""
        ...


class ConfigReview(Protocol):
    def review(self) -> list[Problem]:
        """Breaches of `.mcp.json` and the `guard.json` files. Nothing is launched."""
        ...


def validate_integrations(folders: Review, mcp: ConfigReview) -> CommandResult:
    names, problems = folders.review()
    problems += mcp.review()
    problems.sort(key=lambda problem: (problem.folder, problem.field))
    data = {"integrations": names, "problems": [asdict(problem) for problem in problems]}
    text = _text(len(names), problems)
    if problems:
        named = ", ".join(dict.fromkeys(f"{p.folder} ({p.field})" for p in problems))
        raise CommandError(
            INTEGRATION_INVALID,
            f"Hay integraciones o configuración de MCP no válidas: {named}.",
            "Corrige cada fallo y repite `mcc integrations validate`.",
            details={"path": problems[0].path, "problems": data["problems"]},
            data=data,
            text=text,
        )
    return CommandResult(data=data, text=text)


def _text(count: int, problems: Sequence[Problem]) -> str:
    lines = [f"Integraciones revisadas: {count}."]
    lines += [f"  {p.folder} ({p.field}): {p.message}" for p in problems]
    return "\n".join(lines)
