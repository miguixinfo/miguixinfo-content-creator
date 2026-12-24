"""Story 4.6: Node, Chrome and the packages of the studio for `mcc doctor --profile studio`,
with the machine in memory."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.application.doctor import run_doctor
from mcc.shared.api import CommandError, ProcessResult
from mcc.studio import wiring
from mcc.studio.application.health import CHROME_PLACES, MINIMUM_NODE

ROOT = Path(__file__).resolve().parents[2]


class Machine:
    """What is installed: each executable and what its `--version` says."""

    def __init__(self, **found: str) -> None:
        self.found = found

    def find(self, name: str, local: Path | None = None) -> str | None:
        return name if name in self.found else None

    def run(self, command: Sequence[str]) -> ProcessResult:
        said = self.found[command[0]]
        return ProcessResult(1, "") if said == "broken" else ProcessResult(0, f"{said}\n")


def studio(root: Path, installed: dict[str, str] | None = None) -> Path:
    """A repository with a lock of three packages, one of them of another platform."""
    lock: dict[str, Any] = {
        "packages": {
            "": {"name": "mcc-studio"},
            "node_modules/gsap": {"version": "3.15.0"},
            "node_modules/a/node_modules/b": {"version": "2.0.0"},
            "node_modules/other-os": {"version": "1.0.0", "optional": True},
        }
    }
    (root / "studio").mkdir(parents=True)
    (root / "studio" / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    for name, version in (installed or {}).items():
        folder = root / "studio" / "node_modules" / name
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    return root


GOOD = {"gsap": "3.15.0", "a/node_modules/b": "2.0.0"}


def doctor(machine: Machine, root: Path, chrome: str = "") -> dict[str, dict[str, Any]]:
    checks = wiring.health_checks(machine, lambda: root, {"MCC_CHROME_PATH": chrome})
    try:
        data: Any = run_doctor(checks, "studio", "Linux").data
    except CommandError as error:
        assert error.code == "TOOL_MISSING"
        data = error.data
    return {check["name"]: check for check in data["checks"]}


def statuses(report: dict[str, dict[str, Any]]) -> dict[str, str]:
    return {name: check["status"] for name, check in report.items()}


def test_a_machine_with_everything_passes(tmp_path: Path) -> None:
    machine = Machine(node="v22.19.0", chromium="Chromium 1")

    report = doctor(machine, studio(tmp_path, GOOD))

    assert statuses(report) == {"node": "ok", "chrome": "ok", "studio-packages": "ok"}
    assert "chromium" in report["chrome"]["detail"]


def test_each_thing_that_is_missing_has_its_own_finding(tmp_path: Path) -> None:
    report = doctor(Machine(), studio(tmp_path))

    assert statuses(report) == {
        "node": "missing",
        "chrome": "missing",
        "studio-packages": "missing",
    }
    assert "no se encuentra" in report["node"]["detail"]
    assert "MCC_CHROME_PATH" in report["chrome"]["detail"]
    assert all(place in report["chrome"]["detail"] for place in CHROME_PLACES)
    assert report["studio-packages"]["install"] == "scripts/bootstrap.sh"


@pytest.mark.parametrize(
    ("said", "ok"),
    [("v22.19.0", True), ("v24.0.0", True), ("v22.18.9", False), ("v20.11.1", False),
     ("broken", False), ("nightly", False)],
)  # fmt: skip
def test_node_must_be_recent_enough(tmp_path: Path, said: str, ok: bool) -> None:
    report = doctor(Machine(node=said), studio(tmp_path, GOOD))

    assert report["node"]["status"] == ("ok" if ok else "missing")
    assert ok or "22.19" in report["node"]["detail"]


def test_the_minimum_of_node_is_the_one_of_the_package() -> None:
    package = json.loads((ROOT / "studio" / "package.json").read_text("utf-8"))

    assert package["engines"]["node"] == ">=" + ".".join(map(str, MINIMUM_NODE))


def test_the_variable_wins_over_the_usual_places(tmp_path: Path) -> None:
    machine = Machine(**{"/opt/mine": "Mine 1", "google-chrome": "Chrome 1"})

    report = doctor(machine, studio(tmp_path, GOOD), chrome="/opt/mine")

    assert report["chrome"]["detail"] == "Mine 1 (/opt/mine)"


@pytest.mark.parametrize("answer", [None, "broken"])
def test_a_variable_that_does_not_work_is_not_replaced_by_another_browser(
    tmp_path: Path, answer: str | None
) -> None:
    found = {"google-chrome": "Chrome 1"} | ({"/opt/mine": answer} if answer else {})

    report = doctor(Machine(**found), studio(tmp_path, GOOD), chrome="/opt/mine")

    assert report["chrome"]["status"] == "missing"
    assert "MCC_CHROME_PATH" in report["chrome"]["detail"]
    assert "/opt/mine" in report["chrome"]["detail"]


@pytest.mark.parametrize(
    ("installed", "wrong"),
    [
        ({"gsap": "3.14.0", "a/node_modules/b": "2.0.0"}, "gsap"),
        ({"gsap": "3.15.0"}, "a/node_modules/b"),
        (GOOD | {"other-os": "0.9.0"}, "other-os"),
    ],
)
def test_packages_that_are_not_those_of_the_lock_are_named(
    tmp_path: Path, installed: dict[str, str], wrong: str
) -> None:
    report = doctor(Machine(), studio(tmp_path, installed))

    assert report["studio-packages"]["status"] == "missing"
    assert wrong in report["studio-packages"]["detail"]


def test_without_a_lock_that_can_be_read_the_packages_are_not_ok(tmp_path: Path) -> None:
    report = doctor(Machine(), tmp_path)

    assert report["studio-packages"]["status"] == "missing"
