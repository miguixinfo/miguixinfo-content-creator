"""E03-REQ-07 to 09, INV-11 and INV-13: `mcc brain compare`."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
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


def patch_manifest(folder: Path, **changes: Any) -> None:
    path = folder / "video.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(manifest | changes), encoding="utf-8")


def publish(folder: Path, account: str) -> None:
    (folder / "publications").mkdir(exist_ok=True)
    (folder / "publications" / f"{account}.json").write_text("{}", encoding="utf-8")


@pytest.mark.parametrize("options", [(), ("--platform", "instagram")])
def test_a_network_filter_hides_nothing_unreadable(box: Sandbox, options: tuple[str, ...]) -> None:
    for number in range(5):
        video(box, f"a-{number}", number, hook="a")
        video(box, f"b-{number}", number, hook="b")
    ghost = video(box, "fantasma", account="instagram-fantasma", lines=[line()])
    bare = video(box, "sin-red")
    ids = [json.loads((f / "video.json").read_text("utf-8"))["id"] for f in (ghost, bare)]

    document = compare(box, *options)

    data = document["data"]
    assert data["incomplete"] is True
    assert data["groups"][0]["result"] == "suficiente"
    assert sorted((e["video_id"], e["reason"]) for e in data["excluded"]) == sorted(
        [(ids[0], "unknown_account"), (ids[0], "no_network"), (ids[1], "no_network")]
    )
    messages = " ".join(w["message"] for w in document["warnings"])
    assert ids[0] in messages
    assert (ids[1] in messages) == bool(options)


def test_a_broken_account_is_reported_under_a_network_filter(box: Sandbox) -> None:
    video(box, "uno", 10)
    (box.store / "accounts" / ACCOUNT / "account.yaml").write_text("{", encoding="utf-8")

    for options in (("--platform", "instagram"), ("--platform", "youtube")):
        document = compare(box, *options)

        assert document["data"]["incomplete"] is True
        reasons = [e["reason"] for e in document["data"]["excluded"]]
        assert reasons == ["unknown_account", "no_network"]
        assert document["warnings"]


def test_a_video_of_another_network_is_left_aside_in_silence(box: Sandbox) -> None:
    video(box, "uno", 10, account="youtube-viajera")

    data = compare(box, "--platform", "instagram")["data"]

    assert (data["groups"], data["excluded"], data["incomplete"]) == ([], [], False)


@pytest.mark.parametrize("options", [(), ("--platform", "youtube")])
def test_a_publication_of_an_unreadable_account_is_named(
    box: Sandbox, options: tuple[str, ...]
) -> None:
    publish(video(box, "uno", 10), "youtube-fantasma")

    document = compare(box, *options)

    data = document["data"]
    assert data["incomplete"] is True
    assert ("youtube-fantasma", "unknown_account") in [
        (e.get("account_id"), e["reason"]) for e in data["excluded"]
    ]
    assert any("youtube-fantasma" in w["message"] for w in document["warnings"])


@pytest.mark.parametrize("name", ["metrics", "publications"])
def test_a_file_where_a_folder_goes_is_reported(box: Sandbox, name: str) -> None:
    (video(box, "uno") / name).write_text("", encoding="utf-8")

    document = compare(box)

    assert document["data"]["incomplete"] is True
    assert any(name in w["message"] for w in document["warnings"])


def test_a_project_without_niche_is_incomplete(box: Sandbox) -> None:
    manifest = box.store / "projects" / "viajes" / "project.yaml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("niche: faros", "niche: null"), encoding="utf-8")

    assert compare(box)["data"]["incomplete"] is True


@pytest.mark.parametrize("name", ["x\nFALSO: ok", "x\u2028FALSO: ok"])
def test_a_file_name_cannot_write_a_line_of_its_own(box: Sandbox, name: str) -> None:
    video(box, "uno", account=name, lines=[line()])
    box.capsys.readouterr()

    order = ("brain", "compare", "hook", "--project", "viajes", "--human")
    assert execute(create_app(), order) == 0
    text = box.capsys.readouterr().out

    assert "FALSO" in text
    assert not [found for found in text.splitlines() if found.startswith("FALSO")]


def test_the_option_comes_from_the_experiment_then_the_legacy(box: Sandbox) -> None:
    video(box, "antiguo", 1, hook="pregunta")
    patch_manifest(
        video(box, "nuevo", 2, hook="pregunta"),
        experiment={"learning_id": "a", "variable": "hook", "format": None, "hook": "dato"},
    )

    options = compare(box)["data"]["groups"][0]["options"]

    assert [o["value"] for o in options] == ["dato", "pregunta"]


def test_a_bad_line_alone_makes_it_incomplete(box: Sandbox) -> None:
    video(box, "roto", lines=["{no es json", line()])

    assert compare(box)["data"]["incomplete"] is True


def test_a_publication_says_the_network_of_an_unmeasured_video(box: Sandbox) -> None:
    publish(video(box, "publicado"), "youtube-viajera")

    data = compare(box, "--platform", "youtube")["data"]

    assert [(g["platform"], g["unmeasured"]) for g in data["groups"]] == [("youtube", 1)]


def test_a_repeated_id_counts_once(box: Sandbox) -> None:
    first = video(box, "uno", 10)
    identifier = json.loads((first / "video.json").read_text(encoding="utf-8"))["id"]
    patch_manifest(video(box, "dos", 20), id=identifier)

    document = compare(box)

    assert document["data"]["incomplete"] is True
    assert document["data"]["groups"][0]["options"][0]["videos"] == [identifier]
    assert [w["code"] for w in document["warnings"]] == ["MANIFEST_INVALID"]


def test_an_option_that_looks_like_a_secret_is_not_repeated(box: Sandbox) -> None:
    secret = "sk-" + "inventada1234567890abcd"
    video(box, "uno", 10, hook=secret)

    document = compare(box)

    assert document["data"]["groups"][0]["options"][0]["value"] == "[oculto]"
    assert secret not in json.dumps(document)
