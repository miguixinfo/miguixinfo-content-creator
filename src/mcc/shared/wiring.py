"""Builds the shared adapters. Only `cli` calls this."""

import sys
from collections.abc import Sequence
from pathlib import Path

from mcc.shared.adapters.outbound.contracts import contract_documents, serialize_envelope
from mcc.shared.adapters.outbound.machine import (
    HookFolder,
    SubprocessRunner,
    repository_root,
)
from mcc.shared.adapters.outbound.ndjson_logging import ndjson_logging
from mcc.shared.adapters.outbound.schema_files import SchemaFolder
from mcc.shared.application.health import (
    GitHooksCheck,
    HealthCheck,
    HookReader,
    ProcessRunner,
    PythonCheck,
    ToolCheck,
)
from mcc.shared.application.schema_export import export_schemas
from mcc.shared.domain.envelope import CommandResult
from mcc.shared.domain.health import InstallHint
from mcc.shared.domain.schema import SchemaDocument

# Where `uv sync` and `make gitleaks` leave the pinned versions, as the git hooks expect.
LOCAL_TOOLS = Path(".venv/bin")
# Same version as in scripts/bootstrap.sh.
UV_VERSION = "0.11.32"

__all__ = [
    "contract_documents",
    "core_health_checks",
    "export_contracts",
    "health_checks",
    "ndjson_logging",
    "process_runner",
    "project_root",
    "serialize_envelope",
]


def export_contracts(directory: Path, others: Sequence[SchemaDocument] = ()) -> CommandResult:
    """Its own contracts and those of the modules above it, which `cli` gathers."""
    return export_schemas((*contract_documents(), *others), SchemaFolder(directory))


def project_root() -> Path:
    """The repository that holds the current folder."""
    return repository_root(Path.cwd())


def process_runner() -> ProcessRunner:
    return SubprocessRunner()


def health_checks() -> tuple[HealthCheck, ...]:
    """The checks `shared` offers to `mcc doctor`, on this machine."""
    local = project_root() / LOCAL_TOOLS
    return core_health_checks(SubprocessRunner(), HookFolder(), sys.version_info[:2], local)


def core_health_checks(
    runner: ProcessRunner,
    hooks: HookReader,
    python: tuple[int, int],
    local: Path = LOCAL_TOOLS,
) -> tuple[HealthCheck, ...]:
    """Profile `core`: what it takes to develop."""
    make_hooks = InstallHint("make hooks", "make hooks")
    make_gitleaks = InstallHint("make gitleaks", "make gitleaks")
    uv_sync = InstallHint("uv sync --locked", "uv sync --locked")
    uv_python = InstallHint("uv python install 3.13", "uv python install 3.13")
    uv = InstallHint(f"pipx install uv=={UV_VERSION}", "brew install uv")
    git = InstallHint("sudo apt-get install -y git", "xcode-select --install")
    return (
        ToolCheck("uv", uv, runner),
        PythonCheck(python, (3, 13), uv_python),
        ToolCheck("git", git, runner),
        ToolCheck("lefthook", uv_sync, runner, version_argument="version", local=local),
        ToolCheck("gitleaks", make_gitleaks, runner, version_argument="version", local=local),
        GitHooksCheck(runner, hooks, make_hooks, ("pre-commit", "commit-msg", "pre-push")),
    )
