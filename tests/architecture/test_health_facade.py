"""AD-2: another module can offer a health check knowing only `mcc.shared.api`."""

from pathlib import Path

from mcc.shared.api import (
    HealthCheck,
    InstallHint,
    Probe,
    ProcessResult,
    ProcessRunner,
    ToolCheck,
)


class OwnCheck:
    name = "propia"
    profile = "studio"
    required = True

    @property
    def install(self) -> InstallHint:
        return InstallHint("orden linux", "orden macos")

    def probe(self) -> Probe:
        return Probe(True, "bien")


class Runner:
    def find(self, name: str, local: Path | None = None) -> str | None:
        return name

    def run(self, command: object) -> ProcessResult:
        return ProcessResult(0, "tool 1.0")


def test_a_module_implements_a_check_with_the_facade_alone() -> None:
    check: HealthCheck = OwnCheck()

    assert check.probe() == Probe(True, "bien")


def test_a_module_declares_a_tool_check_with_the_facade_alone() -> None:
    runner: ProcessRunner = Runner()
    check: HealthCheck = ToolCheck("tool", InstallHint("a", "b"), runner)

    assert check.probe().ok
