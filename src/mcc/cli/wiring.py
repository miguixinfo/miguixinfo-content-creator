"""Composition root of the `mcc` command."""

import io
import os
import platform
import sys
from collections.abc import Sequence

import typer

from mcc.brain import wiring as brain
from mcc.cli.adapters.inbound.app import build_app, command_paths
from mcc.cli.adapters.inbound.runner import run
from mcc.cli.adapters.outbound.package_version import PackageVersion
from mcc.cli.adapters.outbound.skill_folders import SkillFolders
from mcc.cli.application.doctor import run_doctor
from mcc.cli.application.skills import SkillLinksCheck, lint_skills
from mcc.cli.application.status import Sections, report_status
from mcc.cli.application.version import report_version
from mcc.editing import wiring as editing
from mcc.integrations import wiring as integrations
from mcc.media import wiring as media
from mcc.metrics import wiring as metrics
from mcc.migration import wiring as migration
from mcc.publishing import wiring as publishing
from mcc.shared.api import CommandResult, SchemaDocument
from mcc.shared.wiring import contract_documents as shared_documents
from mcc.shared.wiring import (
    export_contracts,
    health_checks,
    ndjson_logging,
    process_runner,
    project_root,
    serialize_envelope,
)
from mcc.storage import wiring as storage
from mcc.studio import wiring as studio
from mcc.voice import wiring as voice
from mcc.workspace import wiring as workspace


def create_app() -> typer.Typer:
    source = PackageVersion()

    def lint() -> CommandResult:
        # The cited `mcc` orders are checked against this same application.
        return lint_skills(SkillFolders(project_root()), command_paths(app))

    videos = workspace.video_commands(
        studio.proofs(voice.script_is_valid, process_runner(), project_root, os.environ)
    )
    studio.add_video_commands(videos, process_runner(), project_root, os.environ)
    app = build_app(
        lambda: report_version(source),
        lambda directory: export_contracts(directory, _module_documents()),
        _doctor,
        _status,
        integrations.integration_diagnosis(project_root),
        publishing.account_diagnosis,
        lint,
        {
            "account": workspace.account_commands(),
            "asset": workspace.asset_commands(),
            "brain": brain.brain_commands(project_root),
            "budget": integrations.budget_commands(),
            "config": workspace.config_commands(),
            "media": editing.media_commands(),
            "index": workspace.index_commands(),
            "integrations": integrations.integration_commands(project_root),
            "metrics": metrics.metrics_commands(),
            "migrate": migration.migrate_commands(project_root, studio.render_control),
            "project": workspace.project_commands(),
            "publish": publishing.publish_commands(studio.render_control),
            "queue": publishing.queue_commands(studio.render_control),
            "script": voice.script_commands(),
            "sync": storage.sync_commands(os.environ, publishing.check_publication),
            "video": videos,
            "voice": voice.voice_commands(),
        },
    )
    return app


def contract_documents() -> tuple[SchemaDocument, ...]:
    """Every file of `schemas/`: those of `shared` and those of each module (AD-8)."""
    return (*shared_documents(), *_module_documents())


def _module_documents() -> tuple[SchemaDocument, ...]:
    return (
        *workspace.contract_documents(),
        *brain.contract_documents(),
        *integrations.contract_documents(),
        *storage.contract_documents(),
        *voice.contract_documents(),
        *studio.contract_documents(),
        *publishing.contract_documents(),
        *metrics.contract_documents(),
        *migration.contract_documents(),
        *editing.contract_documents(),
    )


def _status(project_id: str) -> CommandResult:
    sections = Sections(
        lambda project: workspace.project_state(project).data["project"],
        workspace.store_paused,
        lambda account: workspace.account_publishing(account).credential_status,
        lambda account: publishing.queue_state(account, studio.render_control).data,
        lambda account: metrics.pending_measurements(account),
        lambda project: integrations.budget_status(project).data,
    )
    return report_status(sections, project_id)


def _doctor(profile: str) -> CommandResult:
    # Each module adds its own checks here.
    checks = (
        *health_checks(),
        SkillLinksCheck(SkillFolders(project_root())),
        *workspace.health_checks(),
        *media.health_checks(process_runner()),
        *voice.health_checks(),
        *studio.health_checks(process_runner(), project_root, os.environ),
        *storage.health_checks(project_root, os.environ),
    )
    return run_doctor(checks, profile, platform.system())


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
    # The output is UTF-8 whatever the locale says. Logs escape what UTF-8 cannot hold.
    for stream, errors in ((sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors=errors)
    sys.exit(execute(create_app(), sys.argv[1:]))


# `python -m mcc.cli.wiring`, for `make contracts` to use the interpreter it is given.
if __name__ == "__main__":
    main()
