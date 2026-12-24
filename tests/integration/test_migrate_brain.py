"""E03-REQ-01, 02 and INV-13.2: `migrate legacy` brings the cards of `cerebro/`."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from tests.integration import test_project_state as state
from tests.support import legacy as old
from tests.support import legacy_brain as brain
from tests.support.brain import snapshot
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine

PROJECT = "cuenta-inventada"
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    (folder / "brain").mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setattr("mcc.cli.wiring.project_root", lambda: folder)
    return folder


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return brain.legacy_brain(tmp_path / "antigua")


def command(source: Path, *extra: str) -> tuple[str, ...]:
    return ("migrate", "legacy", "--from", str(source), *extra)


def run(m: Machine, source: Path, *extra: str) -> dict[str, Any]:
    result: dict[str, Any] = m.ok(*command(source, *extra))
    return result


def knowledge(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {k["source"].removeprefix("cerebro/"): k for k in result["data"]["knowledge"]}


def destination(m: Machine, repo: Path, path: str) -> Path:
    return (repo if path.startswith("brain/") else m.store) / path


def split(content: bytes) -> tuple[dict[str, Any], bytes]:
    _, head, body = content.split(b"---\n", 2)
    header: dict[str, Any] = yaml.safe_load(head)
    return header, body


def test_every_card_keeps_its_text_name_state_date_and_summary(
    machine: Machine, repo: Path, source: Path
) -> None:
    result = run(machine, source, "--with-general")

    assert result["data"]["changed"] is True
    entries = knowledge(result)
    for name, (content, where) in brain.CARDS.items():
        assert (entries[name]["outcome"], entries[name]["destination"]) == ("imported", where)
        header, body = split(destination(machine, repo, where).read_bytes())
        raw = content.encode("utf-8")
        assert body == raw.split(b"\n---\n", 1)[1]
        fields = dict(line.split(": ", 1) for line in content.split("\n---\n")[0].splitlines()[1:])
        assert header["name"] == fields["nombre"]
        assert header["status"] == fields["estado"]
        assert header["updated"] == fields["actualizado"]
        assert header["summary"] == fields["resumen"]
        assert header["legacy"] == {
            "path": f"cerebro/{name}",
            "sha256": old.sha256(source / "cerebro" / name),
        }
    learning, _ = split(
        destination(machine, repo, brain.CARDS["aprendizajes/faro-alto.md"][1]).read_bytes()
    )
    assert learning["scope"] == {"project_id": PROJECT, "platform": None, "niche": "faros"}


def test_the_imported_cards_pass_brain_index(machine: Machine, repo: Path, source: Path) -> None:
    run(machine, source, "--with-general")

    assert machine.ok("brain", "index", "--project", PROJECT)["data"]["invalid"] == []
    assert machine.ok("brain", "index", "--general")["data"]["invalid"] == []


def test_a_value_is_everything_after_the_first_colon(
    machine: Machine, repo: Path, source: Path
) -> None:
    summary = 'Elegida: la #1 de "todas": sí # no es comentario'
    old.write(source, "cerebro/herramientas/voz.md", brain.card("Voz: dos", summary=summary))

    run(machine, source)

    path = machine.store / "projects" / PROJECT / "brain" / "voice.md"
    header, _ = split(path.read_bytes())
    assert (header["name"], header["summary"]) == ("Voz: dos", summary)


@pytest.mark.parametrize(
    "mention",
    [
        "Cuenta @Cuenta.Inventada.",
        "Proyecto cuenta-inventada.",
        "Ver `publicacion/textos/`.",
        "En /mnt/project-files/estudio/voz.py.",
    ],
)
def test_what_names_the_account_or_the_old_folder_stays_in_the_project(
    machine: Machine, repo: Path, source: Path, mention: str
) -> None:
    old.write(source, "cerebro/plataformas/red-general.md", brain.card("Red", body=mention))

    entry = knowledge(run(machine, source, "--with-general"))["plataformas/red-general.md"]

    assert entry["destination"] == f"projects/{PROJECT}/brain/platforms/red-general.md"
    assert not (repo / "brain" / "platforms" / "red-general.md").exists()


def test_a_niche_that_names_the_account_has_no_place(
    machine: Machine, repo: Path, source: Path
) -> None:
    old.write(source, "cerebro/nichos/puentes.md", brain.card("P", "candidato", brain.HANDLE))

    entry = knowledge(run(machine, source, "--with-general"))["nichos/puentes.md"]

    assert (entry["outcome"], entry["reason"]) == ("excluded", "no_place_in_scope")
    assert not (repo / "brain" / "niches").exists()


def test_without_the_option_general_cards_wait(machine: Machine, repo: Path, source: Path) -> None:
    entries = knowledge(run(machine, source))

    for name, (_, where) in brain.CARDS.items():
        wanted = "pending_general" if where.startswith("brain/") else "imported"
        assert entries[name]["outcome"] == wanted
    assert list((repo / "brain").iterdir()) == []


def test_outside_a_repository_general_cards_wait_or_fail(
    machine: Machine, repo: Path, source: Path
) -> None:
    (repo / ".git").rmdir()

    assert knowledge(run(machine, source))["nichos/puentes.md"]["outcome"] == "pending_general"
    result = run(machine, source, "--with-general")

    entry = knowledge(result)["nichos/puentes.md"]
    assert (entry["outcome"], entry["reason"]) == ("excluded", "BRAIN_NOT_FOUND")
    assert result["data"]["failures"] == 3
    assert "IMPORT_INCOMPLETE" in [w["code"] for w in result["warnings"]]


def test_the_report_has_every_file_of_the_source(
    machine: Machine, repo: Path, source: Path
) -> None:
    old.write(source, "cerebro/suelto.txt", "x")
    old.write(source, "cerebro/otra/dentro.md", "x")
    old.write(source, "cerebro/nichos/sub/dentro.md", "x")
    old.write(source, "cerebro/videos/nota.txt", "x")
    old.write(source, "cerebro/plantillas/rara.md", "x")

    result = run(machine, source)

    found = {
        p.relative_to(source / "cerebro").as_posix()
        for p in (source / "cerebro").rglob("*")
        if p.is_file() and not p.is_relative_to(source / "cerebro" / "otra")
    } - {"nichos/sub/dentro.md"}
    entries = knowledge(result)
    assert set(entries) == found | {"otra/", "nichos/sub/"}
    assert len(entries) == len(result["data"]["knowledge"])
    for name in ("suelto.txt", "videos/nota.txt", "plantillas/rara.md"):
        assert entries[name]["reason"] == "unknown_file"
    assert entries["otra/"]["reason"] == entries["nichos/sub/"]["reason"] == "unknown_folder"
    for name, reason in brain.REPLACED.items():
        assert (entries[name]["outcome"], entries[name]["reason"]) == ("excluded", reason)
    assert entries["LEEME.md"]["replaced_by"] == "brain/AGENTS.md"
    assert entries["plantillas/herramienta.md"]["replaced_by"] == "brain/templates/tool.md"
    video = entries[f"videos/{old.PUBLISHED}.json"]
    assert video["destination"] == f"projects/{PROJECT}/videos/20260303-un-faro"
    assert video["not_copied"] == ["mediciones", "notas"]
    assert all(e["outcome"] and (e["destination"] or e["reason"]) for e in entries.values())


@pytest.mark.parametrize(
    ("content", "reason", "field"),
    [
        (b"", "no_header", None),
        (b"Sin cabecera.\n", "no_header", None),
        (b"---\nnombre: A\nsin dos puntos\n---\n", "invalid_header", None),
        (b"---\nnombre: A\nresumen: B\nactualizado: 2026-03-01\n---\n", "missing_field", "estado"),
        (b"---\nnombre: A\nestado: en-uso\nresumen: B\n---\n", "missing_field", "actualizado"),
        (brain.card("A", extra="autor: B\n").encode(), "unknown_field", "autor"),
        (brain.card("A", "activo").encode(), "invalid_field", "estado"),
        (brain.card("A", summary="x" * 301).encode(), "invalid_field", "resumen"),
        (brain.card("A").replace("2026-03-01", "ayer").encode(), "invalid_field", "actualizado"),
        (b"\xff\xfe\x00binario", "not_utf8", None),
        (brain.card("A", body="x" * 300_000).encode(), "too_large", None),
        (b"x" * 1_100_000, "too_large", None),
    ],
    ids=[
        "empty", "bare", "line", "state-less", "undated", "extra", "state", "long", "date",
        "binary", "big", "huge",
    ],
)  # fmt: skip
def test_a_broken_card_is_left_out_and_the_rest_come_in(
    machine: Machine, repo: Path, source: Path, content: bytes, reason: str, field: str | None
) -> None:
    old.write(source, "cerebro/herramientas/rota.md", content)

    result = run(machine, source, "--with-general")

    entry = knowledge(result)["herramientas/rota.md"]
    assert (entry["outcome"], entry["reason"], entry.get("field")) == ("excluded", reason, field)
    assert knowledge(result)["herramientas/montaje.md"]["outcome"] == "imported"
    assert not (repo / "brain" / "tools" / "rota.md").exists()
    assert any("herramientas/rota.md" in w["message"] for w in result["warnings"])


@pytest.mark.parametrize(
    ("content", "field"),
    [
        (brain.card("A", body=f"La clave es {SECRET}."), "body"),
        (brain.card("A", summary=f"Con {SECRET}"), "resumen"),
    ],
)
def test_a_card_with_a_credential_is_excluded_and_never_repeated(
    machine: Machine, repo: Path, source: Path, content: str, field: str
) -> None:
    old.write(source, "cerebro/herramientas/clave.md", content)

    for extra in (("--dry-run",), ()):
        result = run(machine, source, "--with-general", *extra)
        entry = knowledge(result)["herramientas/clave.md"]
        assert (entry["reason"], entry["field"]) == ("secret_like_value", field)
        assert SECRET not in json.dumps(result)
    for folder in (machine.store, repo, machine.state):
        for path in folder.rglob("*"):
            assert not path.is_file() or SECRET.encode() not in path.read_bytes()


def test_a_secret_like_file_name_is_not_said(machine: Machine, repo: Path, source: Path) -> None:
    old.write(source, f"cerebro/herramientas/{SECRET}.md", brain.card("A"))
    old.write(source, f"cerebro/{SECRET}/x.md", "x")

    result = run(machine, source, "--with-general")

    assert SECRET not in json.dumps(result)
    reasons = [k["reason"] for k in result["data"]["knowledge"]]
    assert reasons.count("secret_like_name") == 1
    assert reasons.count("unknown_folder") == 1


def test_links_are_not_followed_out_of_the_source(
    machine: Machine, repo: Path, source: Path, tmp_path: Path
) -> None:
    outside = old.write(tmp_path, "fuera/ajena.md", brain.card("Ajena"))
    (source / "cerebro" / "herramientas" / "enlace.md").symlink_to(outside)
    (source / "cerebro" / "herramientas" / "roto.md").symlink_to(source / "nada.md")
    for path in (source / "cerebro" / "plataformas").iterdir():
        path.unlink()
    (source / "cerebro" / "plataformas").rmdir()
    (source / "cerebro" / "plataformas").symlink_to(outside.parent)
    os.mkfifo(source / "cerebro" / "herramientas" / "tubo.md")

    entries = knowledge(run(machine, source, "--with-general"))

    assert entries["herramientas/enlace.md"]["reason"] == "outside_source"
    assert entries["herramientas/roto.md"]["reason"] == "broken_link"
    assert entries["herramientas/tubo.md"]["reason"] == "not_a_file"
    assert entries["plataformas/"]["reason"] == "outside_source"
    assert "plataformas/ajena.md" not in entries


@pytest.fixture
def read_only(source: Path) -> Iterator[Path]:
    paths = [source, *source.rglob("*")]
    for path in paths:
        path.chmod(0o555 if path.is_dir() else 0o444)
    yield source
    for path in paths:
        path.chmod(0o755 if path.is_dir() else 0o644)


def test_a_read_only_source_is_left_as_it_was(
    machine: Machine, repo: Path, read_only: Path
) -> None:
    before = snapshot(read_only)

    run(machine, read_only, "--with-general")

    assert snapshot(read_only) == before


def test_a_second_run_changes_nothing(machine: Machine, repo: Path, source: Path) -> None:
    run(machine, source, "--with-general")
    before = (snapshot(machine.store), snapshot(repo))

    result = run(machine, source, "--with-general")

    assert result["data"]["changed"] is False
    assert (snapshot(machine.store), snapshot(repo)) == before
    assert {knowledge(result)[n]["outcome"] for n in brain.CARDS} == {"existing"}
    assert {knowledge(run(machine, source))[n]["outcome"] for n in brain.CARDS} == {"existing"}


def test_what_changed_on_either_side_is_kept_and_said(
    machine: Machine, repo: Path, source: Path
) -> None:
    run(machine, source, "--with-general")
    edited = repo / "brain" / "tools" / "montaje.md"
    edited.write_bytes(edited.read_bytes() + b"Nuevo.\n")
    old.write(source, "cerebro/nichos/puentes.md", brain.card("Puentes", "probando"))
    voice = machine.store / "projects" / PROJECT / "brain" / "voice.md"
    voice.write_text("A mano.\n")
    niche = machine.store / "projects" / PROJECT / "brain" / "niche.md"
    niche.write_bytes(brain.card("Otro").replace("nombre", "name").encode())
    before = (snapshot(machine.store), snapshot(repo))

    result = run(machine, source, "--with-general")

    entries = knowledge(result)
    assert entries["herramientas/montaje.md"]["outcome"] == "kept_changed"
    assert entries["nichos/puentes.md"]["outcome"] == "source_changed"
    assert entries["herramientas/voz.md"]["reason"] == "destination_unreadable"
    assert entries["nichos/faros.md"]["reason"] == "not_imported_by_mcc"
    assert result["data"]["changed"] is False
    assert (snapshot(machine.store), snapshot(repo)) == before


def test_a_dry_run_reports_everything_and_writes_nothing(
    machine: Machine, repo: Path, source: Path
) -> None:
    before = (snapshot(machine.store), snapshot(repo))

    planned = run(machine, source, "--with-general", "--dry-run")

    assert (snapshot(machine.store), snapshot(repo)) == before
    assert planned["data"]["changed"] is False
    for _, where in brain.CARDS.values():
        assert where in planned["data"]["plan"]["creates"]
    done = run(machine, source, "--with-general")
    fields = ("source", "outcome", "destination", "reason")
    assert [[k[f] for f in fields] for k in planned["data"]["knowledge"]] == [
        [k[f] for f in fields] for k in done["data"]["knowledge"]
    ]
    again = run(machine, source, "--with-general", "--dry-run")["data"]
    assert not any(path.endswith(".md") for path in again["plan"]["creates"])


def test_each_card_of_the_project_is_in_its_history(
    machine: Machine, repo: Path, source: Path
) -> None:
    run(machine, source, "--with-general")

    events = [e for e in machine.events(PROJECT) if e["type"] == "knowledge.imported"]
    assert {e["subject_id"] for e in events} == {
        where.removeprefix(f"projects/{PROJECT}/")
        for _, where in brain.CARDS.values()
        if where.startswith("projects/")
    }
    assert {e["actor"] for e in events} == {"migration"}
    assert {e["to"] for e in events} == {"hipotesis", "probando", "en-uso"}
    for event in events:
        jsonschema.validate(event, load("event.schema.json"))


def test_the_niche_of_the_stored_project_rules(machine: Machine, repo: Path, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated", "--niche", "puentes")

    entries = knowledge(run(machine, source, "--with-general"))

    assert entries["nichos/puentes.md"]["destination"] == f"projects/{PROJECT}/brain/niche.md"
    assert entries["nichos/faros.md"]["destination"] == "brain/niches/faros.md"


def test_an_archived_project_takes_no_new_card(machine: Machine, repo: Path, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("project", "archive", PROJECT)

    entry = knowledge(run(machine, source))["herramientas/voz.md"]

    assert (entry["outcome"], entry["reason"]) == ("excluded", "project_archived")


def test_the_other_projects_are_not_touched(machine: Machine, repo: Path, source: Path) -> None:
    other = machine.create()
    before = snapshot(other)

    run(machine, source, "--with-general")

    assert snapshot(other) == before


def test_a_destination_that_is_a_link_is_a_failure_and_the_rest_come_in(
    machine: Machine, repo: Path, source: Path, tmp_path: Path
) -> None:
    (repo / "brain" / "tools").symlink_to(tmp_path)

    result = run(machine, source, "--with-general")

    entries = knowledge(result)
    assert entries["herramientas/montaje.md"]["reason"] == "PATH_OUTSIDE_PROJECT"
    assert entries["nichos/puentes.md"]["outcome"] == "imported"
    assert result["data"]["failures"] == 1


@pytest.mark.parametrize("where", ["brain-in-source", "source-in-brain"])
def test_the_repository_brain_may_not_overlap_the_source(
    machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    if where == "brain-in-source":
        source = brain.legacy_brain(tmp_path / "antigua")
        repo = source
    else:
        repo = tmp_path / "repo"
        source = brain.legacy_brain(repo / "brain" / "antigua")
    (repo / ".git").mkdir(parents=True, exist_ok=True)
    (repo / "brain").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("mcc.cli.wiring.project_root", lambda: repo)
    before = snapshot(source)

    code, document = machine.run(*command(source, "--with-general"))

    assert (code, document["error"]["code"]) == (3, "SOURCE_OVERLAPS_STORE")
    assert snapshot(source) == before
    assert not any(machine.store.iterdir())
