"""The project rules must stay in step with the PRD and with the repository."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INITIATIVE = ROOT / "docs" / "initiative-content-creator"
PRD = INITIATIVE / "prd-content-creator" / "prd-content-creator.md"
BRIEF = INITIATIVE / "brief-content-creator" / "brief-content-creator.md"
CONSTITUTION = ROOT / "docs" / "constitution.md"
DECISIONS = ROOT / "docs" / "decisions.md"
FACTORY = ROOT / "factory.yml"
AGENT_DOCS = ["AGENTS.md", "CLAUDE.md", "src/mcc/AGENTS.md"]

INVARIANT_IDS = [f"INV-{number}" for number in range(1, 14)]
PROTECTED_PATHS = [
    ".github/workflows/",
    "factory.yml",
    "docs/constitution.md",
    "lefthook.yml",
    ".claude/hooks/",
    ".claude/settings.json",
    "scripts/media_guard.py",
    "scripts/ci_changes.py",
    "scripts/check_gate.py",
    "scripts/protected_paths_guard.py",
    "studio/engine/v1/",
    "pyproject.toml",
]


def invariants(text: str) -> dict[str, str]:
    """Return each invariant bullet as a single line, keyed by its identifier."""
    found = re.findall(r"^- \*\*(INV-\d+) — (.*(?:\n[ \t]+\S.*)*)", text, re.MULTILINE)
    return {identifier: " ".join(body.split()) for identifier, body in found}


def invariant_errors(prd: str, constitution: str) -> list[str]:
    expected, actual = invariants(prd), invariants(constitution)
    return [
        identifier
        for identifier in sorted(expected.keys() | actual.keys())
        if expected.get(identifier) != actual.get(identifier)
    ]


def make_targets(makefile: str) -> set[str]:
    return set(re.findall(r"^([A-Za-z][\w-]*):", makefile, re.MULTILINE))


def contract_errors(contract: dict[str, Any], root: Path) -> list[str]:
    """Name every component path or make target that does not exist."""
    errors: list[str] = []
    for name, component in contract["components"].items():
        directory = root / component.get("directory", ".")
        errors += [
            f"{name}: la ruta {path} no existe"
            for path in component["paths"]
            if not (root / path).exists()
        ]
        makefile = directory / "Makefile"
        targets = make_targets(makefile.read_text("utf-8")) if makefile.is_file() else set()
        errors += [
            f"{name}: el objetivo de make {target} no existe"
            for target in component["make_targets"]
            if target not in targets
        ]
    return errors


def broken_links(document: Path) -> list[str]:
    links = re.findall(r"\]\(([^)\s]+)\)", document.read_text("utf-8"))
    return [
        link
        for link in links
        if not link.startswith(("http://", "https://", "#"))
        and not (document.parent / link.split("#")[0]).exists()
    ]


def load_contract() -> dict[str, Any]:
    contract = yaml.safe_load(FACTORY.read_text("utf-8"))
    assert isinstance(contract, dict)
    return contract


def test_agents_file_is_short() -> None:
    assert len((ROOT / "AGENTS.md").read_text("utf-8").splitlines()) < 200


@pytest.mark.parametrize(
    "target",
    [
        "docs/constitution.md",
        "factory.yml",
        "docs/initiative-content-creator/tickets/",
    ],
)
def test_agents_file_links_the_essentials(target: str) -> None:
    assert f"]({target}" in (ROOT / "AGENTS.md").read_text("utf-8")


def test_agents_file_cites_the_check_command() -> None:
    assert "make check" in (ROOT / "AGENTS.md").read_text("utf-8")


def test_claude_file_includes_agents_file() -> None:
    assert (ROOT / "CLAUDE.md").read_text("utf-8").splitlines()[0] == "@AGENTS.md"


@pytest.mark.parametrize(
    "document",
    [*AGENT_DOCS, "README.md", "docs/constitution.md", "docs/decisions.md"],
)
def test_links_open(document: str) -> None:
    assert broken_links(ROOT / document) == []


def test_prd_has_the_thirteen_invariants() -> None:
    assert sorted(invariants(PRD.read_text("utf-8"))) == sorted(INVARIANT_IDS)


def test_constitution_copies_the_invariants_literally() -> None:
    assert invariant_errors(PRD.read_text("utf-8"), CONSTITUTION.read_text("utf-8")) == []


def test_changed_invariant_is_named(tmp_path: Path) -> None:
    changed = tmp_path / "constitution.md"
    original = CONSTITUTION.read_text("utf-8")
    changed.write_text(original.replace("nunca deben borrar", "no suelen borrar"), "utf-8")

    assert invariant_errors(PRD.read_text("utf-8"), changed.read_text("utf-8")) == ["INV-12"]


@pytest.mark.parametrize(
    "section",
    ["Flujo de trabajo", "Arquitectura", "Calidad", "Seguridad", "Definición de hecho"],
)
def test_constitution_has_the_method_sections(section: str) -> None:
    text = CONSTITUTION.read_text("utf-8")
    assert re.search(rf"^## \d+\. {section}$", text, re.MULTILINE)


def test_decisions_copy_the_brief() -> None:
    def rows(path: Path) -> list[str]:
        return re.findall(r"^\| D\d+ \|.*$", path.read_text("utf-8"), re.MULTILINE)

    assert len(rows(BRIEF)) == 11
    assert rows(DECISIONS) == rows(BRIEF)


def test_contract_matches_the_repository() -> None:
    contract = load_contract()

    assert contract["components"]
    assert contract_errors(contract, ROOT) == []


def test_contract_declares_the_python_component() -> None:
    python = load_contract()["components"]["python"]

    assert python["paths"] == [
        "src/mcc/",
        "tests/",
        "scripts/",
        "schemas/",
        ".claude/hooks/",
        "pyproject.toml",
        "uv.lock",
        "release-please-config.json",
        ".release-please-manifest.json",
        ".github/dependabot.yml",
        ".github/pull_request_template.md",
    ]
    assert python["make_targets"] == ["check", "contracts", "media-guard", "hooks", "gitleaks"]


def test_contract_declares_the_dashboard_component() -> None:
    dashboard = load_contract()["components"]["dashboard"]

    assert dashboard == {"paths": ["dashboard/"], "make_targets": ["dashboard"]}


def test_contract_declares_the_integrations_component() -> None:
    integrations = load_contract()["components"]["integrations"]

    assert integrations == {"paths": ["integrations/"], "make_targets": ["check"]}


@pytest.mark.parametrize("command", ["make hooks", "make contracts"])
def test_agents_file_cites_the_local_commands(command: str) -> None:
    assert command in (ROOT / "AGENTS.md").read_text("utf-8")


def test_contract_names_missing_path_and_target(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text("check:\n\ttrue\n", "utf-8")
    contract = {"components": {"probe": {"paths": ["absent/"], "make_targets": ["deploy"]}}}

    assert contract_errors(contract, tmp_path) == [
        "probe: la ruta absent/ no existe",
        "probe: el objetivo de make deploy no existe",
    ]


def test_contract_declares_the_protected_paths() -> None:
    assert load_contract()["agents"]["protected_paths"] == PROTECTED_PATHS


def test_the_fail_closed_requirement_says_when_a_job_may_be_skipped() -> None:
    epic = INITIATIVE / "tickets" / "epic-repo-foundation" / "epic-repo-foundation.md"
    pattern = re.compile(r"^- \*\*E01-REQ-05 .*(?:\n[ \t]+\S.*)*", re.MULTILINE)
    texts = [pattern.findall(path.read_text("utf-8")) for path in (PRD, epic)]

    assert texts[0] == texts[1] and len(texts[0]) == 1
    assert "saltado" in texts[0][0] and "`changes`" in texts[0][0]


def test_contract_declares_the_human_gates() -> None:
    contract = load_contract()

    assert contract["human_gates"] == ["spec"]
    assert contract["merge"] == {
        "integrator": "po",
        "requires": ["gate", "independent_agent_review"],
        "owner_when": ["spec_approval", "rule_change"],
        "status": "confirmed",
    }


def test_constitution_states_the_confirmed_merge_rule() -> None:
    text = " ".join(CONSTITUTION.read_text("utf-8").split())

    assert "OQ-2" not in text
    assert "integra la PO con `gate` en verde y la revisión de otro agente" in text
    assert "necesitan la aprobación de Miguel" in text


def test_decisions_record_the_merge_rule() -> None:
    text = DECISIONS.read_text("utf-8")

    assert re.search(r"^- 2026-12-23 — OQ-2 .*`gate`", text, re.MULTILINE)
