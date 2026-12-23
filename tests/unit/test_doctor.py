"""E01-REQ-12: the doctor, with every probe of the machine in memory."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from mcc.cli.application.doctor import run_doctor
from mcc.shared.api import CommandError, CommandResult, HealthCheck, InstallHint, Probe
from mcc.shared.application.health import ProcessResult
from mcc.shared.wiring import core_health_checks

HOOKS = Path(".git/hooks")


class FakeRunner:
    def __init__(self, missing: Sequence[str] = (), broken: Sequence[str] = ()) -> None:
        self.missing = set(missing)
        self.broken = set(broken)
        self.local_searches: dict[str, Path | None] = {}

    def find(self, name: str, local: Path | None = None) -> str | None:
        self.local_searches[name] = local
        return None if name in self.missing else f"/fake/{name}"

    def run(self, command: Sequence[str]) -> ProcessResult:
        name = Path(command[0]).name
        if name in self.broken:
            return ProcessResult(1, "")
        if command[1:2] == ["rev-parse"]:
            return ProcessResult(0, f"{HOOKS}\n")
        return ProcessResult(0, f"{name} 1.2.3\nmás líneas\n")


class FakeHooks:
    def __init__(self, *installed: str) -> None:
        names = installed or ("pre-commit", "commit-msg", "pre-push")
        self.files = {HOOKS / name: "#!/bin/sh\ncall_lefthook run\n" for name in names}

    def read(self, path: Path) -> str | None:
        return self.files.get(path)


def checks(
    runner: FakeRunner | None = None,
    hooks: FakeHooks | None = None,
    python: tuple[int, int] = (3, 13),
) -> tuple[HealthCheck, ...]:
    return core_health_checks(runner or FakeRunner(), hooks or FakeHooks(), python)


def doctor(
    items: Sequence[HealthCheck], profile: str = "core", system: str = "Linux"
) -> tuple[CommandResult | None, CommandError | None]:
    try:
        return run_doctor(items, profile, system), None
    except CommandError as error:
        return None, error


def by_name(data: object) -> dict[str, dict[str, object]]:
    assert isinstance(data, dict)
    return {check["name"]: check for check in data["checks"]}


def test_a_complete_machine_reports_every_check_as_ok() -> None:
    result, error = doctor(checks())

    assert error is None and result is not None
    report = by_name(result.data)
    assert list(report) == ["uv", "python", "git", "lefthook", "gitleaks", "git-hooks"]
    assert {check["status"] for check in report.values()} == {"ok"}
    assert {check["install"] for check in report.values()} == {None}
    assert report["uv"]["detail"] == "uv 1.2.3"
    assert result.data["profile"] == "core"


@pytest.mark.parametrize(
    ("system", "tool", "command"),
    [
        ("Linux", "git", "sudo apt-get install -y git"),
        ("Darwin", "git", "xcode-select --install"),
        ("Linux", "uv", "pipx install uv==0.11.32"),
        ("Darwin", "uv", "brew install uv"),
        ("Linux", "gitleaks", "make gitleaks"),
        ("Darwin", "gitleaks", "make gitleaks"),
        ("Linux", "lefthook", "uv sync --locked"),
    ],
)
def test_a_missing_tool_is_named_with_the_command_of_the_system(
    system: str, tool: str, command: str
) -> None:
    _, error = doctor(checks(FakeRunner(missing=[tool])), system=system)

    assert error is not None and error.data is not None
    assert error.code == "TOOL_MISSING"
    check = by_name(error.data)[tool]
    assert check["status"] == "missing"
    assert check["install"] == command
    assert command in error.hint
    assert error.text is not None
    assert tool in error.text and command in error.text


def test_every_missing_tool_is_reported_in_one_run() -> None:
    _, error = doctor(checks(FakeRunner(missing=["uv", "gitleaks"])))

    assert error is not None and error.data is not None
    assert error.details["missing"] == ["uv", "gitleaks"]
    report = by_name(error.data)
    assert [n for n, c in report.items() if c["status"] == "missing"] == ["uv", "gitleaks"]
    assert len(report) == 6


def test_a_tool_that_does_not_answer_counts_as_missing() -> None:
    _, error = doctor(checks(FakeRunner(broken=["lefthook"])))

    assert error is not None
    assert error.details["missing"] == ["lefthook"]


def test_an_old_python_is_missing() -> None:
    _, error = doctor(checks(python=(3, 12)))

    assert error is not None
    assert error.details["missing"] == ["python"]
    assert "uv python install 3.13" in error.hint


@pytest.mark.parametrize("installed", [("pre-commit",), ("pre-commit", "commit-msg")])
def test_missing_hooks_are_a_warning_with_make_hooks(installed: tuple[str, ...]) -> None:
    result, error = doctor(checks(hooks=FakeHooks(*installed)))

    assert error is None and result is not None
    check = by_name(result.data)["git-hooks"]
    assert check["status"] == "warning"
    assert check["required"] is False
    assert check["install"] == "make hooks"
    assert "make hooks" in result.text


def test_a_hook_that_does_not_call_lefthook_is_not_installed() -> None:
    hooks = FakeHooks()
    hooks.files[HOOKS / "pre-push"] = "#!/bin/sh\nexit 0\n"

    result, _ = doctor(checks(hooks=hooks))

    assert result is not None
    assert by_name(result.data)["git-hooks"]["status"] == "warning"


@pytest.mark.parametrize("runner", [FakeRunner(missing=["git"]), FakeRunner(broken=["git"])])
def test_without_a_working_git_the_hooks_cannot_be_confirmed(runner: FakeRunner) -> None:
    _, error = doctor(checks(runner))

    assert error is not None and error.data is not None
    assert by_name(error.data)["git-hooks"]["status"] == "warning"


def test_the_pinned_tools_are_also_looked_for_in_the_project_environment() -> None:
    runner = FakeRunner()

    doctor(checks(runner))

    assert runner.local_searches["gitleaks"] == Path(".venv/bin")
    assert runner.local_searches["lefthook"] == Path(".venv/bin")
    assert runner.local_searches["uv"] is None


def test_an_unknown_profile_is_wrong_usage() -> None:
    _, error = doctor(checks(), profile="studio")

    assert error is not None
    assert error.code == "USAGE_ERROR"
    assert "core" in error.hint


def test_only_the_checks_of_the_profile_run() -> None:
    class Other:
        name = "otra"
        profile = "studio"
        required = True
        install = checks()[0].install

        def probe(self) -> object:
            raise AssertionError("must not run")

    result, error = doctor([*checks(), Other()])  # type: ignore[list-item]

    assert error is None and result is not None
    assert "otra" not in by_name(result.data)


class Exploding:
    name = "rota"
    profile = "core"
    install = InstallHint("arregla", "arregla")

    def __init__(self, required: bool) -> None:
        self.required = required

    def probe(self) -> Probe:
        raise PermissionError("permiso denegado")


def test_a_check_that_raises_fails_alone_and_the_report_stays_complete() -> None:
    _, error = doctor([Exploding(required=True), *checks(FakeRunner(missing=["uv"]))])

    assert error is not None and error.data is not None
    assert error.code == "TOOL_MISSING"
    assert error.details["missing"] == ["rota", "uv"]
    report = by_name(error.data)
    assert len(report) == 7
    assert report["rota"]["status"] == "missing"
    assert "permiso denegado" in str(report["rota"]["detail"])
    assert report["rota"]["install"] == "arregla"


def test_an_optional_check_that_raises_only_warns() -> None:
    result, error = doctor([*checks(), Exploding(required=False)])

    assert error is None and result is not None
    assert by_name(result.data)["rota"]["status"] == "warning"
