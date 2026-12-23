import json

import pytest
import typer

from mcc.cli.api import create_app, execute


def test_execute_reports_the_full_path_of_a_nested_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app()
    group = typer.Typer()
    app.add_typer(group, name="voice")

    @group.command()
    def take() -> None:
        raise typer.Exit(3)

    # A command that bypasses the envelope is a programming error.
    assert execute(app, ["voice", "take"]) == 1
    document = json.loads(capsys.readouterr().out)
    assert document["command"] == "voice take"
    assert document["error"]["code"] == "INTERNAL_ERROR"


def test_execute_restores_the_logging_configuration(capsys: pytest.CaptureFixture[str]) -> None:
    import logging

    before = list(logging.getLogger().handlers)

    assert execute(create_app(), ["--version"]) == 0
    assert logging.getLogger().handlers == before
