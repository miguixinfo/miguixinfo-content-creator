"""E03-REQ-07 to 09, INV-11 and INV-13: `mcc brain compare`."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.support.brain import Sandbox, sandbox, snapshot

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
ACCOUNT = "instagram-viajera"


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    monkeypatch.setattr("mcc.brain.wiring._now", lambda: NOW)
    box = sandbox(tmp_path, monkeypatch, capsys)
    for project_id, account, platform in (
        ("viajes", ACCOUNT, "instagram"),
        ("viajes", "youtube-viajera", "youtube"),
        ("astro", "instagram-cielo", "instagram"),
    ):
        order = [
            *("account", "create", account, "--platform", platform, "--handle", f"@{account}"),
            *("--timezone", "Europe/Madrid", "--credential-ref", "CUENTA_INVENTADA"),
        ]
        assert box.run(*order)[0] == 0
        assert box.run("project", "add-account", project_id, account)[0] == 0
    for project_id in ("viajes", "astro"):
        manifest = box.store / "projects" / project_id / "project.yaml"
        text = manifest.read_text(encoding="utf-8")
        manifest.write_text(text.replace("niche: null", "niche: faros"), encoding="utf-8")
    return box


def video(
    box: Sandbox,
    slug: str,
    views: int | None = None,
    *,
    project: str = "viajes",
    account: str = ACCOUNT,
    length: str = "short",
    hook: str = "pregunta",
    lines: list[str] | None = None,
) -> Path:
    """A video made with `mcc`, with the hook in its manifest as an import would leave it."""
    order = ["video", "create", slug, "--project", project, "--date", "20260301"]
    exit_code, document = box.run(*order, "--length-class", length)
    assert exit_code == 0, document
    (folder,) = (box.store / "projects" / project / "videos").glob(f"20260301-{slug}")
    manifest = json.loads((folder / "video.json").read_text(encoding="utf-8"))
    manifest["legacy"] = {"hook": hook}
    (folder / "video.json").write_text(json.dumps(manifest), encoding="utf-8")
    if lines is None and views is not None:
        lines = [line(views=views)]
    if lines is not None:
        (folder / "metrics").mkdir()
        (folder / "metrics" / f"{account}.jsonl").write_text("\n".join(lines), encoding="utf-8")
    return folder


def line(**changes: Any) -> str:
    return json.dumps(
        {
            "source": "inventada",
            "fetched_at": "2026-03-08T00:00:00+01:00",
            "age_days": 7,
            "views": 10,
        }
        | changes
    )


def compare(box: Sandbox, *options: str, project: str = "viajes") -> dict[str, Any]:
    exit_code, document = box.run("brain", "compare", "hook", "--project", project, *options)
    assert (exit_code, document["command"]) == (0, "brain compare"), document
    return document


def test_one_group_per_network_and_type_and_only_this_project(box: Sandbox) -> None:
    video(box, "uno", 10)
    video(box, "dos", 20, length="largo")
    video(box, "tres", 30, account="youtube-viajera")
    video(box, "cuatro", 40, account="youtube-viajera", length="largo")
    video(box, "ajeno", 999, project="astro", account="instagram-cielo")
    before = snapshot(box.store)

    first, second = compare(box), compare(box)

    assert snapshot(box.store) == before
    assert (first["data"], first["warnings"]) == (second["data"], second["warnings"])
    groups = first["data"]["groups"]
    assert [(g["niche"], g["platform"], g["length_class"]) for g in groups] == [
        ("faros", "instagram", "largo"),
        ("faros", "instagram", "short"),
        ("faros", "youtube", "largo"),
        ("faros", "youtube", "short"),
    ]
    assert [g["options"][0]["max"] for g in groups] == [20, 10, 40, 30]
    assert [g["options"][0]["count"] for g in groups] == [1, 1, 1, 1]
    only = compare(box, "--platform", "youtube", "--length-class", "short")["data"]["groups"]
    assert [(g["platform"], g["length_class"]) for g in only] == [("youtube", "short")]


def test_unmeasured_videos_and_the_ids_of_those_used(box: Sandbox) -> None:
    for number in range(3):
        video(box, f"medido-{number}", number)
    video(box, "nulo", lines=[line(views=None)])
    video(box, "sin-nada")

    data = compare(box)["data"]

    assert (data["unmeasured"], data["incomplete"]) == (2, False)
    reasons = [e["reason"] for e in data["excluded"]]
    assert reasons == ["no_measurement", "no_network"]
    (option,) = data["groups"][0]["options"]
    assert (option["count"], len(set(option["videos"])), option["min"]) == (3, 3, 0)
    assert compare(box, "--metric", "likes")["data"]["unmeasured"] == 5


def test_what_cannot_be_read_is_named(box: Sandbox) -> None:
    video(box, "roto", lines=["{no es json", line(views="muchas"), line(source=None), line()])
    broken = video(box, "manifiesto")
    (broken / "video.json").write_text("{", encoding="utf-8")
    video(box, "cuenta", account="instagram-fantasma", lines=[line()])

    document = compare(box)

    data = document["data"]
    assert data["incomplete"] is True
    assert [e["reason"] for e in data["excluded"] if "line" in e] == [
        "unknown_account",
        "unreadable_line",
        "invalid_value",
        "missing_source",
    ]
    codes = [w["code"] for w in document["warnings"]]
    assert codes.count("MEASUREMENT_EXCLUDED") == 4
    assert "MANIFEST_INVALID" in codes
    assert data["groups"][0]["options"][0]["count"] == 1


def test_linked_measurements_of_another_project_are_not_read(box: Sandbox) -> None:
    theirs = video(box, "ajeno", 999, project="astro")
    mine = video(box, "enlace")
    (mine / "metrics").symlink_to(theirs / "metrics")

    data = compare(box)["data"]

    assert (data["groups"], data["incomplete"]) == ([], True)


def test_a_project_without_niche_compares_nothing(box: Sandbox) -> None:
    video(box, "uno", 10)
    manifest = box.store / "projects" / "viajes" / "project.yaml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("niche: faros", "niche: null"), encoding="utf-8")

    data = compare(box)["data"]

    assert (data["groups"], [e["reason"] for e in data["excluded"]]) == ([], ["no_niche"])


@pytest.mark.parametrize("options", [("--metric", "vistas"), ("--length-class", "corto")])
def test_an_unknown_filter_is_a_usage_error(box: Sandbox, options: tuple[str, str]) -> None:
    assert box.run("brain", "compare", "hook", "--project", "viajes", *options)[0] == 2


def test_an_imported_video_without_measurements_counts_on_its_network(box: Sandbox) -> None:
    folder = video(box, "importado")
    manifest = json.loads((folder / "video.json").read_text(encoding="utf-8"))
    manifest["legacy"] = {"source": "cerebro/videos/2026-03-01-importado.json"}
    (folder / "video.json").write_text(json.dumps(manifest), encoding="utf-8")

    data = compare(box)["data"]

    (group,) = data["groups"]
    assert (group["platform"], group["unmeasured"], group["options"]) == ("instagram", 1, [])
    assert group["result"] == "insuficiente"


def test_the_first_of_two_equally_near_measurements_counts(box: Sandbox) -> None:
    lines = [line(age_days=age, views=age) for age in (4, 5, 6, 8, 10, 11)]
    video(box, "dias", lines=lines)

    assert compare(box)["data"]["groups"][0]["options"][0]["median"] == 6
