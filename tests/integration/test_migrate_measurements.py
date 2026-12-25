"""E03-REQ-07.3 to 07.6: `mcc migrate legacy` brings the measurements of each card."""

import json
import random
import shutil
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from mcc.workspace.adoption_api import adopt_measurements
from tests.support import legacy
from tests.support.brain import Sandbox, sandbox, snapshot
from tests.support.legacy_compare import comparar
from tests.unit.test_brain_compare import random_cards

PROJECT = "cuenta-inventada"


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    return sandbox(tmp_path, monkeypatch, capsys)


def compare(box: Sandbox, project: str) -> dict[str, Any]:
    exit_code, document = box.run("brain", "compare", "hook", "--project", project)
    assert exit_code == 0, document
    return document


def card_file(source: Path, stem: str) -> Path:
    return source / "cerebro" / "videos" / f"{stem}.json"


def change(source: Path, stem: str, **changes: Any) -> None:
    path = card_file(source, stem)
    path.write_text(json.dumps(json.loads(path.read_text()) | changes), encoding="utf-8")


def measured(box: Sandbox, stem: str) -> list[dict[str, Any]]:
    folder = box.store / "projects" / PROJECT / "videos" / stem.replace("-", "", 2)
    path = folder / "metrics" / f"instagram-{PROJECT}.jsonl"
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture
def source(box: Sandbox, tmp_path: Path) -> Path:
    folder = legacy.legacy(tmp_path.resolve() / "antiguo")
    change(folder, legacy.PUBLISHED, mediciones=[{"dia": 2, "vistas": 4}, {"dia": 7, "vistas": 9}])
    change(folder, legacy.QUEUED, mediciones=[{"dia": 7, "vistas": 5}])
    change(folder, legacy.MISSING, nicho="puentes", mediciones=[{"dia": 7, "vistas": 1000}])
    return folder


def migrate(box: Sandbox, source: Path, *options: str) -> dict[str, Any]:
    exit_code, document = box.run("migrate", "legacy", "--from", str(source), *options)
    assert exit_code == 0, document
    return document


def test_import_is_idempotent_and_never_rewrites(box: Sandbox, source: Path) -> None:
    original = snapshot(source)
    dry = migrate(box, source, "--dry-run")
    assert not (box.store / "projects" / PROJECT).exists()
    first = migrate(box, source)
    stored = snapshot(box.store / "projects" / PROJECT / "videos")
    again = migrate(box, source)

    assert snapshot(source) == original
    assert snapshot(box.store / "projects" / PROJECT / "videos") == stored
    added = [v["measurements"]["added"] for v in first["data"]["videos"] if "measurements" in v]
    assert added == [2, 1, 0]
    assert [v["measurements"] for v in dry["data"]["videos"] if "measurements" in v] == [
        v["measurements"] for v in first["data"]["videos"] if "measurements" in v
    ]
    assert again["data"]["changed"] is False
    events = "".join(p.read_text() for p in (box.store / "projects" / PROJECT / "events").iterdir())
    assert events.count("video.measurements_imported") == 2

    change(
        source,
        legacy.PUBLISHED,
        mediciones=[{"dia": 2, "vistas": 4}, {"dia": 7, "vistas": 77}, {"dia": 28, "vistas": 90}],
    )
    third = migrate(box, source)

    assert [row["views"] for row in measured(box, legacy.PUBLISHED)] == [4, 9, 90]
    assert "MEASUREMENT_CHANGED" in [w["code"] for w in third["warnings"]]
    entry = next(v for v in third["data"]["videos"] if legacy.PUBLISHED in v["source"])
    assert (entry["measurements"]["added"], entry["measurements"]["source_changed"]) == (1, [7])


def test_another_niche_is_left_out_and_the_result_is_that_of_the_legacy(
    box: Sandbox, source: Path
) -> None:
    document = migrate(box, source)

    assert measured(box, legacy.MISSING) == []
    assert any("other_niche" in w["message"] for w in document["warnings"])
    data = compare(box, project=PROJECT)["data"]
    cards = [
        json.loads(card_file(source, stem).read_text())
        for stem in (legacy.PUBLISHED, legacy.QUEUED)
    ]
    expected, _ = comparar(cards, "gancho", "vistas", "instagram", "short")
    keys = ("value", "median", "count", "min", "max")
    assert [tuple(r[k] for k in keys) for r in data["groups"][0]["options"]] == expected
    # The card of the other niche is there, with no measurement, and so is the spare video.
    assert data["unmeasured"] == 2


def test_a_broken_stored_line_stops_the_append(box: Sandbox, source: Path) -> None:
    migrate(box, source)
    stem = legacy.PUBLISHED.replace("-", "", 2)
    path = box.store / "projects" / PROJECT / "videos" / stem / "metrics"
    target = path / f"instagram-{PROJECT}.jsonl"
    target.write_text("{roto\n", encoding="utf-8")

    document = migrate(box, source)

    assert target.read_text() == "{roto\n"
    assert "IMPORT_INCOMPLETE" in [w["code"] for w in document["warnings"]]


def test_measurements_that_are_no_list_are_reported(box: Sandbox, source: Path) -> None:
    change(source, legacy.PUBLISHED, mediciones={"dia": 7})

    document = migrate(box, source)

    assert any("(mediciones): invalid_field" in w["message"] for w in document["warnings"])
    assert measured(box, legacy.PUBLISHED) == []


def entry_of(document: dict[str, Any], stem: str) -> dict[str, Any]:
    found: dict[str, Any] = next(v for v in document["data"]["videos"] if stem in v["source"])
    return found


def test_each_measurement_of_the_source_is_accounted_for(box: Sandbox, source: Path) -> None:
    # Built in two pieces for the secret scanner.
    credential = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    items: list[Any] = [
        {"dia": 7, "vistas": 9, "me_gusta": -1, "alcance": credential, "nota": credential},
        "roto",
        {"vistas": 3},
        {"dia": "7", "vistas": 3},
        {"dia": 30000, "vistas": 3},
        {"dia": 2, "vistas": float("nan")},
    ]
    change(source, legacy.PUBLISHED, mediciones=items)

    dry = migrate(box, source, "--dry-run")
    document = migrate(box, source)

    report = entry_of(document, legacy.PUBLISHED)["measurements"]
    assert entry_of(dry, legacy.PUBLISHED)["measurements"] == report
    assert report["excluded"] == [
        {"index": 1, "reason": "invalid_record"},
        {"index": 2, "reason": "no_age"},
        {"index": 3, "reason": "invalid_age"},
        {"index": 4, "reason": "future_date"},
    ]
    assert report["added"] + len(report["excluded"]) == len(items)
    assert report["invalid"] == [
        {"index": 0, "field": "alcance"},
        {"index": 0, "field": "me_gusta"},
        {"index": 5, "field": "vistas"},
    ]
    assert [row["age_days"] for row in measured(box, legacy.PUBLISHED)] == [7, 2]
    # The other card is not stopped by this one.
    assert len(measured(box, legacy.QUEUED)) == 1
    messages = " ".join(w["message"] for w in document["warnings"])
    assert "future_date" in messages and "me_gusta" in messages
    assert credential not in json.dumps([dry, document])
    for path in box.store.rglob("*"):
        assert path.is_dir() or credential.encode() not in path.read_bytes()


def test_a_measurement_without_a_date_is_not_a_fact_until_it_has_one(
    box: Sandbox, source: Path
) -> None:
    change(source, legacy.QUEUED, publicado=None)

    first = migrate(box, source)

    assert measured(box, legacy.QUEUED) == []
    assert entry_of(first, legacy.QUEUED)["measurements"]["excluded"] == [
        {"index": 0, "reason": "no_publication_date"}
    ]
    change(source, legacy.QUEUED, publicado="2026-03-04")

    second = migrate(box, source)

    (row,) = measured(box, legacy.QUEUED)
    assert (row["fetched_at"], row["source"]) == (
        "2026-03-11T00:00:00+01:00",
        f"cerebro/videos/{legacy.QUEUED}.json",
    )
    assert entry_of(second, legacy.QUEUED)["measurements"]["added"] == 1


def test_what_mcc_measured_since_is_neither_rewritten_nor_doubled(
    box: Sandbox, source: Path
) -> None:
    change(source, legacy.PUBLISHED, mediciones=[])
    migrate(box, source)
    stem = legacy.PUBLISHED.replace("-", "", 2)
    folder = box.store / "projects" / PROJECT / "videos" / stem / "metrics"
    folder.mkdir()
    target = folder / f"instagram-{PROJECT}.jsonl"
    own = json.dumps({"source": "api", "age_days": 7, "views": 50})
    target.write_text(own, encoding="utf-8")
    change(source, legacy.PUBLISHED, mediciones=[{"dia": 2, "vistas": 4}, {"dia": 7, "vistas": 9}])

    first = migrate(box, source)
    stored = target.read_bytes()
    again = migrate(box, source)

    assert stored.decode().startswith(own + "\n")
    assert [row.get("views") for row in measured(box, legacy.PUBLISHED)] == [50, 4]
    report = entry_of(first, legacy.PUBLISHED)["measurements"]
    assert (report["added"], report["measured_by_mcc"]) == (1, [7])
    assert target.read_bytes() == stored and again["data"]["changed"] is False


def test_the_dry_run_names_the_files_of_measurements(box: Sandbox, source: Path) -> None:
    document = migrate(box, source, "--dry-run")

    stem = legacy.PUBLISHED.replace("-", "", 2)
    path = f"projects/{PROJECT}/videos/{stem}/metrics/instagram-{PROJECT}.jsonl"
    assert path in document["data"]["plan"]["creates"]
    assert not (box.store / "projects" / PROJECT).exists()


def test_only_the_project_of_the_source_is_written(box: Sandbox, source: Path) -> None:
    migrate(box, source)
    projects = box.store / "projects"
    stem = legacy.PUBLISHED.replace("-", "", 2)
    # The same video, copied by hand into the other project.
    shutil.copytree(projects / PROJECT / "videos" / stem, projects / "astro" / "videos" / stem)
    before = snapshot(projects / "astro")
    change(source, legacy.PUBLISHED, mediciones=[{"dia": 2, "vistas": 4}, {"dia": 28, "vistas": 8}])

    migrate(box, source)

    assert snapshot(projects / "astro") == before
    assert [row["age_days"] for row in measured(box, legacy.PUBLISHED)] == [2, 7, 28]


def test_two_of_the_same_day_are_both_kept_and_not_repeated(box: Sandbox, source: Path) -> None:
    change(source, legacy.QUEUED, mediciones=[{"dia": 7, "vistas": 5}, {"dia": 7, "vistas": 6}])

    migrate(box, source)
    again = migrate(box, source)

    assert [row["views"] for row in measured(box, legacy.QUEUED)] == [5, 6]
    assert entry_of(again, legacy.QUEUED)["measurements"]["unchanged"] == 2
    assert again["data"]["changed"] is False


def test_a_card_without_niche_and_one_whose_video_clashes_say_so(
    box: Sandbox, source: Path
) -> None:
    change(source, legacy.QUEUED, nicho="")
    stem = legacy.PUBLISHED.replace("-", "", 2)
    folder = box.store / "projects" / PROJECT / "videos" / stem
    migrate(box, source)
    manifest = folder / "video.json"
    # Another video, not adopted from this card, sits where it would go.
    stored = json.loads(manifest.read_text())
    del stored["legacy"]
    manifest.write_text(json.dumps(stored), encoding="utf-8")
    change(source, legacy.PUBLISHED, mediciones=[{"dia": 28, "vistas": 90}, {"vistas": 1}])

    document = migrate(box, source)

    assert entry_of(document, legacy.QUEUED)["measurements"]["excluded"] == [
        {"index": 0, "reason": "no_niche"}
    ]
    assert entry_of(document, legacy.PUBLISHED)["measurements"]["excluded"] == [
        {"index": 0, "reason": "video_not_imported"},
        {"index": 1, "reason": "no_age"},
    ]
    assert [row["age_days"] for row in measured(box, legacy.PUBLISHED)] == [2, 7]


def views(box: Sandbox, stem: str) -> list[Any]:
    return [row["views"] for row in measured(box, stem)]


def of_day_seven(*figures: int) -> list[dict[str, Any]]:
    return [{"dia": 7, "vistas": figure} for figure in figures]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (of_day_seven(5), of_day_seven(6, 5)),
        ([{"dia": "7", "vistas": 6}, *of_day_seven(5)], of_day_seven(6, 5)),
    ],
    ids=["inserted-before", "corrected-before"],
)
def test_one_of_the_same_day_is_neither_lost_nor_doubled(
    box: Sandbox, source: Path, before: list[Any], after: list[Any]
) -> None:
    change(source, legacy.QUEUED, mediciones=before)
    migrate(box, source)
    change(source, legacy.QUEUED, mediciones=after)

    document = migrate(box, source)

    assert views(box, legacy.QUEUED) == [5, 6]
    report = entry_of(document, legacy.QUEUED)["measurements"]
    assert (report["added"], report["unchanged"], report["source_changed"]) == (1, 1, [])


def test_reordering_the_source_changes_nothing(box: Sandbox, source: Path) -> None:
    change(source, legacy.QUEUED, mediciones=of_day_seven(5, 6, 7))
    migrate(box, source)
    stored = measured(box, legacy.QUEUED)
    change(source, legacy.QUEUED, mediciones=of_day_seven(7, 5, 6))

    document = migrate(box, source)

    assert measured(box, legacy.QUEUED) == stored
    assert document["data"]["changed"] is False
    assert entry_of(document, legacy.QUEUED)["measurements"]["source_changed"] == []


def test_what_the_source_no_longer_has_stays_and_is_said(box: Sandbox, source: Path) -> None:
    migrate(box, source)
    change(source, legacy.QUEUED, mediciones=[])
    change(source, legacy.PUBLISHED, mediciones=[{"dia": 2, "vistas": 4}])

    document = migrate(box, source)

    assert (views(box, legacy.PUBLISHED), views(box, legacy.QUEUED)) == ([4, 9], [5])
    for stem in (legacy.PUBLISHED, legacy.QUEUED):
        assert entry_of(document, stem)["measurements"]["removed_at_source"] == [7]
        assert any(
            w["code"] == "MEASUREMENT_CHANGED" and stem in w["message"]
            for w in document["warnings"]
        )


def own_line(**figures: Any) -> str:
    line = {"source": "api", "fetched_at": "2026-03-10T00:00:00+01:00", "age_days": 7}
    return json.dumps(line | {"views": None} | figures)


def measure_with_mcc(box: Sandbox, stem: str, line: str) -> None:
    folder = box.store / "projects" / PROJECT / "videos" / stem.replace("-", "", 2) / "metrics"
    folder.mkdir()
    (folder / f"instagram-{PROJECT}.jsonl").write_text(line + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    "line",
    [own_line(), own_line(likes=3)],
    ids=["no-figures", "other-figures"],
)
def test_a_figure_that_mcc_lacks_is_not_dropped(box: Sandbox, source: Path, line: str) -> None:
    change(source, legacy.QUEUED, mediciones=[])
    migrate(box, source)
    measure_with_mcc(box, legacy.QUEUED, line)
    change(source, legacy.QUEUED, mediciones=of_day_seven(900))

    first = migrate(box, source)
    again = migrate(box, source)

    assert views(box, legacy.QUEUED) == [None, 900]
    assert entry_of(first, legacy.QUEUED)["measurements"]["measured_by_mcc"] == []
    assert again["data"]["changed"] is False
    options = compare(box, PROJECT)["data"]["groups"][0]["options"]
    # With the 9 of the published video, the median of both is that of 9 and 900.
    assert [(o["count"], o["median"]) for o in options] == [(2, 454.5)]


def test_each_dropped_measurement_is_warned(box: Sandbox, source: Path) -> None:
    change(source, legacy.QUEUED, mediciones=[])
    migrate(box, source)
    measure_with_mcc(box, legacy.QUEUED, own_line(views=50))
    change(source, legacy.QUEUED, mediciones=of_day_seven(900, 901))

    document = migrate(box, source)

    assert views(box, legacy.QUEUED) == [50]
    said = [w for w in document["warnings"] if "measured_by_mcc" in w["message"]]
    assert len(said) == 2 and all(legacy.QUEUED in w["message"] for w in said)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [({"red": "youtube"}, "other_network"), ({"titulo": ""}, "missing_field")],
)
def test_the_measurements_of_a_card_left_out_are_counted(
    box: Sandbox, source: Path, changes: dict[str, Any], reason: str
) -> None:
    change(source, legacy.QUEUED, mediciones=of_day_seven(5, 6), **changes)

    document = migrate(box, source)

    assert entry_of(document, legacy.QUEUED)["measurements"]["excluded"] == [
        {"index": 0, "reason": reason},
        {"index": 1, "reason": reason},
    ]
    assert any(f"(mediciones): {reason} (2)" in w["message"] for w in document["warnings"])


def test_unknown_fields_are_reported_without_secrets(box: Sandbox, source: Path) -> None:
    # Built in two pieces for the secret scanner.
    credential = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    item = {"dia": 7, "vistas": 5, "impresiones": credential, credential: 1}
    change(source, legacy.QUEUED, mediciones=[item])

    document = migrate(box, source)

    assert entry_of(document, legacy.QUEUED)["measurements"]["unknown_fields"] == [
        {"index": 0, "field": "impresiones"},
        {"index": 0, "field": "[oculto]"},
    ]
    assert any("unknown_field (2)" in w["message"] for w in document["warnings"])
    assert credential not in json.dumps(document)


def test_a_video_that_was_not_adopted_from_the_card_gets_nothing(
    box: Sandbox, source: Path
) -> None:
    migrate(box, source)
    before = snapshot(box.store / "projects" / PROJECT / "videos")
    other = "cerebro/videos/2026-03-04-otra.json"
    row = measured(box, legacy.QUEUED)[0] | {"source": other, "age_days": 8}

    found = adopt_measurements(
        PROJECT,
        f"instagram-{PROJECT}",
        "20260304",
        "dos-faros",
        other,
        [row],
        request_id="prueba",
        dry_run=False,
    )

    assert found is None
    assert snapshot(box.store / "projects" / PROJECT / "videos") == before


def test_compare_in_text_says_each_warning_once(box: Sandbox, source: Path) -> None:
    migrate(box, source)
    stem = legacy.QUEUED.replace("-", "", 2)
    folder = box.store / "projects" / PROJECT / "videos" / stem / "metrics"
    (folder / f"instagram-{PROJECT}.jsonl").write_text("{roto\n", encoding="utf-8")
    box.capsys.readouterr()

    order = ("brain", "compare", "hook", "--project", PROJECT, "--human")
    assert execute(create_app(), order) == 0

    assert box.capsys.readouterr().out.count("(unreadable_line)") == 1


def test_the_import_keeps_the_result_of_the_legacy(
    box: Sandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chance = random.Random(34)
    seen = 0
    for number in range(50):
        monkeypatch.setenv("MCC_CONTENT_ROOT", str(tmp_path.resolve() / f"store-{number}"))
        (tmp_path / f"store-{number}").mkdir()
        folder = tmp_path.resolve() / f"antiguo-{number}"
        legacy.write(folder, "diario/RUTINA.md", legacy.ROUTINE)
        cards = [legacy.card("v", **card) for card in random_cards(chance)[:8]]
        cards = cards or [legacy.card("v")]
        for position, data in enumerate(cards):
            legacy.write(folder, f"cerebro/videos/2026-03-01-v{position:02}.json", data)
        migrate(box, folder)
        field, theirs = chance.choice([("format", "formato"), ("hook", "gancho")])
        metric, metrica = chance.choice([("views", "vistas"), ("likes", "me_gusta")])
        order = ("brain", "compare", field, "--project", PROJECT, "--metric", metric)
        exit_code, document = box.run(*order)
        assert exit_code == 0, document
        groups = {g["length_class"]: g for g in document["data"]["groups"]}
        for length_class in ("short", "largo"):
            expected, unmeasured = comparar(cards, theirs, metrica, "instagram", length_class)
            group = groups.get(length_class, {"options": [], "unmeasured": 0})
            keys = ("value", "median", "count", "min", "max")
            assert [tuple(r[k] for k in keys) for r in group["options"]] == expected
            assert group["unmeasured"] == unmeasured
            seen += len(expected)
    assert seen > 50
