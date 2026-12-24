"""E03-REQ-03.1 to 03.4, 03.8, 03.9 and INV-11, INV-13: `mcc brain new`."""

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from mcc.brain.adapters.outbound.cards import CardFiles
from mcc.brain.application.cards import read_card
from mcc.brain.domain.cards import GENERAL_TYPES, CardType
from mcc.shared.api import CommandError, looks_secret
from tests.support.brain import ROOT, Sandbox, sandbox, snapshot

# Built in two pieces so that the repository scanner does not take the fixture for a real one.
SECRET = "ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x"
TOOL = ("brain", "new", "tool", "editor", "--summary", "Editor inventado.", "--general")
LEARNING = (
    *("brain", "new", "learning", "gancho-corto", "--summary", "Gancho corto."),
    *("--platform", "instagram", "--niche", "faros", "--project", "viajes"),
)


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    return sandbox(tmp_path, monkeypatch, capsys)


def check(path: Path, card_type: CardType, project_id: str | None = None) -> None:
    today = datetime.now(UTC).date()
    read_card(CardFiles(), path.read_bytes(), path.name, card_type, project_id, today)


def test_each_scope_gets_its_card_and_the_other_does_not_change(box: Sandbox) -> None:
    store = snapshot(box.store)
    exit_code, document = box.run(*TOOL)

    assert (exit_code, document["command"]) == (0, "brain new")
    data = document["data"]
    assert data["changed"] is True
    assert data["card"]["path"] == "brain/tools/editor.md"
    assert (data["card"]["status"], data["card"]["name"]) == ("por-decidir", "editor")
    assert data["card"]["updated"] == datetime.now(UTC).date().isoformat()
    check(box.repo / "brain" / "tools" / "editor.md", CardType.TOOL)
    assert snapshot(box.store) == store

    general = snapshot(box.repo)
    exit_code, document = box.run(*LEARNING)

    assert exit_code == 0, document
    card = box.brain("viajes") / "learnings" / "gancho-corto.md"
    assert document["data"]["card"]["path"] == "projects/viajes/brain/learnings/gancho-corto.md"
    assert document["data"]["card"]["status"] == "hipotesis"
    check(card, CardType.LEARNING, "viajes")
    assert "project_id: viajes" in card.read_text(encoding="utf-8")
    assert snapshot(box.repo) == general
    assert not box.brain("astro").exists()


@pytest.mark.parametrize(
    ("card_type", "scope", "path"),
    [
        ("method", None, "brain/methods/x.md"),
        ("platform", None, "brain/platforms/x.md"),
        ("niche", None, "brain/niches/x.md"),
        ("niche", "viajes", "projects/viajes/brain/niche.md"),
        ("voice", "viajes", "projects/viajes/brain/voice.md"),
        ("platform", "viajes", "projects/viajes/brain/platforms/x.md"),
        ("tool", "viajes", "projects/viajes/brain/tools/x.md"),
    ],
)
def test_every_type_has_its_folder_and_a_valid_template(
    box: Sandbox, card_type: str, scope: str | None, path: str
) -> None:
    where = ("--general",) if scope is None else ("--project", scope)
    exit_code, document = box.run("brain", "new", card_type, "x", "--summary", "Uno.", *where)

    assert exit_code == 0, document
    assert document["data"]["card"]["path"] == path
    base = box.repo if scope is None else box.store
    check(base / path, CardType(card_type), scope)


@pytest.mark.parametrize(
    "where",
    [(), ("--general", "--project", "viajes")],
    ids=["none", "both"],
)
def test_the_scope_is_explicit(box: Sandbox, where: tuple[str, ...]) -> None:
    before = snapshot(box.store), snapshot(box.repo)

    exit_code, document = box.run("brain", "new", "tool", "x", "--summary", "Uno.", *where)

    assert (exit_code, document["error"]["code"]) == (2, "USAGE_ERROR")
    assert (snapshot(box.store), snapshot(box.repo)) == before


@pytest.mark.parametrize(
    "args",
    [
        ("voice", "x", "--general"),
        ("learning", "x", "--general"),
        ("method", "x", "--project", "viajes"),
        ("tool", "x", "--platform", "instagram", "--general"),
    ],
)
def test_a_type_or_option_that_does_not_fit_the_scope_is_wrong_usage(
    box: Sandbox, args: tuple[str, ...]
) -> None:
    before = snapshot(box.store), snapshot(box.repo)

    assert box.run("brain", "new", *args, "--summary", "Uno.")[0] == 2
    assert (snapshot(box.store), snapshot(box.repo)) == before


def test_repeating_changes_nothing_and_a_taken_name_is_a_conflict(box: Sandbox) -> None:
    box.run(*LEARNING)
    card = box.brain("viajes") / "learnings" / "gancho-corto.md"
    # What the agent writes and another day's date are not part of the order.
    text = card.read_text(encoding="utf-8").replace("hipotesis", "indicio") + "\nMás texto.\n"
    card.write_text(text.replace(str(datetime.now(UTC).date()), "2026-01-02"), encoding="utf-8")
    before = snapshot(box.store)

    exit_code, document = box.run(*LEARNING)
    assert (exit_code, document["data"]["changed"]) == (0, False)
    # A grade written by hand has no proof, so it counts as `hipotesis` (E03-REQ-10.9).
    assert document["data"]["card"]["status"] == "hipotesis"

    for change in (("--summary", "Otro."), ("--platform", "youtube"), ("--name", "Otro")):
        exit_code, document = box.run(*LEARNING, *change)
        assert (exit_code, document["error"]["code"]) == (5, "ALREADY_EXISTS"), change
    assert snapshot(box.store) == before


def test_a_project_has_one_niche(box: Sandbox) -> None:
    order = ("brain", "new", "niche", "faros", "--summary", "Faros.", "--project", "viajes")
    assert box.run(*order)[0] == 0

    exit_code, _ = box.run(
        "brain", "new", "niche", "trenes", "--summary", "Faros.", "--project", "viajes"
    )

    assert exit_code == 5


def test_a_broken_card_under_that_name_is_reported_and_kept(box: Sandbox) -> None:
    box.run(*TOOL)
    card = box.repo / "brain" / "tools" / "editor.md"
    card.write_text(f"---\ntoken: {SECRET}\n---\n", encoding="utf-8")

    exit_code, document = box.run(*TOOL)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    assert document["error"]["details"] == {"path": "brain/tools/editor.md", "field": "token"}
    assert SECRET not in str(document)
    assert card.read_text(encoding="utf-8") == f"---\ntoken: {SECRET}\n---\n"


@pytest.mark.parametrize(
    ("order", "code"),
    [
        (("tool", "Mi_Ficha", "--summary", "Uno."), "INVALID_IDENTIFIER"),
        (("tool", "../x", "--summary", "Uno."), "INVALID_IDENTIFIER"),
        (("tool", "a" * 65, "--summary", "Uno."), "INVALID_IDENTIFIER"),
        (("tool", "x", "--summary", "  "), "CARD_INVALID"),
        (("tool", "x", "--summary", "dos\nlíneas"), "CARD_INVALID"),
        (("tool", "x", "--summary", f"clave {SECRET}"), "CARD_INVALID"),
        (("tool", "x", "--summary", "Uno.", "--name", SECRET), "CARD_INVALID"),
        (("tool", "sk-ab3def6hij9lmn2pqr5t", "--summary", "Uno."), "CARD_INVALID"),
    ],
)
def test_a_refused_order_writes_and_repeats_nothing(
    box: Sandbox, order: tuple[str, ...], code: str
) -> None:
    before = snapshot(box.store), snapshot(box.repo)

    exit_code, document = box.run("brain", "new", *order, "--general")

    assert (exit_code, document["error"]["code"]) == (3, code)
    assert SECRET not in str(document) and "sk-ab3" not in str(document)
    assert (snapshot(box.store), snapshot(box.repo)) == before


@pytest.mark.parametrize("order", [TOOL, LEARNING], ids=["general", "project"])
def test_a_dry_run_returns_the_plan_and_writes_nothing(
    box: Sandbox, order: tuple[str, ...]
) -> None:
    before = snapshot(box.store.parent)

    exit_code, document = box.run(*order, "--dry-run")

    assert exit_code == 0
    path = document["data"]["card"]["path"]
    assert document["data"]["plan"] == {"creates": [path]}
    assert document["data"]["changed"] is False
    assert snapshot(box.store.parent) == before

    box.run(*order)
    document = box.run(*order, "--dry-run")[1]
    assert document["data"]["plan"] == {"creates": []}


def test_an_archived_or_unknown_project_gets_no_card(box: Sandbox) -> None:
    assert box.run("project", "archive", "viajes")[0] == 0
    before = snapshot(box.store)

    assert box.run(*LEARNING)[1]["error"]["code"] == "INVALID_TRANSITION"
    unknown = box.run("brain", "new", "tool", "x", "--summary", "U.", "--project", "nadie")
    assert unknown[0] == 4
    assert snapshot(box.store) == before


def test_a_linked_card_is_not_followed_into_another_project(box: Sandbox) -> None:
    box.run("brain", "new", "tool", "x", "--summary", "Uno.", "--project", "astro")
    folder = box.brain("viajes") / "tools"
    folder.mkdir(parents=True)
    (folder / "x.md").symlink_to(box.brain("astro") / "tools" / "x.md")
    before = snapshot(box.store)

    exit_code, document = box.run(
        "brain", "new", "tool", "x", "--summary", "Uno.", "--project", "viajes"
    )

    assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT")
    assert snapshot(box.store) == before


def test_without_brain_or_template_in_the_repository_it_exits_3(box: Sandbox) -> None:
    (box.repo / "brain" / "templates" / "tool.md").unlink()
    exit_code, document = box.run(*TOOL)
    assert (exit_code, document["error"]["code"]) == (3, "BRAIN_NOT_FOUND")

    (box.repo / ".git").rmdir()
    assert box.run(*LEARNING)[1]["error"]["code"] == "BRAIN_NOT_FOUND"
    assert not box.brain("viajes").exists()


def cards_of_the_repository(brain: Path) -> list[str]:
    """What is wrong in the general cards, staleness aside: CI must not depend on the day."""
    folders = {"methods": "method", "platforms": "platform", "tools": "tool", "niches": "niche"}
    problems = []
    for folder, card_type in folders.items():
        for path in sorted((brain / folder).glob("*.md")):
            try:
                check(path, CardType(card_type))
            except CommandError as error:
                problems.append(error.message)
    return problems


def test_the_cards_and_templates_of_the_repository_are_valid(tmp_path: Path) -> None:
    assert cards_of_the_repository(ROOT / "brain") == []
    for path in (ROOT / "brain").rglob("*"):
        assert path.is_dir() or (path.suffix == ".md" and not path.is_symlink())
        assert path.is_dir() or not looks_secret(path.read_text(encoding="utf-8"))
    templates = {path.stem for path in (ROOT / "brain" / "templates").iterdir()}
    assert templates == {*(t.value for t in GENERAL_TYPES), "voice", "learning"}

    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "x.md").write_text("sin cabecera\n", encoding="utf-8")
    assert len(cards_of_the_repository(tmp_path)) == 1


@pytest.mark.parametrize("kind", ["directory", "pipe"])
def test_what_is_not_a_file_is_not_a_card(box: Sandbox, kind: str) -> None:
    target = box.repo / "brain" / "tools" / "editor.md"
    target.parent.mkdir(exist_ok=True)
    if kind == "pipe":
        os.mkfifo(target)
    else:
        target.mkdir()

    exit_code, document = box.run(*TOOL)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    assert document["error"]["details"]["path"].endswith("editor.md")


def test_a_key_in_a_link_of_the_summary_is_refused_with_a_hint_for_arguments(
    box: Sandbox,
) -> None:
    value = "Ab3dEf6h" + "Ij9lMn2pQr5tUv8xYz1aBc4d"
    before = snapshot(box.repo)

    exit_code, document = box.run(
        *("brain", "new", "tool", "k1", "--general"),
        *("--summary", f"ver https://a.es/?key={value}"),
    )

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    assert value not in str(document)
    assert "argumento" in document["error"]["hint"]
    assert "archivo" not in document["error"]["hint"]
    assert snapshot(box.repo) == before


@pytest.mark.parametrize(
    "value",
    ["ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x", "sk-" + "ab3def6hij9lmn2pqr5t"],
    ids=["not-an-identifier", "not-found"],
)
def test_a_secret_passed_as_a_project_is_not_repeated(box: Sandbox, value: str) -> None:
    for args in (
        ("brain", "new", "voice", "x", "--summary", "Uno.", "--project", value),
        ("project", "show", value),
    ):
        exit_code, document = box.run(*args)

        assert exit_code != 0
        assert value not in str(document)
        assert document["error"]["details"]["project_id"] == "[oculto]"
