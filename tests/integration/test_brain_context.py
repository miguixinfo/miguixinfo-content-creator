"""E03-REQ-04 to 04.6, 11 to 11.2 and INV-11, INV-13: `mcc brain context`."""

import json
import stat
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.brain.domain.context import account_names, grade, names_an_account
from mcc.shared.api import looks_secret
from tests.support.brain import Sandbox, sandbox, snapshot

TODAY = date(2026, 6, 15)
# Built in two pieces so that the repository scanner does not take the fixture for a real one.
SECRET = "ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x"
CONTEXT = ("brain", "context", "--project", "viajes")


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    monkeypatch.setattr("mcc.brain.wiring._today", lambda: TODAY)
    box = sandbox(tmp_path, monkeypatch, capsys)
    set_niche(box, "viajes", "faros")
    add_account(box, "viajes", "instagram-viajera", "instagram", "@ruta.inventada")
    add_account(box, "astro", "youtube-cielo", "youtube", "@cielo.inventado")
    return box


def set_niche(box: Sandbox, project_id: str, niche: str) -> None:
    manifest = box.store / "projects" / project_id / "project.yaml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("niche: null", f"niche: {niche}"), encoding="utf-8")


def add_account(box: Sandbox, project_id: str, account_id: str, platform: str, handle: str) -> None:
    order = [
        *("account", "create", account_id, "--platform", platform, "--handle", handle),
        *("--timezone", "Europe/Madrid", "--credential-ref", "CUENTA_INVENTADA"),
    ]
    assert box.run(*order)[0] == 0
    assert box.run("project", "add-account", project_id, account_id)[0] == 0


def card(
    path: Path,
    *,
    status: str = "por-decidir",
    name: str = "Ficha",
    summary: str = "Inventada.",
    age: int = 0,
    body: str = "CUERPO-SECRETO-DE-LA-FICHA.\n",
    extra: str = "",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    updated = TODAY - timedelta(days=age)
    path.write_text(
        f"---\nschema_version: 1\nname: '{name}'\nstatus: {status}\nupdated: '{updated}'\n"
        f"summary: '{summary}'\n{extra}---\n{body}",
        encoding="utf-8",
    )
    return path


def learning(
    box: Sandbox,
    project_id: str,
    card_id: str,
    *,
    status: str = "probado",
    niche: str | None = "faros",
    platform: str | None = "instagram",
    **more: Any,
) -> Path:
    scope = f"scope:\n  project_id: {project_id}\n"
    scope += "" if niche is None else f"  niche: {niche}\n"
    scope += "" if platform is None else f"  platform: {platform}\n"
    path = box.brain(project_id) / "learnings" / f"{card_id}.md"
    return card(path, status=status, extra=scope, **more)


def knowledge(box: Sandbox) -> None:
    repo, mine = box.repo / "brain", box.brain("viajes")
    card(repo / "methods" / "guion.md")
    card(repo / "tools" / "vieja.md", status="descartada")
    card(repo / "platforms" / "instagram-reels.md")
    card(repo / "platforms" / "youtube.md")
    card(repo / "niches" / "faros.md", status="candidato")
    card(repo / "niches" / "puentes.md", status="candidato")
    card(mine / "niche.md", status="activo")
    card(mine / "voice.md")
    learning(box, "viajes", "gancho")


def by_path(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["path"]: item for item in document["data"]["items"]}


def warned(document: dict[str, Any], code: str) -> list[str]:
    return [w["message"] for w in document["warnings"] if w["code"] == code]


MINE = "projects/viajes/brain"
THEIRS = "projects/astro/brain"


def test_it_returns_what_applies_with_status_and_path(box: Sandbox) -> None:
    knowledge(box)

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["command"]) == (0, "brain context"), document
    data = document["data"]
    assert (data["project_id"], data["niche"], data["platforms"]) == (
        "viajes",
        "faros",
        ["instagram"],
    )
    assert data["next_cursor"] is None
    assert list(by_path(document)) == [
        "brain/methods/guion.md",
        "brain/niches/faros.md",
        "brain/platforms/instagram-reels.md",
        "brain/tools/vieja.md",
        f"{MINE}/learnings/gancho.md",
        f"{MINE}/niche.md",
        f"{MINE}/voice.md",
    ]
    # E03-REQ-04.2.
    assert by_path(document)["brain/tools/vieja.md"]["status"] == "descartada"
    assert by_path(document)["brain/methods/guion.md"] == {
        "id": "guion",
        "scope": "general",
        "type": "method",
        "name": "Ficha",
        "summary": "Inventada.",
        "updated": "2026-06-15",
        "status": "por-decidir",
        "path": "brain/methods/guion.md",
        "stale": False,
        "estimates": 0,
    }
    for path, found in by_path(document).items():
        root = box.repo if found["scope"] == "general" else box.store
        assert (root / path).is_file()
    assert "CUERPO-SECRETO" not in json.dumps(document)


def test_platform_asks_for_one_network_only(box: Sandbox) -> None:
    knowledge(box)

    document = box.run(*CONTEXT, "--platform", "youtube")[1]

    networks = [p for p in by_path(document) if p.startswith("brain/platforms/")]
    assert networks == ["brain/platforms/youtube.md"]
    assert by_path(document)[f"{MINE}/learnings/gancho.md"]["status"] == "hipotesis"


def test_a_project_without_accounts_gets_no_network_card(box: Sandbox) -> None:
    card(box.repo / "brain" / "platforms" / "instagram.md")
    assert box.run("project", "create", "nuevo", "--kind", "generated")[0] == 0

    exit_code, document = box.run("brain", "context", "--project", "nuevo")

    assert (exit_code, document["data"]["items"], document["data"]["platforms"]) == (0, [], [])


@pytest.mark.parametrize(
    ("niche", "platform", "status"),
    [
        ("faros", "instagram", "probado"),
        ("puentes", "instagram", "hipotesis"),
        ("faros", "youtube", "hipotesis"),
        (None, "instagram", "hipotesis"),
        ("faros", None, "hipotesis"),
    ],
)
def test_a_learning_keeps_its_grade_only_where_it_was_tried(
    box: Sandbox, niche: str | None, platform: str | None, status: str
) -> None:
    learning(box, "astro", "lejano", niche=niche, platform=platform)
    learning(box, "viajes", "propio", niche=niche, platform=platform)

    document = box.run(*CONTEXT)[1]

    for owner, name in (("astro", "lejano"), ("viajes", "propio")):
        found = by_path(document)[f"projects/{owner}/brain/learnings/{name}.md"]
        assert (found["status"], found["declared_status"]) == (status, "probado")
        assert (found["niche"], found["platform"], found["project_id"]) == (niche, platform, owner)


def test_a_discarded_learning_from_another_niche_is_a_hypothesis() -> None:
    assert grade("descartado", "cielo", "instagram", "faros", ("instagram",)) == "hipotesis"
    assert grade("indicio", "faros", None, "faros", ("instagram",)) == "hipotesis"
    assert grade("indicio", None, "instagram", None, ("instagram",)) == "hipotesis"


def test_of_another_project_only_the_headers_of_its_learnings_come_out(box: Sandbox) -> None:
    theirs = box.brain("astro")
    card(theirs / "voice.md", summary="VOZ-AJENA")
    card(theirs / "niche.md", status="activo", summary="NICHO-AJENO")
    card(theirs / "platforms" / "youtube.md", summary="RED-AJENA")
    card(theirs / "tools" / "suya.md", summary="UTIL-AJENA")
    body = "CUERPO-AJENO @cielo.inventado cuesta 5 euros.\n"
    learning(box, "astro", "lejano", platform="youtube", body=body, age=400)

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0 and document["warnings"] == []
    (found,) = document["data"]["items"]
    assert found == {
        "id": "lejano",
        "scope": "project",
        "type": "learning",
        "name": "Ficha",
        "summary": "Inventada.",
        "updated": (TODAY - timedelta(days=400)).isoformat(),
        "status": "hipotesis",
        "path": f"{THEIRS}/learnings/lejano.md",
        "stale": False,
        "estimates": 1,
        "declared_status": "probado",
        "niche": "faros",
        "platform": "youtube",
        "project_id": "astro",
    }
    said = json.dumps(document)
    for hidden in ("AJEN", "cielo", str(box.store)):
        assert hidden not in said


@pytest.mark.parametrize(
    "more",
    [
        {"name": "Lo de @cielo.inventado"},
        {"summary": "En Cielo Inventado va mejor."},
        {"summary": "La cuenta youtube-cielo crece."},
        {"niche": "cielo"},
        {"card_id": "gancho-cielo-inventado"},
    ],
)
def test_a_foreign_header_that_names_its_account_is_withheld(
    box: Sandbox, more: dict[str, str]
) -> None:
    values = {"card_id": "lejano"} | more
    learning(box, "astro", values.pop("card_id"), **values)

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["data"]["items"]) == (0, [])
    (message,) = warned(document, "LEARNING_WITHHELD")
    assert "astro" in message
    for hidden in ("inventado", "youtube-cielo", "lejano", "gancho"):
        assert hidden not in json.dumps(document["warnings"])


def test_a_learning_that_names_the_account_of_a_third_project_is_withheld(box: Sandbox) -> None:
    assert box.run("project", "create", "trenes", "--kind", "generated")[0] == 0
    learning(box, "trenes", "lejano", summary="Como hace @cielo.inventado.")

    document = box.run(*CONTEXT)[1]

    assert document["data"]["items"] == []
    assert warned(document, "LEARNING_WITHHELD")


def test_account_names_match_however_written_and_short_ones_only_as_words() -> None:
    names = account_names([("instagram-ab", "instagram", "@Faro_Ático")])

    assert names_an_account([None, "el faro atico"], names)
    assert names_an_account(["lo de ab."], names)
    assert not names_an_account(["abeto y farol"], names)


def test_a_foreign_project_that_cannot_be_read_gives_a_warning(box: Sandbox) -> None:
    knowledge(box)
    learning(box, "astro", "lejano")
    (box.store / "projects" / "astro" / "project.yaml").write_text("x: [", encoding="utf-8")

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0
    assert f"{MINE}/learnings/gancho.md" in by_path(document)
    assert not any(path.startswith(THEIRS) for path in by_path(document))
    (message,) = warned(document, "PROJECT_UNREADABLE")
    assert "astro" in message and str(box.store) not in message


def test_a_foreign_account_that_cannot_be_read_holds_its_learnings_back(box: Sandbox) -> None:
    learning(box, "astro", "lejano")
    (box.store / "accounts" / "youtube-cielo" / "account.yaml").unlink()

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["data"]["items"]) == (0, [])
    assert warned(document, "PROJECT_UNREADABLE")
    assert "cielo" not in json.dumps(document)


def test_a_broken_foreign_learning_says_nothing_of_itself(box: Sandbox) -> None:
    learning(box, "astro", "bueno")
    broken = box.brain("astro") / "learnings" / "cielo-inventado.md"
    broken.write_text("---\ncielo_inventado: 1\n---\n", encoding="utf-8")

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0
    assert list(by_path(document)) == [f"{THEIRS}/learnings/bueno.md"]
    (message,) = warned(document, "CARD_INVALID")
    assert "astro" in message and "cielo" not in json.dumps(document)


def test_a_linked_foreign_folder_is_not_followed(box: Sandbox) -> None:
    card(box.brain("viajes") / "tools" / "mia.md")
    box.brain("astro").mkdir(exist_ok=True)
    (box.brain("astro") / "learnings").symlink_to(box.brain("viajes") / "tools")

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0
    assert list(by_path(document)) == [f"{MINE}/tools/mia.md"]
    assert warned(document, "CARD_INVALID")


def test_stale_and_figures_without_source_are_marked(box: Sandbox) -> None:
    card(box.repo / "brain" / "tools" / "editor.md", age=91, body="Cuesta 5 euros.\n")
    card(box.repo / "brain" / "tools" / "justa.md", age=90)

    document = box.run(*CONTEXT)[1]

    old, fresh = by_path(document).values()
    assert (old["stale"], old["estimates"]) == (True, 1)
    assert (fresh["stale"], fresh["estimates"]) == (False, 0)
    (message,) = warned(document, "STALE_CARD")
    assert "brain/tools/editor.md" in message


@pytest.mark.parametrize("where", ["general", "project"])
def test_a_broken_card_is_named_and_the_others_returned(box: Sandbox, where: str) -> None:
    knowledge(box)
    folder = box.repo / "brain" if where == "general" else box.brain("viajes")
    (folder / "tools").mkdir(exist_ok=True)
    (folder / "tools" / "rota.md").write_text("sin cabecera", encoding="utf-8")

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0
    assert len(document["data"]["items"]) == 7
    (message,) = warned(document, "CARD_INVALID")
    assert "tools/rota.md" in message


def test_a_card_with_a_credential_never_comes_out(box: Sandbox) -> None:
    assert looks_secret(SECRET)
    card(box.repo / "brain" / "tools" / "a.md", summary=f"Clave {SECRET}")
    card(box.brain("viajes") / "tools" / "b.md", body=f"{SECRET}\n")
    learning(box, "astro", "c", body=f"{SECRET}\n")

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["data"]["items"]) == (0, [])
    assert len(warned(document, "CARD_INVALID")) == 3
    assert SECRET not in json.dumps(document)


@pytest.mark.parametrize("order", ["pause", "archive"])
def test_a_paused_or_archived_project_still_gets_and_gives_context(
    box: Sandbox, order: str
) -> None:
    knowledge(box)
    learning(box, "astro", "lejano")
    for project_id in ("viajes", "astro"):
        assert box.run("project", order, project_id)[0] == 0

    exit_code, document = box.run(*CONTEXT)

    assert exit_code == 0 and len(document["data"]["items"]) == 8


def test_outside_the_repository_it_exits_with_3(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["error"]["code"]) == (3, "BRAIN_NOT_FOUND")


def test_an_unknown_project_exits_with_4(box: Sandbox) -> None:
    exit_code, document = box.run("brain", "context", "--project", "no-existe")

    assert (exit_code, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")


def test_an_own_manifest_that_cannot_be_read_is_an_error(box: Sandbox) -> None:
    (box.store / "projects" / "viajes" / "project.yaml").write_text("x: [", encoding="utf-8")

    exit_code, document = box.run(*CONTEXT)

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")


@pytest.mark.parametrize("platform", ["Instagram", SECRET])
def test_a_platform_that_is_no_identifier_is_refused_and_not_repeated(
    box: Sandbox, platform: str
) -> None:
    exit_code, document = box.run(*CONTEXT, "--platform", platform)

    assert (exit_code, document["error"]["code"]) == (3, "INVALID_IDENTIFIER")
    assert platform not in json.dumps(document)


@pytest.fixture
def read_only(box: Sandbox) -> Iterator[None]:
    knowledge(box)
    learning(box, "astro", "lejano")
    # The root of the store stays writable: one that is not is refused (E02-REQ-04).
    paths = [*box.store.rglob("*"), box.repo, *box.repo.rglob("*")]
    modes = {path: path.stat().st_mode for path in paths}
    for path, mode in modes.items():
        path.chmod(mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    yield
    for path, mode in modes.items():
        path.chmod(mode)


@pytest.mark.usefixtures("read_only")
def test_it_writes_nothing_and_repeats_the_same_answer(box: Sandbox) -> None:
    store, repo = snapshot(box.store), snapshot(box.repo)
    state = snapshot(box.store.parent / "home")

    first, second = box.run(*CONTEXT), box.run(*CONTEXT)

    assert first[0] == 0
    assert json.dumps(first[1]["data"]) == json.dumps(second[1]["data"])
    assert first[1]["warnings"] == second[1]["warnings"]
    assert (snapshot(box.store), snapshot(box.repo)) == (store, repo)
    assert snapshot(box.store.parent / "home") == state
