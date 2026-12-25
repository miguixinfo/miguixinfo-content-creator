"""INV-7, INV-6 and INV-2: what `migrate legacy` must hold after the legacy system moves on."""

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.shared.api import looks_secret_strict as looks_secret
from mcc.workspace.adapters.outbound import renders
from mcc.workspace.adapters.outbound.events import FileEventLog
from mcc.workspace.api import video_approval
from tests.integration import test_migrate_legacy as base
from tests.support import legacy as old
from tests.support.contracts import load

Machine = base.Machine
machine = base.machine
source = base.source
PROJECT, ACCOUNT = base.PROJECT, base.ACCOUNT
run, videos, manifest, read, everything = (
    base.run,
    base.videos,
    base.manifest,
    base.read,
    base.everything,
)

NEW_URL = "https://www.instagram.com/reel/CCCCdddd222/"
REGISTER = "publicacion/publicados-instagram.json"
IG_TOKEN = "IGQVJ" + "Xa_9-bQ7mZ" * 4
APP_TOKEN = "109876543210987|" + "aB3dE5gH7j" * 3


def listed(source: Path, name: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads((source / name).read_text("utf-8"))
    return found


def record(source: Path, card: str, state: str = "publicado", **changes: Any) -> None:
    """The publisher writes one more line in its register."""
    entry = {
        "huella": old.sha256(source / "diario" / f"{card}.mp4"),
        "archivo": f"{card}.mp4",
        "estado": state,
        "enlace": NEW_URL if state == "publicado" else "",
    } | changes
    old.write(source, REGISTER, [*listed(source, REGISTER), entry])


def publish_queued(source: Path) -> None:
    """What the legacy system writes when the queued video goes out."""
    queue = listed(source, "diario/cola.json")
    queue[1]["enlace"] = NEW_URL
    old.write(source, "diario/cola.json", queue)
    record(source, old.QUEUED)
    card = old.card("Dos faros", url=NEW_URL, publicado="2026-03-04")
    old.write(source, f"cerebro/videos/{old.QUEUED}.json", card)


def enable(machine: Machine) -> None:
    path = machine.store / "accounts" / ACCOUNT / "account.yaml"
    document = read(path)
    document["publishing"]["enabled"] = True
    path.write_text(yaml.safe_dump(document), encoding="utf-8")


def codes(result: dict[str, Any]) -> list[str]:
    return [w["code"] for w in result["warnings"]]


# What was published after the first import.


def test_a_publication_after_the_import_is_written_down(machine: Machine, source: Path) -> None:
    run(machine, source)
    publish_queued(source)

    result = machine.ok(*base.command(source))

    entry = videos(result["data"])[old.QUEUED]
    assert result["data"]["changed"] is True
    assert (entry["outcome"], entry["publication"]) == ("source_changed", "published")
    assert entry["previous_publication"] == "queued"
    assert "PUBLICATION_CHANGED" in codes(result)
    document = read(manifest(machine, old.QUEUED))
    jsonschema.validate(document, load("video.schema.json"))
    kept = document["legacy"]
    assert (kept["publication"], kept["url"], kept["published_on"]) == (
        "published",
        NEW_URL,
        "2026-03-04",
    )
    assert document["status"] == "approved"
    event = machine.events(PROJECT)[-1]
    assert (event["type"], event["from"], event["to"], event["actor"]) == (
        "video.publication_recorded",
        "queued",
        "published",
        "migration",
    )

    again = machine.ok(*base.command(source))

    assert again["data"]["changed"] is False
    assert "PUBLICATION_CHANGED" not in codes(again)


def test_a_video_that_mcc_changed_still_learns_that_it_was_published(
    machine: Machine, source: Path
) -> None:
    video_id = videos(run(machine, source))[old.QUEUED]["video_id"]
    machine.ok(
        "video", "transition", video_id, "archived", "--project", PROJECT, "--actor", "owner"
    )
    before = read(manifest(machine, old.QUEUED))
    publish_queued(source)

    result = machine.ok(*base.command(source))

    entry = videos(result["data"])[old.QUEUED]
    assert (entry["outcome"], entry["previous_publication"]) == ("kept_changed", "queued")
    assert "PUBLICATION_CHANGED" in codes(result)
    document = read(manifest(machine, old.QUEUED))
    assert document["legacy"]["publication"] == "published"
    assert (document["status"], document["title"]) == ("archived", before["title"])
    again = run(machine, source)
    assert again["changed"] is False
    assert videos(again)[old.QUEUED]["outcome"] == "kept_changed"


@pytest.mark.parametrize("card", ["{roto", old.card("Dos", url="https://otra.example/x")])
def test_a_card_that_broke_does_not_hide_its_publication(
    machine: Machine, source: Path, card: object
) -> None:
    run(machine, source)
    publish_queued(source)
    old.write(source, f"cerebro/videos/{old.QUEUED}.json", card)

    result = machine.ok(*base.command(source))

    entry = videos(result["data"])[old.QUEUED]
    assert (entry["outcome"], entry["publication"]) == ("excluded", "published")
    assert "PUBLICATION_CHANGED" in codes(result)
    assert read(manifest(machine, old.QUEUED))["legacy"]["publication"] == "published"


def test_what_was_published_is_never_forgotten(machine: Machine, source: Path) -> None:
    run(machine, source)
    old.write(source, REGISTER, [])
    old.write(source, "diario/cola.json", [])
    old.write(source, f"cerebro/videos/{old.PUBLISHED}.json", old.card("Un faro"))

    run(machine, source)

    kept = read(manifest(machine, old.PUBLISHED))["legacy"]
    assert (kept["publication"], kept["url"]) == ("published", old.PUBLISHED_URL)


def test_a_dry_run_only_warns_of_a_publication(machine: Machine, source: Path) -> None:
    run(machine, source)
    publish_queued(source)
    before = base.tree(machine.store)

    result = machine.ok(*base.command(source, "--dry-run"))

    assert "PUBLICATION_CHANGED" in codes(result)
    assert base.tree(machine.store) == before


@pytest.mark.parametrize("state", ["publicado", "enviado"])
def test_what_went_out_is_never_approved_to_publish(
    machine: Machine, source: Path, state: str
) -> None:
    found = videos(run(machine, source))
    queued = found[old.QUEUED]["video_id"]
    enable(machine)
    assert video_approval(PROJECT, queued).allowed is True
    record(source, old.QUEUED, state)

    run(machine, source)

    for video_id in (queued, found[old.PUBLISHED]["video_id"]):
        answer = video_approval(PROJECT, video_id)
        assert (answer.allowed, answer.reason, answer.path) == (False, "already_published", None)


def test_a_publication_state_that_is_not_known_is_not_publishable(
    machine: Machine, source: Path
) -> None:
    video_id = videos(run(machine, source))[old.QUEUED]["video_id"]
    enable(machine)
    path = manifest(machine, old.QUEUED)
    document = read(path)
    del document["legacy"]["publication"]
    path.write_text(json.dumps(document), encoding="utf-8")

    assert video_approval(PROJECT, video_id).reason == "already_published"


# The account of an authorization, and the bytes that are copied.


def other_account(machine: Machine, mode: str) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok(
        "account",
        "create",
        "instagram-otra",
        "--platform",
        "instagram",
        "--handle",
        "@otra",
        "--timezone",
        "Europe/Madrid",
        "--credential-ref",
        "INSTAGRAM_OTRA",
    )
    machine.ok("project", "add-account", PROJECT, "instagram-otra")
    machine.ok(
        "project",
        "authorize",
        PROJECT,
        "instagram-otra",
        "--mode",
        mode,
        "--source",
        "mensaje inventado",
    )


def test_the_permission_of_another_account_does_not_take_this_one_away(
    machine: Machine, source: Path
) -> None:
    other_account(machine, "per_video")

    data = run(machine, source)

    assert videos(data)[old.QUEUED]["status"] == "approved"


def test_the_permission_of_another_account_does_not_cover_this_one(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    machine.ok("project", "authorize", PROJECT, ACCOUNT, "--revoke", "--source", "inventado")
    other = "instagram-otra"
    machine.ok(
        "account",
        "create",
        other,
        "--platform",
        "instagram",
        "--handle",
        "@otra",
        "--timezone",
        "Europe/Madrid",
        "--credential-ref",
        "INSTAGRAM_OTRA",
    )
    machine.ok("project", "add-account", PROJECT, other)
    machine.ok(
        "project", "authorize", PROJECT, other, "--mode", "standing", "--source", "inventado"
    )
    old.write(source, "cerebro/videos/2026-03-06-nuevo.json", old.card("Nuevo"))
    old.write(source, "diario/2026-03-06-nuevo.mp4", b"third video")
    queue = listed(source, "diario/cola.json")
    old.write(source, "diario/cola.json", [*queue, {"ficha": "2026-03-06-nuevo"}])

    data = run(machine, source)

    assert videos(data)["2026-03-06-nuevo"]["status"] == "review"


def test_a_file_that_changes_while_it_is_copied_is_not_taken(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = source / "diario" / f"{old.QUEUED}.mp4"
    content = video.read_bytes()
    real = renders._chunks

    def altered(handle: int) -> Any:
        for piece in real(handle):
            yield piece.replace(b"second", b"SECOND") if piece.startswith(b"second") else piece

    monkeypatch.setattr(renders, "_chunks", altered)

    result = machine.ok(*base.command(source))

    assert videos(result["data"])[old.QUEUED]["reason"] == "RENDER_CHANGED"
    assert not manifest(machine, old.QUEUED).exists()
    assert list((manifest(machine, old.QUEUED).parent / "renders").iterdir()) == []
    assert video.read_bytes() == content
    # A failure cannot be missed, although the others come in and the order ends well.
    assert result["data"]["failures"] == 1
    assert "IMPORT_INCOMPLETE" in codes(result)


def test_an_import_without_failures_says_none(machine: Machine, source: Path) -> None:
    result = machine.ok(*base.command(source))

    assert result["data"]["failures"] == 0
    # Only what the source leaves unsaid about its publications.
    assert [(w["code"], w["message"]) for w in result["warnings"]] == [
        ("PUBLICATION_INCOMPLETE", message)
        for message in (
            "cerebro/videos/2026-03-03-un-faro.json: missing_text, unknown_published_time.",
            "cerebro/videos/2026-03-04-dos-faros.json: expired, limit:container, missing_text.",
            "diario/reserva-faro.mp4: limit:container, missing_text.",
        )
    ]


# How a line of the register finds its card.


def bare(machine: Machine, source: Path) -> None:
    """A queued video that only the register knows as published."""
    old.write(source, "diario/cola.json", [{"ficha": old.QUEUED, "video": "diario/final.mp4"}])
    old.write(source, "diario/final.mp4", b"the final cut")


def test_a_record_is_matched_by_the_name_of_the_card(machine: Machine, source: Path) -> None:
    bare(machine, source)
    record(source, old.QUEUED, huella="0" * 64)

    data = run(machine, source)

    assert videos(data)[old.QUEUED]["publication"] == "published"
    assert data["unmatched_publications"] == []


def test_a_record_is_matched_by_the_bytes_of_the_video(machine: Machine, source: Path) -> None:
    bare(machine, source)
    print_ = old.sha256(source / "diario" / "final.mp4")
    record(source, old.QUEUED, archivo="otro-nombre.mp4", huella=print_)

    data = run(machine, source)

    entry = videos(data)[old.QUEUED]
    assert (entry["publication"], entry["mp4"]["path"]) == ("published", "diario/final.mp4")
    assert read(manifest(machine, old.QUEUED))["legacy"]["url"] == NEW_URL
    assert data["unmatched_publications"] == []


def test_a_record_without_a_card_is_reported_without_secrets(
    machine: Machine, source: Path
) -> None:
    record(source, old.QUEUED, archivo="suelto.mp4", huella="1" * 64)
    record(source, old.QUEUED, archivo=f"{IG_TOKEN}.mp4", huella="2" * 64, enlace=APP_TOKEN)

    result = machine.ok(*base.command(source))

    assert result["data"]["unmatched_publications"] == [
        {"source": f"{REGISTER}#1", "state": "publicado", "file": "suelto.mp4", "url": NEW_URL},
        {"source": f"{REGISTER}#2", "state": "publicado", "file": None, "url": None},
    ]
    assert codes(result).count("UNMATCHED_PUBLICATION") == 2
    assert IG_TOKEN not in json.dumps(result) and APP_TOKEN not in json.dumps(result)


# Lost history, absurd numbers and secrets.


@pytest.mark.parametrize("lost", ["authorization.granted", "budget.approved"])
def test_a_lost_event_of_a_permission_is_warned(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch, lost: str
) -> None:
    real = FileEventLog.append

    def append(self: FileEventLog, event: Any) -> None:
        if event.type == lost:
            raise OSError("disk")
        real(self, event)

    monkeypatch.setattr(FileEventLog, "append", append)

    result = machine.ok(*base.command(source))

    assert "EVENT_NOT_RECORDED" in codes(result)


@pytest.mark.parametrize("duration", ["1" + "0" * 400, "1e400", "NaN", "100000000"])
def test_an_absurd_number_only_breaks_its_card(
    machine: Machine, source: Path, duration: str
) -> None:
    card = json.dumps(old.card("T", duracion_s=0)).replace(
        '"duracion_s": 0', f'"duracion_s": {duration}'
    )
    old.write(source, "cerebro/videos/2026-03-07-mala.json", card)

    data = run(machine, source)

    entry = videos(data)["2026-03-07-mala"]
    assert (entry["reason"], entry["field"]) == ("invalid_field", "duracion_s")
    assert videos(data)[old.QUEUED]["outcome"] == "imported"


def test_an_absurd_cap_is_not_taken(machine: Machine, source: Path) -> None:
    routine = old.ROUTINE.replace("1.000 créditos", "1" + "0" * 400 + " créditos")
    old.write(source, "diario/RUTINA.md", routine)

    assert run(machine, source)["budgets"] == []


@pytest.mark.parametrize(
    "value",
    [IG_TOKEN, "IGAA" + "b_c-d" * 8, APP_TOKEN, "12345|" + "abcDEF123_" * 2],
)
def test_more_shapes_of_credential(value: str) -> None:
    assert looks_secret(value)


@pytest.mark.parametrize(
    "value",
    ["iglesias-que-no-se-ven-desde-la-calle", "Un faro | 3 datos", "Ignorancia_y_otros_cuentos"],
)
def test_more_that_is_not(value: str) -> None:
    assert not looks_secret(value)


@pytest.mark.parametrize("field", ["gancho", "formato", "nicho"])
def test_an_optional_field_like_a_credential_is_dropped_by_name(
    machine: Machine, source: Path, field: str
) -> None:
    old.write(source, "cerebro/videos/2026-03-07-mala.json", old.card("T", **{field: IG_TOKEN}))

    result = machine.ok(*base.command(source))

    entry = videos(result["data"])["2026-03-07-mala"]
    assert (entry["outcome"], entry["dropped_fields"]) == ("imported", [field])
    assert "FIELD_DROPPED" in codes(result)
    assert IG_TOKEN not in json.dumps(result) and IG_TOKEN not in everything(machine.store)


def test_an_excluded_topic_like_a_credential_is_named(machine: Machine, source: Path) -> None:
    old.write(source, "diario/RUTINA.md", old.ROUTINE.replace("finanzas", IG_TOKEN))

    result = machine.ok(*base.command(source))

    assert result["data"]["dropped_fields"] == ["excluded_topics"]
    assert "FIELD_DROPPED" in codes(result)
    assert IG_TOKEN not in json.dumps(result) and IG_TOKEN not in everything(machine.store)


@pytest.mark.parametrize("token", [IG_TOKEN, APP_TOKEN])
def test_a_folder_named_like_a_credential_does_not_leak(
    machine: Machine, source: Path, token: str
) -> None:
    old.write(source, f"diario/{token}/final.mp4", b"the final cut")
    queue = [{"ficha": old.MISSING, "video": f"diario/{token}/final.mp4"}]
    old.write(source, "diario/cola.json", queue)

    result = machine.ok(*base.command(source))

    entry = videos(result["data"])[old.MISSING]
    assert (entry["mp4"], entry["dropped_fields"]) == (None, ["video"])
    assert token not in json.dumps(result)
    assert token not in everything(machine.store) and token not in everything(machine.state)


def test_a_link_into_a_folder_named_like_a_credential_does_not_leak(
    machine: Machine, source: Path
) -> None:
    target = old.write(source, f"diario/{IG_TOKEN}/final.mp4", b"the final cut")
    (source / "diario" / f"{old.MISSING}.mp4").symlink_to(target)

    result = machine.ok(*base.command(source))

    assert videos(result["data"])[old.MISSING]["dropped_fields"] == ["video"]
    assert IG_TOKEN not in json.dumps(result) and IG_TOKEN not in everything(machine.store)
