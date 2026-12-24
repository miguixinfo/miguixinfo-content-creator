"""E03-REQ-03.5 to 03.9, 05, 05.1, 06 to 06.2 and INV-9.1, INV-11, INV-13: `mcc brain index`."""

import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.shared.api import CommandError, looks_secret
from mcc.workspace.api import TextStore, repository_brain
from tests.support.brain import Sandbox, sandbox, snapshot

TODAY = date(2026, 6, 15)
# Built in two pieces so that the repository scanner does not take the fixture for a real one.
SECRET = "ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x"
GENERAL = ("brain", "index", "--general")
VIAJES = ("brain", "index", "--project", "viajes")


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    monkeypatch.setattr("mcc.brain.wiring._today", lambda: TODAY)
    return sandbox(tmp_path, monkeypatch, capsys)


def card(
    path: Path,
    *,
    name: str = "Ficha",
    status: str = "por-decidir",
    age: int = 0,
    summary: str = "Inventada.",
    extra: str = "",
    body: str = "Texto.\n",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    updated = TODAY - timedelta(days=age)
    path.write_text(
        f"---\nschema_version: 1\nname: '{name}'\nstatus: {status}\nupdated: '{updated}'\n"
        f"summary: '{summary}'\n{extra}---\n{body}",
        encoding="utf-8",
    )
    return path


def paths(document: dict[str, Any]) -> list[str]:
    return [item["path"] for item in document["data"]["items"]]


def stale(document: dict[str, Any]) -> list[str]:
    return [w["message"] for w in document["warnings"] if w["code"] == "STALE_CARD"]


def general_cards(box: Sandbox) -> None:
    brain = box.repo / "brain"
    card(brain / "methods" / "guion.md")
    card(brain / "platforms" / "red.md")
    card(brain / "tools" / "editor.md")
    card(brain / "niches" / "faros.md", status="candidato")


def test_lists_every_type_writes_the_index_and_repeats_without_change(box: Sandbox) -> None:
    general_cards(box)
    store = snapshot(box.store)

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["command"]) == (0, "brain index"), document
    data = document["data"]
    assert (data["changed"], data["path"], data["invalid"]) == (True, "brain/INDEX.md", [])
    assert paths(document) == [
        "brain/methods/guion.md",
        "brain/niches/faros.md",
        "brain/platforms/red.md",
        "brain/tools/editor.md",
    ]
    assert data["items"][3] == {
        "type": "tool",
        "name": "Ficha",
        "status": "por-decidir",
        "updated": "2026-06-15",
        "summary": "Inventada.",
        "path": "brain/tools/editor.md",
        "stale": False,
        "estimates": [],
    }
    index = box.repo / "brain" / "INDEX.md"
    written = index.read_bytes()
    assert b"| tool | [Ficha](tools/editor.md) | por-decidir | 2026-06-15 | Inventada. |" in written
    assert snapshot(box.store) == store
    identity = index.stat().st_ino, index.stat().st_mtime_ns

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["data"]["changed"]) == (0, False)
    assert index.read_bytes() == written
    assert (index.stat().st_ino, index.stat().st_mtime_ns) == identity


def test_no_card_is_modified(box: Sandbox) -> None:
    general_cards(box)
    card(box.repo / "brain" / "tools" / "rota.md", status="nada")
    before = snapshot(box.repo)

    box.run(*GENERAL)

    after = snapshot(box.repo)
    before.pop("brain/INDEX.md", None)
    after.pop("brain/INDEX.md")
    assert after == before


def test_a_project_lists_only_its_own_cards(box: Sandbox) -> None:
    general_cards(box)
    card(box.brain("viajes") / "voice.md", name="Voz viajes")
    card(box.brain("viajes") / "niche.md", name="Nicho viajes", status="activo")
    card(box.brain("viajes") / "tools" / "mia.md", name="Mia")
    card(box.brain("viajes") / "platforms" / "red.md", name="Red viajes")
    card(
        box.brain("viajes") / "learnings" / "gancho.md",
        name="Gancho",
        status="indicio",
        age=400,
        extra="scope:\n  project_id: viajes\n",
    )
    card(box.brain("astro") / "tools" / "ajena.md", name="AJENA")
    other, repo = snapshot(box.brain("astro")), snapshot(box.repo)

    exit_code, document = box.run(*VIAJES)

    assert exit_code == 0, document
    assert paths(document) == [
        f"projects/viajes/brain/{name}"
        for name in (
            "learnings/gancho.md",
            "niche.md",
            "platforms/red.md",
            "tools/mia.md",
            "voice.md",
        )
    ]
    index = (box.brain("viajes") / "INDEX.md").read_text(encoding="utf-8")
    assert "AJENA" not in index and "guion" not in index and "Gancho" in index
    # E03-REQ-06.1: a year old, and still not marked.
    assert stale(document) == [] and "revisar" not in index
    assert (snapshot(box.brain("astro")), snapshot(box.repo)) == (other, repo)


@pytest.mark.parametrize("folder", ["platforms", "tools", "niches"])
def test_only_past_ninety_days_a_card_is_marked_for_review(box: Sandbox, folder: str) -> None:
    status = "candidato" if folder == "niches" else "por-decidir"
    card(box.repo / "brain" / folder / "justa.md", status=status, age=90)
    card(box.repo / "brain" / folder / "vieja.md", status=status, age=91)

    exit_code, document = box.run(*GENERAL)

    assert exit_code == 0
    assert [item["stale"] for item in document["data"]["items"]] == [False, True]
    (warning,) = stale(document)
    assert f"brain/{folder}/vieja.md" in warning
    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    (row,) = (line for line in index.splitlines() if "revisar" in line)
    assert "vieja.md" in row


def test_a_shorter_term_counts_and_a_method_without_one_does_not_expire(box: Sandbox) -> None:
    card(box.repo / "brain" / "methods" / "guion.md", age=900)
    card(box.repo / "brain" / "tools" / "corta.md", age=11, extra="expires_after_days: 10\n")

    document = box.run(*GENERAL)[1]

    assert [item["stale"] for item in document["data"]["items"]] == [False, True]


def test_figures_without_source_come_with_their_line(box: Sandbox) -> None:
    body = "Cuesta 5 euros: https://a.es/precio\n\nCuesta 7 euros.\n\nDesde el 2026-01-02.\n"
    card(box.repo / "brain" / "tools" / "editor.md", summary="Sale por 9 euros.", body=body)
    card(box.repo / "brain" / "tools" / "limpia.md", summary="Sale 9: https://a.es/p")

    exit_code, document = box.run(*GENERAL)

    assert exit_code == 0
    # Line 6 is the summary of the header and line 10 the second paragraph of the body.
    assert [item["estimates"] for item in document["data"]["items"]] == [[6, 10], []]
    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    assert "estimación (líneas 6, 10)" in index
    assert index.count("estimación") == 1


BROKEN = {
    "missing-updated": "---\nschema_version: 1\nname: a\nstatus: en-uso\nsummary: b\n---\n",
    "impossible-date": "updated: '2026-02-30'",
    "tomorrow": f"updated: '{TODAY + timedelta(days=1)}'",
    "term-of-91": "updated: '2026-06-01'\nexpires_after_days: 91",
    "secret": f"updated: '2026-06-01'\nnota: {SECRET}",
    "no-header": "solo texto\n",
}


@pytest.mark.parametrize(
    ("case", "field"),
    [
        ("missing-updated", "updated"),
        ("impossible-date", "updated"),
        ("tomorrow", "updated"),
        ("term-of-91", "expires_after_days"),
        ("secret", "nota"),
        ("no-header", None),
    ],
)
def test_a_broken_card_is_reported_and_the_others_are_listed(
    box: Sandbox, case: str, field: str | None
) -> None:
    folder = box.repo / "brain" / "tools"
    card(folder / "a.md")
    card(folder / "c.md")
    text = BROKEN[case]
    if not text.startswith(("---", "solo")):
        text = f"---\nschema_version: 1\nname: x\nstatus: en-uso\nsummary: y\n{text}\n---\n"
    (folder / "b.md").write_text(text, encoding="utf-8")

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    expected = {"path": "brain/tools/b.md"} | ({} if field is None else {"field": field})
    assert document["error"]["details"] == expected
    (problem,) = document["data"]["invalid"]
    assert (problem["path"], problem["field"]) == ("brain/tools/b.md", field)
    assert paths(document) == ["brain/tools/a.md", "brain/tools/c.md"]
    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    assert "a.md" in index and "c.md" in index and "b.md" not in index
    assert SECRET not in str(document) and SECRET not in index


def test_every_broken_card_is_reported(box: Sandbox) -> None:
    for name in ("a", "b"):
        (box.repo / "brain" / "tools").mkdir(exist_ok=True)
        (box.repo / "brain" / "tools" / f"{name}.md").write_text("x", encoding="utf-8")

    document = box.run(*GENERAL)[1]

    assert [p["path"] for p in document["data"]["invalid"]] == [
        "brain/tools/a.md",
        "brain/tools/b.md",
    ]


@pytest.mark.parametrize("kind", ["directory", "pipe", "link", "dangling", "oversized"])
def test_what_is_not_a_readable_card_is_reported_and_not_followed(box: Sandbox, kind: str) -> None:
    mine = box.brain("viajes") / "tools"
    card(mine / "a.md", name="Mia")
    theirs = card(box.brain("astro") / "tools" / "b.md", name="AJENA")
    target = mine / "b.md"
    if kind == "directory":
        target.mkdir()
    elif kind == "pipe":
        os.mkfifo(target)
    elif kind == "link":
        target.symlink_to(theirs)
    elif kind == "dangling":
        target.symlink_to(box.brain("astro") / "nada.md")
    else:
        card(target, body="x" * (2 * 1024 * 1024))
    before = snapshot(box.brain("astro"))

    exit_code, document = box.run(*VIAJES)

    assert exit_code == 3, document
    (problem,) = document["data"]["invalid"]
    assert problem["path"] == "projects/viajes/brain/tools/b.md"
    assert paths(document) == ["projects/viajes/brain/tools/a.md"]
    assert "AJENA" not in str(document)
    assert "AJENA" not in (box.brain("viajes") / "INDEX.md").read_text(encoding="utf-8")
    assert snapshot(box.brain("astro")) == before


def test_a_linked_group_is_reported_and_the_rest_is_listed(box: Sandbox) -> None:
    card(box.brain("viajes") / "voice.md")
    card(box.brain("astro") / "tools" / "b.md", name="AJENA")
    (box.brain("viajes") / "tools").symlink_to(box.brain("astro") / "tools")

    exit_code, document = box.run(*VIAJES)

    assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT")
    assert paths(document) == ["projects/viajes/brain/voice.md"]
    assert "AJENA" not in str(document)


@pytest.mark.parametrize("linked", ["brain", "INDEX.md"])
def test_a_linked_brain_or_index_is_refused_without_touching_the_target(
    box: Sandbox, linked: str
) -> None:
    card(box.brain("astro") / "tools" / "b.md")
    if linked == "brain":
        box.brain("viajes").symlink_to(box.brain("astro"))
    else:
        box.brain("viajes").mkdir()
        (box.brain("viajes") / "INDEX.md").symlink_to(box.brain("astro") / "tools" / "b.md")
    before = snapshot(box.store)

    exit_code, document = box.run(*VIAJES)

    assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT")
    assert snapshot(box.store) == before


@pytest.mark.parametrize(
    ("scope", "name"),
    [
        (GENERAL, "suelta.md"),
        (GENERAL, "learnings/x.md"),
        (VIAJES, "suelta.md"),
        (VIAJES, "niches/x.md"),
        (VIAJES, "methods/x.md"),
        (VIAJES, "tools/Mal Nombre.md"),
    ],
)
def test_a_card_in_the_wrong_place_is_reported_and_notes_are_not_cards(
    box: Sandbox, scope: tuple[str, ...], name: str
) -> None:
    brain = box.repo / "brain" if scope == GENERAL else box.brain("viajes")
    card(brain / name)
    (brain / "AGENTS.md").write_text("Instrucciones.\n", encoding="utf-8")

    exit_code, document = box.run(*scope)

    assert exit_code == 3, document
    (problem,) = document["data"]["invalid"]
    assert problem["path"].endswith(f"brain/{name}")
    assert paths(document) == []


def test_a_secret_as_a_file_name_is_not_repeated(box: Sandbox) -> None:
    card(box.repo / "brain" / "tools" / f"{SECRET}.md")

    exit_code, document = box.run(*GENERAL)

    assert exit_code == 3
    assert SECRET not in str(document)
    assert SECRET not in (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")


def test_a_summary_cannot_break_the_table_or_inject_markup(box: Sandbox) -> None:
    card(
        box.repo / "brain" / "tools" / "x.md",
        name="a|b [c](d)",
        summary=r"uno | dos <!-- tres <img> & `cuatro \ fin",
    )

    assert box.run(*GENERAL)[0] == 0

    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    (row,) = (line for line in index.splitlines() if "uno" in line)
    assert r"uno \| dos &lt;!-- tres &lt;img> &amp; \`cuatro \\ fin" in row
    assert r"[a\|b \[c\](d)](tools/x.md)" in row
    assert "<img" not in index and "<!-- tres" not in index


def test_a_row_that_would_read_as_a_credential_is_not_written(box: Sandbox) -> None:
    # Harmless on its own, long enough to look like a value once `<` is escaped.
    summary = "clave: a1<b<c"
    assert not looks_secret(summary)
    card(box.repo / "brain" / "tools" / "x.md", summary=summary)

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    assert not looks_secret(index) and "x.md" not in index


def test_a_dry_run_returns_the_plan_and_writes_nothing(box: Sandbox) -> None:
    card(box.brain("viajes") / "voice.md")
    before = snapshot(box.store.parent)

    exit_code, document = box.run(*VIAJES, "--dry-run")

    assert exit_code == 0
    assert document["data"]["changed"] is False
    assert document["data"]["plan"] == {"writes": ["projects/viajes/brain/INDEX.md"]}
    assert paths(document) == ["projects/viajes/brain/voice.md"]
    assert snapshot(box.store.parent) == before

    box.run(*VIAJES)
    assert box.run(*VIAJES, "--dry-run")[1]["data"]["plan"] == {"writes": []}


def not_refreshed(document: dict[str, Any]) -> list[str]:
    return [w["message"] for w in document["warnings"] if w["code"] == "INDEX_NOT_REFRESHED"]


def test_an_archived_project_is_listed_but_its_index_is_never_written(box: Sandbox) -> None:
    card(box.brain("viajes") / "voice.md")
    assert box.run(*VIAJES)[0] == 0
    assert box.run("project", "archive", "viajes")[0] == 0

    exit_code, document = box.run(*VIAJES)
    assert (exit_code, document["data"]["changed"], not_refreshed(document)) == (0, False, [])

    card(box.brain("viajes") / "niche.md", status="activo")
    before = snapshot(box.store)
    for extra in ((), ("--dry-run",)):
        exit_code, document = box.run(*VIAJES, *extra)
        assert (exit_code, document["data"]["changed"]) == (0, False), document
        assert len(document["data"]["items"]) == 2
        (warning,) = not_refreshed(document)
        assert "archivado" in warning and "projects/viajes/brain/INDEX.md" in warning
    assert document["data"]["plan"] == {"writes": []}
    assert snapshot(box.store) == before


def test_an_archived_project_does_not_start_failing_with_time(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    card(box.brain("viajes") / "tools" / "editor.md")
    assert box.run(*VIAJES)[0] == 0
    assert box.run("project", "archive", "viajes")[0] == 0
    monkeypatch.setattr("mcc.brain.wiring._today", lambda: TODAY + timedelta(days=91))
    before = snapshot(box.store)

    exit_code, document = box.run(*VIAJES)

    assert (exit_code, document["data"]["changed"]) == (0, False), document
    assert len(stale(document)) == len(not_refreshed(document)) == 1
    assert snapshot(box.store) == before

    (box.brain("viajes") / "tools" / "rota.md").write_text("x", encoding="utf-8")
    before = snapshot(box.store)

    exit_code, document = box.run(*VIAJES)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
    assert document["data"]["changed"] is False
    assert snapshot(box.store) == before


def test_an_index_that_is_a_directory_is_refused_before_anything_is_read(box: Sandbox) -> None:
    card(box.repo / "brain" / "tools" / "x.md")
    index = box.repo / "brain" / "INDEX.md"
    index.unlink(missing_ok=True)
    index.mkdir()

    exit_code, document = box.run(*GENERAL)

    assert document["error"]["code"] == "CONTENT_ROOT_NOT_WRITABLE", document
    assert exit_code != 0 and list(index.iterdir()) == []


def test_an_index_written_meanwhile_is_not_overwritten(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = card(box.repo / "brain" / "tools" / "x.md").parents[1] / "INDEX.md"

    def other_writer() -> date:
        index.write_text("de otro\n", encoding="utf-8")
        return TODAY

    monkeypatch.setattr("mcc.brain.wiring._today", other_writer)

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert index.read_text(encoding="utf-8") == "de otro\n"


@pytest.mark.parametrize(
    ("args", "code", "exit_code"),
    [
        ((), "USAGE_ERROR", 2),
        (("--general", "--project", "viajes"), "USAGE_ERROR", 2),
        (("--project", "nadie"), "PROJECT_NOT_FOUND", 4),
    ],
)
def test_the_scope_is_explicit_and_exists(
    box: Sandbox, args: tuple[str, ...], code: str, exit_code: int
) -> None:
    before = snapshot(box.store), snapshot(box.repo)

    result, document = box.run("brain", "index", *args)

    assert (result, document["error"]["code"]) == (exit_code, code)
    assert (snapshot(box.store), snapshot(box.repo)) == before


def test_an_empty_brain_gets_an_empty_index_and_people_get_text(
    box: Sandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    from mcc.cli.api import create_app, execute

    assert box.run(*VIAJES)[0] == 0
    index = (box.brain("viajes") / "INDEX.md").read_text(encoding="utf-8")
    assert "No hay fichas." in index

    card(box.repo / "brain" / "tools" / "x.md", age=91)
    (box.repo / "brain" / "tools" / "y.md").write_text("x", encoding="utf-8")
    capsys.readouterr()

    assert execute(create_app(), (*GENERAL, "--human")) == 3

    out = capsys.readouterr().out
    assert "brain/tools/x.md" in out and "brain/tools/y.md" in out


class Refusing:
    """The port of a folder where one group cannot be listed."""

    def __init__(self, folder: TextStore) -> None:
        self.folder = folder

    def __getattr__(self, name: str) -> Any:
        return getattr(self.folder, name)

    def names(self, group: str) -> list[str]:
        if group == "tools":
            raise CommandError("MANIFEST_INVALID", "m", "h")
        return self.folder.names(group)


def test_an_unreadable_folder_is_an_invalid_card_that_asks_for_its_permissions(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    card(box.repo / "brain" / "methods" / "guion.md")
    monkeypatch.setattr(
        "mcc.brain.adapters.outbound.folders.repository_brain",
        lambda repository: Refusing(repository_brain(repository)),
    )

    exit_code, document = box.run(*GENERAL)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID"), document
    assert "Revisa los permisos" in document["error"]["hint"]
    assert "Quita" not in document["error"]["hint"]
    (problem,) = document["data"]["invalid"]
    assert (problem["path"], problem["code"]) == ("brain/tools", "CARD_INVALID")
    assert paths(document) == ["brain/methods/guion.md"]


@pytest.mark.parametrize("scope", [GENERAL, VIAJES], ids=["general", "project"])
@pytest.mark.parametrize(
    ("name", "reported"),
    [
        ("tools/sub/a.md", "tools/sub"),
        ("tools/sub/deep/er/a.md", "tools/sub"),
        ("otros/b.md", "otros"),
        ("tool/c.md", "tool"),
        ("tools/templates/a.md", "tools/templates"),
        ("tools/D.MD", "tools/D.MD"),
        ("E.Md", "E.Md"),
    ],
)
def test_a_card_out_of_sight_is_reported_and_not_lost(
    box: Sandbox, scope: tuple[str, ...], name: str, reported: str
) -> None:
    brain = box.repo / "brain" if scope == GENERAL else box.brain("viajes")
    card(brain / name)

    exit_code, document = box.run(*scope)

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID"), document
    (problem,) = document["data"]["invalid"]
    assert problem["path"].endswith(f"brain/{reported}") and problem["message"]
    assert paths(document) == []


@pytest.mark.parametrize("name", ["otros", "tools/sub"])
def test_a_linked_unknown_folder_is_reported_and_not_followed(box: Sandbox, name: str) -> None:
    card(box.brain("astro") / "tools" / "b.md", name="AJENA")
    (box.brain("viajes") / "tools").mkdir(parents=True)
    (box.brain("viajes") / name).symlink_to(box.brain("astro"))

    exit_code, document = box.run(*VIAJES)

    assert exit_code == 3, document
    (problem,) = document["data"]["invalid"]
    assert problem["path"] == f"projects/viajes/brain/{name}"
    assert "AJENA" not in str(document)


def test_a_secret_as_a_folder_name_is_not_repeated(box: Sandbox) -> None:
    card(box.repo / "brain" / SECRET / "a.md")

    exit_code, document = box.run(*GENERAL)

    assert exit_code == 3
    assert SECRET not in str(document)


def test_a_summary_cannot_add_emphasis_or_links(box: Sandbox) -> None:
    summary = "*a* _b_ ~~c~~ https://x.es/p HTTP://y.es www.z.es"
    card(box.repo / "brain" / "tools" / "x.md", summary=summary)

    assert box.run(*GENERAL)[0] == 0

    index = (box.repo / "brain" / "INDEX.md").read_text(encoding="utf-8")
    expected = r"\*a\* \_b\_ \~\~c\~\~ https\://x.es/p HTTP\://y.es www\.z.es"
    assert expected.replace("\\\\", "\\") in index
