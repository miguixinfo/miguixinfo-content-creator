"""Composition root of the `mcc` command."""

import io
import platform
import sys
from collections.abc import Sequence

import typer

from mcc.cli.adapters.inbound.app import build_app
from mcc.cli.adapters.inbound.runner import run
from mcc.cli.adapters.outbound.package_version import PackageVersion
from mcc.cli.application.doctor import run_doctor
from mcc.cli.application.version import report_version
from mcc.shared.api import CommandResult
from mcc.shared.wiring import (
    export_contracts,
    health_checks,
    ndjson_logging,
    serialize_envelope,
)


def create_app() -> typer.Typer:
    source = PackageVersion()
    return build_app(lambda: report_version(source), export_contracts, _doctor)


def _doctor(profile: str) -> CommandResult:
    # Each module adds its own checks here.
    return run_doctor(health_checks(), profile, platform.system())


def execute(app: typer.Typer, argv: Sequence[str]) -> int:
    version = PackageVersion().installed_version()
    return run(
        app,
        argv,
        version=version,
        logging_scope=ndjson_logging,
        serialize=serialize_envelope,
    )


def main() -> None:
    # The output is UTF-8 whatever the locale says.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    sys.exit(execute(create_app(), sys.argv[1:]))
