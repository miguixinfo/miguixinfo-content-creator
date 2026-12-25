"""E02-REQ-01.6 to 01.10, 02.4, 03.4, 03.5, INV-2, INV-4, INV-6 and INV-13: `migrate legacy`."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.migration.adapters.outbound import legacy_folder
from mcc.shared.api import looks_secret_strict as looks_secret
from mcc.workspace.api import publishing_approval, spending_limit, video_approval
from tests.integration import test_project_state as state
from tests.support import legacy as old
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree

PROJECT = "cuenta-inventada"
ACCOUNT = f"instagram-{PROJECT}"
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4
META_TOKEN = "EAA" + "Gm0ZCqk3ZBo7Y" * 4


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return old.legacy(tmp_path / "antigua")


def command(source: Path, *extra: str) -> tuple[str, ...]:
    return ("migrate", "legacy", "--from", str(source), *extra)


def run(m: Machine, source: Path, *extra: str) -> dict[str, Any]:
    data: dict[str, Any] = m.ok(*command(source, *extra))["data"]
    return data


def videos(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {Path(v["source"]).stem: v for v in data["videos"]}


def manifest(m: Machine, card: str) -> Path:
    date, slug = card[:10].replace("-", ""), card[11:]
    return m.folder(PROJECT) / "videos" / f"{date}-{slug}" / "video.json"


def read(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    loaded: dict[str, Any] = yaml.safe_load(text)
    return loaded


def stats(folder: Path, skip: str = "mcc-content") -> dict[str, tuple[int, int, int, str]]:
    """Content, mode and dates of everything: a rewrite with the same bytes shows too."""
    found = {}
    for path in [folder, *folder.rglob("*")]:
        if skip in path.parts:
            continue
        status = path.lstat()
        content = old.sha256(path) if path.is_file() and not path.is_symlink() else ""
        mtime = 0 if path == folder else status.st_mtime_ns
        found[str(path)] = (status.st_mode, mtime, status.st_size if content else 0, content)
    return found


def everything(folder: Path) -> str:
    return "\n".join(
        path.relative_to(folder).as_posix() + " " + path.read_bytes().decode("utf-8", "replace")
        for path in folder.rglob("*")
        if path.is_file()
    )


@pytest.fixture
def read_only(source: Path) -> Iterator[Path]:
    paths = [source, *source.rglob("*")]
    for path in paths:
        path.chmod(0o555 if path.is_dir() else 0o444)
    yield source
    for path in paths:
        path.chmod(0o755 if path.is_dir() else 0o644)


# E02-REQ-01.6, 02.4, 03.4 and 03.5.


def test_three_cards_become_a_project_an_account_and_three_videos(
    machine: Machine, source: Path
) -> None:
    data = run(machine, source)

    assert data["changed"] is True
    assert data["project"] == {"project_id": PROJECT, "outcome": "created"}
    project = read(machine.folder(PROJECT) / "project.yaml")
    jsonschema.validate(project, load("project.schema.json"))
    assert (project["kind"], project["name"], project["niche"]) == (
        "generated",
        "@cuenta.inventada",
        "faros",
    )
    assert project["accounts"] == [ACCOUNT]
    assert project["excluded_topics"] == [
        "salud",
        "finanzas",
        "política",
        "personas reales reconocibles",
        "imágenes ajenas",
    ]
    assert {card: v["outcome"] for card, v in videos(data).items()} == dict.fromkeys(
        old.CARDS, "imported"
    )
    assert data["files_without_card"] == []
    assert [r["source"] for r in data["reserve"]] == ["diario/reserva-faro.mp4"]


def test_the_imported_account_is_in_the_cloud_and_off(machine: Machine, source: Path) -> None:
    run(machine, source)

    account = read(machine.store / "accounts" / ACCOUNT / "account.yaml")
    jsonschema.validate(account, load("account.schema.json"))
    assert account["timezone"] == "Europe/Madrid"
    assert account["handle"] == "@cuenta.inventada"
    assert account["publishing"] == {
        "enabled": False,
        "runner": "cloud",
        "max_per_day": 1,
        "stale_after_h": 20,
        "slots": [],
        "reserve_after": None,
    }


def test_the_authorization_and_caps_say_where_and_when_they_were_decided(
    machine: Machine, source: Path
) -> None:
    run(machine, source)

    project = read(machine.folder(PROJECT) / "project.yaml")
    origin = "Encargo de Miguel del 2026-03-02, citado en diario/RUTINA.md"
    assert project["authorizations"] == [
        {
            "account_id": ACCOUNT,
            "mode": "standing",
            "scope": ["*"],
            "granted_by": "owner",
            "granted_at": "2026-03-02T00:00:00+01:00",
            "source": origin,
            "revoked_at": None,
        }
    ]
    assert project["budgets"] == [
        {
            "provider": "elevenlabs",
            "unit": "credits",
            "daily": 1000,
            "monthly": 15000,
            "authorized_by": "owner",
            "authorized_at": "2026-03-02T00:00:00+01:00",
            "source": origin,
        }
    ]
    assert spending_limit(PROJECT, "elevenlabs", "credits").daily == 1000


def test_nothing_that_is_imported_may_be_published(machine: Machine, source: Path) -> None:
    data = run(machine, source)

    answer = publishing_approval(PROJECT, ACCOUNT)
    assert (answer.allowed, answer.reason) == (False, "account_disabled")
    for entry in videos(data).values():
        assert video_approval(PROJECT, entry["video_id"]).allowed is False


def test_delivered_videos_are_approved_and_the_one_without_file_is_archived(
    machine: Machine, source: Path
) -> None:
    data = run(machine, source)

    found = videos(data)
    assert [found[c]["status"] for c in old.CARDS] == ["approved", "approved", "archived"]
    assert [found[c]["publication"] for c in old.CARDS] == ["published", "queued", "none"]
    assert found[old.MISSING]["reason"] == "mp4_not_found"
    for card in old.CARDS:
        document = read(manifest(machine, card))
        jsonschema.validate(document, load("video.schema.json"))
        assert document["legacy"]["source"] == f"cerebro/videos/{card}.json"
        assert "notas" not in json.dumps(document)
    published = read(manifest(machine, old.PUBLISHED))
    original = source / "diario" / f"{old.PUBLISHED}.mp4"
    copy = manifest(machine, old.PUBLISHED).parent / "renders" / "v001.mp4"
    assert copy.read_bytes() == original.read_bytes()
    assert published["renders"][0]["sha256"] == old.sha256(original)
    assert published["approval"]["approved_by"] == "standing"
    assert published["approval"]["authorization"]["account_id"] == ACCOUNT
    assert published["decisions"][-1]["actor"] == "migration"
    assert published["legacy"]["url"] == old.PUBLISHED_URL
    assert read(manifest(machine, old.MISSING))["renders"] == []


def test_the_history_is_written_by_the_migration(machine: Machine, source: Path) -> None:
    run(machine, source)

    events = machine.events(PROJECT)
    assert sorted(e["type"] for e in events) == [
        "authorization.granted",
        "budget.approved",
        "publication.imported",
        "publication.imported",
        "publication.imported",
        "video.imported",
        "video.imported",
        "video.imported",
        "video.imported",
    ]
    assert {e["actor"] for e in events} == {"migration"}
    for event in events:
        jsonschema.validate(event, load("event.schema.json"))


# E02-REQ-01.7 and INV-4.


def test_a_read_only_source_is_imported_and_left_as_it_was(
    machine: Machine, read_only: Path
) -> None:
    before = stats(read_only)

    run(machine, read_only)

    assert stats(read_only) == before


def test_no_file_of_the_source_is_ever_opened_to_write(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[str, int]] = []
    real = os.open

    def spy(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        opened.append((str(path), flags))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy)
    before = stats(source)

    run(machine, source)

    of_source = [flags for path, flags in opened if path.startswith(str(source))]
    assert of_source
    assert all(flags & os.O_ACCMODE == os.O_RDONLY for flags in of_source)
    assert stats(source) == before


def test_media_is_read_by_pieces(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (source / "diario" / f"{old.QUEUED}.mp4").write_bytes(os.urandom(3 * 1024 * 1024))
    sizes: list[int] = []
    real = os.read

    def spy(handle: int, size: int) -> bytes:
        sizes.append(size)
        return real(handle, size)

    monkeypatch.setattr(os, "read", spy)

    run(machine, source)

    assert len(sizes) > 3
    assert max(sizes) <= legacy_folder._CHUNK


# E02-REQ-01.8.


def test_importing_again_changes_nothing(machine: Machine, source: Path) -> None:
    first = run(machine, source)
    before = stats(machine.store, skip="-")

    second = run(machine, source)

    assert second["changed"] is False
    assert stats(machine.store, skip="-") == before
    assert {v["outcome"] for v in second["videos"]} == {"existing"}
    assert [v["video_id"] for v in second["videos"]] == [v["video_id"] for v in first["videos"]]
    assert second["account"]["outcome"] == second["project"]["outcome"] == "existing"
    assert second["authorization"]["outcome"] == "existing"
    assert [b["outcome"] for b in second["budgets"]] == ["existing"]


def test_importing_again_adds_only_what_is_new(machine: Machine, source: Path) -> None:
    run(machine, source)
    old.write(source, "cerebro/videos/2026-03-06-nuevo.json", old.card("Nuevo"))
    old.write(source, f"cerebro/videos/{old.QUEUED}.json", old.card("Otro título"))

    data = run(machine, source)

    assert data["changed"] is True
    found = videos(data)
    assert found["2026-03-06-nuevo"]["outcome"] == "imported"
    assert found[old.QUEUED]["outcome"] == "source_changed"
    assert found[old.QUEUED]["differences"] == ["title"]
    assert read(manifest(machine, old.QUEUED))["title"] == "Dos faros"


# E02-REQ-01.9.


def test_a_video_changed_with_mcc_is_kept_and_named(machine: Machine, source: Path) -> None:
    first = run(machine, source)
    video_id = videos(first)[old.QUEUED]["video_id"]
    machine.ok(
        "video", "transition", video_id, "archived", "--project", PROJECT, "--actor", "owner"
    )
    changed = manifest(machine, old.QUEUED).read_bytes()

    data = run(machine, source)

    assert data["changed"] is False
    entry = videos(data)[old.QUEUED]
    assert (entry["outcome"], entry["reason"], entry["status"]) == (
        "kept_changed",
        "changed_by_mcc",
        "archived",
    )
    assert manifest(machine, old.QUEUED).read_bytes() == changed


def test_a_video_made_here_in_the_same_folder_is_not_touched(
    machine: Machine, source: Path
) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("video", "create", "un-faro", "--project", PROJECT, "--date", "20260303")
    before = manifest(machine, old.PUBLISHED).read_bytes()

    data = run(machine, source)

    entry = videos(data)[old.PUBLISHED]
    assert (entry["outcome"], entry["reason"]) == ("conflict", "another_video_has_that_folder")
    assert manifest(machine, old.PUBLISHED).read_bytes() == before


def test_a_revoked_authorization_is_not_granted_again(machine: Machine, source: Path) -> None:
    run(machine, source)
    machine.ok(
        "project", "authorize", PROJECT, ACCOUNT, "--revoke", "--source", "mensaje inventado"
    )
    old.write(source, "cerebro/videos/2026-03-06-nuevo.json", old.card("Nuevo", url=""))
    old.write(source, "diario/2026-03-06-nuevo.mp4", b"third video")

    data = run(machine, source)

    assert data["authorization"]["outcome"] == "revoked_kept"
    project = read(machine.folder(PROJECT) / "project.yaml")
    assert [e["revoked_at"] is None for e in project["authorizations"]] == [False]
    assert videos(data)["2026-03-06-nuevo"]["status"] == "review"


def test_what_was_set_by_hand_stays(machine: Machine, source: Path) -> None:
    run(machine, source)
    account = machine.store / "accounts" / ACCOUNT / "account.yaml"
    document = read(account)
    document["publishing"] |= {"max_per_day": 3, "enabled": True}
    account.write_text(yaml.safe_dump(document), encoding="utf-8")
    machine.ok(
        "project",
        "set-budget",
        PROJECT,
        "--provider",
        "elevenlabs",
        "--unit",
        "credits",
        "--daily",
        "10",
        "--monthly",
        "20",
        "--source",
        "otro mensaje",
    )

    data = run(machine, source)

    assert data["changed"] is False
    assert data["account"]["enabled"] is True
    assert read(account) == document
    assert read(machine.folder(PROJECT) / "project.yaml")["budgets"][0]["daily"] == 10


def test_an_archived_project_takes_no_permission_or_video(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("project", "archive", PROJECT)

    data = run(machine, source)

    assert data["authorization"]["outcome"] == "kept_archived"
    assert [b["outcome"] for b in data["budgets"]] == ["kept_archived"]
    assert {v["reason"] for v in data["videos"]} == {"project_archived"}
    assert not (machine.folder(PROJECT) / "videos").exists()


def test_a_paused_project_gets_no_approval(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("project", "pause", PROJECT)

    data = run(machine, source)

    assert videos(data)[old.QUEUED]["status"] == "review"


def test_a_project_of_another_kind_stops_the_import(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "footage")
    before = tree(machine.store)

    exit_code, document = machine.run(*command(source))

    assert (exit_code, document["error"]["code"]) == (5, "ALREADY_EXISTS")
    assert tree(machine.store) == before


def test_an_account_of_another_profile_stops_the_import(machine: Machine, source: Path) -> None:
    machine.ok(
        "account",
        "create",
        ACCOUNT,
        "--platform",
        "instagram",
        "--handle",
        "@otra",
        "--timezone",
        "Europe/Madrid",
        "--credential-ref",
        "INSTAGRAM_PRINCIPAL",
    )
    before = tree(machine.store)

    exit_code, document = machine.run(*command(source))

    assert (exit_code, document["error"]["code"]) == (5, "ALREADY_EXISTS")
    assert tree(machine.store) == before


# E02-REQ-01.10.


def test_a_broken_card_is_reported_and_the_others_come_in(machine: Machine, source: Path) -> None:
    (source / "cerebro" / "videos" / f"{old.QUEUED}.json").write_text("{roto", "utf-8")

    result = machine.ok(*command(source))

    found = videos(result["data"])
    assert found[old.QUEUED] == {
        "source": f"cerebro/videos/{old.QUEUED}.json",
        "outcome": "excluded",
        "reason": "invalid_json",
    }
    assert found[old.PUBLISHED]["outcome"] == found[old.MISSING]["outcome"] == "imported"
    assert [w["code"] for w in result["warnings"]] == [
        "RECORD_EXCLUDED",
        *["PUBLICATION_INCOMPLETE"] * 3,
    ]
    assert not manifest(machine, old.QUEUED).exists()


@pytest.mark.parametrize(
    ("content", "reason", "field"),
    [
        ([1, 2], "invalid_record", None),
        (old.card(""), "missing_field", "titulo"),
        (old.card("T", tipo="medio"), "invalid_field", "tipo"),
        (old.card("T", red="youtube"), "other_network", "red"),
        (old.card("T", duracion_s=-1), "invalid_field", "duracion_s"),
        (old.card("T", url="https://otra.example/x"), "invalid_field", "url"),
        (old.card("T", formato=7), "invalid_field", "formato"),
        (old.card(f"Clave {SECRET}"), "secret_like_value", "titulo"),
        (b"\xff\xfe", "not_utf8", None),
    ],
)
def test_each_record_that_cannot_be_used_says_why(
    machine: Machine, source: Path, content: object, reason: str, field: str | None
) -> None:
    old.write(source, "cerebro/videos/2026-03-07-mala.json", content)

    result = machine.ok(*command(source))

    entry = videos(result["data"])["2026-03-07-mala"]
    assert (entry["outcome"], entry["reason"], entry.get("field")) == ("excluded", reason, field)
    assert SECRET not in json.dumps(result) and META_TOKEN not in json.dumps(result)


def test_bad_names_and_queue_entries_are_reported(machine: Machine, source: Path) -> None:
    old.write(source, "cerebro/videos/sin-fecha.json", old.card("T"))
    old.write(source, "cerebro/videos/2026-13-40-dia.json", old.card("T"))
    queue = json.loads((source / "diario" / "cola.json").read_text("utf-8"))
    old.write(source, "diario/cola.json", [*queue, 5, {"ficha": "2026-03-09-sin-ficha"}])

    data = run(machine, source)

    excluded = sorted(
        (v["source"], v["reason"]) for v in data["videos"] if v["outcome"] == "excluded"
    )
    assert excluded == [
        ("cerebro/videos/2026-13-40-dia.json", "invalid_file_name"),
        ("cerebro/videos/sin-fecha.json", "invalid_file_name"),
        ("diario/cola.json#2", "invalid_entry"),
        ("diario/cola.json#2", "no_video_card"),
    ]


def test_a_file_that_is_not_what_was_published_is_not_taken(machine: Machine, source: Path) -> None:
    (source / "diario" / f"{old.PUBLISHED}.mp4").write_bytes(b"edited afterwards")

    data = run(machine, source)

    entry = videos(data)[old.PUBLISHED]
    assert (entry["status"], entry["reason"]) == ("archived", "mp4_differs_from_published")


def test_a_published_file_is_also_looked_for_at_the_root(machine: Machine, source: Path) -> None:
    (source / "diario" / f"{old.PUBLISHED}.mp4").rename(source / f"{old.PUBLISHED}.mp4")
    queue = json.loads((source / "diario" / "cola.json").read_text("utf-8"))
    old.write(source, "diario/cola.json", queue[1:])

    data = run(machine, source)

    assert videos(data)[old.PUBLISHED]["mp4"]["path"] == f"{old.PUBLISHED}.mp4"


def test_without_the_standing_order_nothing_is_authorized(machine: Machine, source: Path) -> None:
    old.write(source, "diario/RUTINA.md", "# Rutina (@cuenta.inventada)\n")

    data = run(machine, source)

    assert data["authorization"] == {"outcome": "not_in_source", "source": None}
    assert data["budgets"] == []
    assert videos(data)[old.QUEUED]["status"] == "review"
    project = read(machine.folder(PROJECT) / "project.yaml")
    assert project["authorizations"] == project["budgets"] == []


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("diario/RUTINA.md", "# Sin cuenta\n"),
        ("diario/RUTINA.md", None),
        ("diario/cola.json", "{roto"),
        ("publicacion/publicados-instagram.json", {"no": "es una lista"}),
    ],
)
def test_a_source_that_cannot_be_understood_writes_nothing(
    machine: Machine, source: Path, name: str, content: object
) -> None:
    if content is None:
        (source / name).unlink()
    else:
        old.write(source, name, content)

    exit_code, document = machine.run(*command(source))

    assert (exit_code, document["error"]["code"]) == (3, "LEGACY_SOURCE_INVALID")
    assert document["error"]["details"]["path"] == name
    assert tree(machine.store) == {}


@pytest.mark.parametrize("folder", ["nada", "antigua/diario/RUTINA.md", "antigua/estudio"])
def test_a_folder_that_is_not_the_legacy_one_is_refused(
    machine: Machine, source: Path, folder: str
) -> None:
    exit_code, document = machine.run(*command(source.parent / folder))

    assert (exit_code, document["error"]["code"]) == (3, "LEGACY_SOURCE_INVALID")
    assert tree(machine.store) == {}


# `--dry-run`.


def test_a_dry_run_writes_nothing_and_reports_everything(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MCC_HOST_ID")
    before = stats(source)

    data = run(machine, source, "--dry-run")

    assert data["changed"] is False
    assert tree(machine.store) == {}
    assert not machine.state.exists()
    assert stats(source) == before
    assert [videos(data)[c]["status"] for c in old.CARDS] == ["approved", "approved", "archived"]
    assert data["authorization"]["outcome"] == "created"
    assert len(data["plan"]["creates"]) == 13
    assert "store.json" in data["plan"]["creates"]


def test_the_dry_run_says_what_the_import_then_does(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")

    planned = run(machine, source, "--dry-run")
    done = run(machine, source)

    assert [v["status"] for v in planned["videos"]] == [v["status"] for v in done["videos"]]
    assert planned["authorization"] == done["authorization"]


def test_the_report_can_be_read_by_a_person(
    machine: Machine, source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()

    assert execute(create_app(), [*command(source), "--human"]) == 0

    out = capsys.readouterr().out
    assert "Importación terminada." in out
    assert f"cerebro/videos/{old.MISSING}.json: imported mp4_not_found" in out


# The store and the source.


def test_a_new_folder_inside_the_source_can_hold_the_store(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = source / "mcc-content"
    store.mkdir()
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(store))
    before = stats(source)

    first = run(machine, source)
    second = run(machine, source)

    assert first["changed"] is True and second["changed"] is False
    assert stats(source) == before
    assert (store / "store.json").is_file()


@pytest.mark.parametrize(
    ("variable", "folder"),
    [
        ("MCC_CONTENT_ROOT", "antigua"),
        ("MCC_CONTENT_ROOT", "antigua/diario"),
        ("MCC_CONTENT_ROOT", "antigua/cerebro/videos/nuevo"),
        ("MCC_CONTENT_ROOT", "antigua/otra"),
        ("MCC_CONTENT_ROOT", "."),
        ("MCC_STATE_DIR", "antigua/estado"),
        ("MCC_CACHE_DIR", "antigua/cache"),
    ],
)
def test_a_store_that_crosses_the_source_is_refused(
    machine: Machine,
    source: Path,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    folder: str,
) -> None:
    target = source.parent / folder
    target.mkdir(parents=True, exist_ok=True)
    if folder == "antigua/otra":
        (target / "algo").write_text("ya en uso", "utf-8")
    monkeypatch.setenv(variable, str(target))
    before = tree(source.parent)

    exit_code, document = machine.run(*command(source))

    assert (exit_code, document["error"]["code"]) == (3, "SOURCE_OVERLAPS_STORE")
    assert tree(source.parent) == before


def test_links_that_leave_the_source_are_not_followed(
    machine: Machine, source: Path, tmp_path: Path
) -> None:
    outside = old.write(tmp_path / "fuera", "video.mp4", b"not from the source")
    video = source / "diario" / f"{old.QUEUED}.mp4"
    video.unlink()
    video.symlink_to(outside)
    card = old.write(tmp_path / "fuera", "ficha.json", old.card("De fuera"))
    (source / "cerebro" / "videos" / "2026-03-08-enlace.json").symlink_to(card)

    data = run(machine, source)

    found = videos(data)
    assert found["2026-03-08-enlace"]["reason"] == "outside_source"
    assert (found[old.QUEUED]["status"], found[old.QUEUED]["reason"]) == (
        "archived",
        "mp4_outside_source",
    )
    assert "not from the source" not in everything(machine.store)


def test_a_path_of_the_queue_cannot_leave_the_source(machine: Machine, source: Path) -> None:
    old.write(source.parent, "fuera.mp4", b"not from the source")
    old.write(source, "diario/cola.json", [{"ficha": old.MISSING, "video": "../fuera.mp4"}])

    data = run(machine, source)

    assert videos(data)[old.MISSING]["reason"] == "mp4_outside_source"


def test_a_render_left_by_a_stopped_import_is_reused_and_another_is_not(
    machine: Machine, source: Path
) -> None:
    folder = manifest(machine, old.PUBLISHED).parent / "renders"
    old.write(folder, "v001.mp4", (source / "diario" / f"{old.PUBLISHED}.mp4").read_bytes())
    other = manifest(machine, old.QUEUED).parent / "renders"
    old.write(other, "v001.mp4", b"something else")

    data = run(machine, source)

    assert videos(data)[old.PUBLISHED]["outcome"] == "imported"
    assert videos(data)[old.QUEUED]["reason"] == "RENDER_CHANGED"
    assert (other / "v001.mp4").read_bytes() == b"something else"


# INV-2.


def test_no_credential_reaches_the_store_the_history_the_logs_or_the_report(
    machine: Machine, source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    routine = old.ROUTINE + f"\nClave de prueba: {SECRET}\n"
    old.write(source, "diario/RUTINA.md", routine)
    published = json.loads((source / "publicacion/publicados-instagram.json").read_text("utf-8"))
    published[0]["access_token"] = META_TOKEN
    old.write(source, "publicacion/publicados-instagram.json", published)
    old.write(source, f"cerebro/videos/{old.QUEUED}.json", old.card("Dos", notas=SECRET))
    old.write(source, f"cerebro/videos/2026-03-09-{'a1' * 20}.json", old.card("T"))
    old.write(source, "cerebro/videos/2026-03-10-mala.json", f'{{"titulo": "{SECRET}"')

    capsys.readouterr()
    assert execute(create_app(), command(source)) == 0
    printed = capsys.readouterr()

    for text in (printed.out, printed.err, everything(machine.store), everything(machine.state)):
        assert SECRET not in text and META_TOKEN not in text and "a1" * 20 not in text
    # The id of a post is copied into its publication (E05-REQ-01.1); a container is not.
    assert '"1000"' not in everything(machine.store)
    holders = [p for p in machine.store.rglob("*.json") if '"2000"' in p.read_text("utf-8")]
    assert [p.parent.name for p in holders] == ["publications"]


@pytest.mark.parametrize(
    "value",
    [
        SECRET,
        META_TOKEN,
        "ghp_abcdefgh12345678",
        "password: hunter2222",
        "Bearer abcdefgh.ijkl",
        "https://user:pass@example.org/",
        "0123456789abcdef0123456789abcdef",
    ],
)
def test_what_looks_like_a_credential(value: str) -> None:
    assert looks_secret(value)


@pytest.mark.parametrize(
    "value",
    ["¿A qué velocidad tendría que ir?", "que-pasaria-si", "2026-12-23-numeros-con-mas-suerte"],
)
def test_what_does_not(value: str) -> None:
    assert not looks_secret(value)
