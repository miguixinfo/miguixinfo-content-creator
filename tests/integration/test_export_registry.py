"""`mcc migrate export-registry`: the way back to the old system (story 5.10, part a).

E05-REQ-01.13 and 01.14, INV-7 and 7.6. The source is synthetic.
"""

import json
import os
import re
import shutil
import socket
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.integration import test_migrate_queue as queue
from tests.support import legacy as old

Machine = queue.Machine
machine = queue.machine
media, source, clock = queue.media, queue.source, queue.clock
PROJECT, ACCOUNT = queue.PROJECT, queue.ACCOUNT
FIRST, SECOND, WINTER = queue.FIRST, queue.SECOND, queue.WINTER
SUMMER, RESERVE = queue.SUMMER, queue.RESERVE
LINK = "https://www.instagram.com/reel/{}/"


@pytest.fixture(autouse=True)
def surroundings(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("la exportación ha usado la red")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("MCC_HOST_ROLE", "cloud")


@pytest.fixture
def imported(machine: Machine, source: Path) -> Machine:
    queue.run(machine, source)
    return machine


@pytest.fixture
def target(tmp_path: Path) -> Path:
    folder = tmp_path / "salida"
    folder.mkdir()
    return folder / "publicados-instagram.json"


def order(source: Path, target: Path | str, **changes: str) -> tuple[str, ...]:
    values = {"from": str(source), "project": PROJECT, "account": ACCOUNT, "to": str(target)}
    values |= changes
    return ("migrate", "export-registry", *(x for k, v in values.items() for x in (f"--{k}", v)))


def export(m: Machine, source: Path, target: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    document = m.ok(*order(source, target))
    lines: list[dict[str, Any]] = json.loads(target.read_text("utf-8"))
    assert all("huella" in line for line in lines)
    assert document["data"]["lines"] == len(lines)
    return document, lines


def refused(m: Machine, code: str, reason: str | None, *args: str) -> None:
    exit_code, document = m.run(*args)
    assert document["error"]["code"] == code, document
    assert exit_code == 3
    assert reason is None or document["error"]["details"]["reason"] == reason


def attempt(
    outcome: str, handle: str | None, committed: str | None, started: str
) -> dict[str, Any]:
    return {
        "attempt_id": f"att-{handle}",
        "host_id": "nube",
        "started_at": started,
        "remote_handle": handle,
        "commit_started_at": committed,
        "outcome": outcome,
        "error": None,
    }


def edit(m: Machine, stem: str, **more: Any) -> None:
    """What `mcc` would have written: the change is checked as a valid publication."""
    document = queue.publication(m, stem)
    document.pop("legacy_digest", None)
    queue.path(m, stem).write_text(json.dumps(document | more), "utf-8")
    queue.publication(m, stem)


def sent(m: Machine, stem: str, number: str, status: str = "published") -> None:
    at = "2026-03-04T13:12:07.512+01:00"
    edit(
        m,
        stem,
        status=status,
        scheduled_at="2026-03-04T13:10:00+01:00",
        post_id=number,
        url=LINK.format(f"{number}abcde"),
        published_at=at,
        attempts=[attempt("published", f"9{number}", at, at)],
    )


def doubtful(m: Machine, stem: str) -> None:
    at = "2026-03-30T13:12:00+02:00"
    edit(m, stem, status="publishing", attempts=[attempt("unknown", "777", at, at)])


def facts(m: Machine) -> dict[str, tuple[str, str | None, str | None]]:
    found = {}
    for stem in (FIRST, SECOND, WINTER, SUMMER, RESERVE):
        document = queue.publication(m, stem)
        found[stem] = (document["status"], document["sha256"], document["url"])
    return found


def test_what_mcc_sent_comes_back_the_same_in_an_empty_store(
    imported: Machine, source: Path, target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent(imported, WINTER, "503")
    doubtful(imported, SUMMER)
    sent(imported, RESERVE, "504")
    before, held = queue.stats(source), facts(imported)

    document, lines = export(imported, source, target)

    assert queue.stats(source) == before
    assert document["data"]["changed"] is True
    assert (document["data"]["kept"], len(document["data"]["added"])) == (2, 3)
    # Those of the old register stay as they were, and in their place.
    assert lines[:2] == json.loads((source / queue.REGISTER).read_text("utf-8"))
    by_file = {line["archivo"]: line for line in lines}
    assert by_file[f"{WINTER}.mp4"] == {
        "huella": old.sha256(source / "diario" / f"{WINTER}.mp4"),
        "archivo": f"{WINTER}.mp4",
        "contenedor": "9503",
        "estado": "publicado",
        "fecha": "2026-03-04T12:12:07Z",
        "id": "503",
        "enlace": LINK.format("503abcde"),
    }
    assert by_file[f"{SUMMER}.mp4"] == {
        "huella": old.sha256(source / "diario" / f"{SUMMER}.mp4"),
        "archivo": f"{SUMMER}.mp4",
        "contenedor": "777",
        "estado": "enviado",
        "fecha": "2026-03-30T11:12:00Z",
    }
    assert by_file[f"{RESERVE}.mp4"]["estado"] == "publicado"

    # The way back: the old folder takes the register, and another store reads it.
    again = tmp_path / "vuelta"
    shutil.copytree(source, again)
    shutil.copyfile(target, again / queue.REGISTER)
    (tmp_path / "vacio").mkdir()
    monkeypatch.setenv("MCC_CONTENT_ROOT", str(tmp_path / "vacio"))
    empty = replace(imported, store=tmp_path / "vacio")
    data = queue.run(empty, again)

    assert data["without_publication"] == []
    assert facts(empty) == held


def test_what_has_not_gone_out_is_not_in_it(imported: Machine, source: Path, target: Path) -> None:
    at = "2026-03-04T13:12:00+01:00"
    # It stopped before the order to publish, long ago: the network has nothing.
    edit(imported, WINTER, status="publishing", attempts=[attempt("pending", "9", None, at)])
    edit(
        imported,
        SUMMER,
        status="failed",
        attempts=[attempt("rejected", "9", at, at)],
    )

    document, lines = export(imported, source, target)

    assert (len(lines), document["data"]["added"]) == (2, [])
    assert "warnings" not in document or document["warnings"] == []


def test_a_send_under_way_counts_as_doubtful(imported: Machine, source: Path, target: Path) -> None:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    edit(imported, WINTER, status="publishing", attempts=[attempt("pending", "9", None, now)])

    _, lines = export(imported, source, target)

    assert (lines[-1]["archivo"], lines[-1]["estado"]) == (f"{WINTER}.mp4", "enviado")


def test_a_measured_one_is_still_published(imported: Machine, source: Path, target: Path) -> None:
    sent(imported, WINTER, "503", status="measured")

    _, lines = export(imported, source, target)

    assert (len(lines), lines[-1]["estado"]) == (3, "publicado")


def test_every_line_of_the_old_register_stays_also_what_mcc_does_not_know(
    imported: Machine, source: Path, target: Path
) -> None:
    unknown = {"huella": "e" * 64, "archivo": ["raro"], "estado": "enviado", "otro": "ñ"}
    blank = {"archivo": "sin-huella.mp4", "estado": "publicado"}
    queue.change(source, queue.REGISTER, lambda r: [*r, unknown, blank])

    document, lines = export(imported, source, target)

    # Without `huella` the old publisher would stop at that line.
    assert lines[2:] == [unknown, {"huella": None, **blank}]
    assert document["data"]["added"] == []
    assert "ñ" in target.read_text("utf-8")


def test_a_doubt_that_mcc_cleared_is_written_as_published(
    imported: Machine, source: Path, target: Path
) -> None:
    queue.change(source, queue.REGISTER, lambda r: r[0].update(estado="enviado") and None)

    _, lines = export(imported, source, target)

    assert [line["estado"] for line in lines if line["archivo"] == f"{FIRST}.mp4"] == [
        "enviado",
        "publicado",
    ]


def test_without_the_old_register_it_writes_all_that_mcc_knows(
    imported: Machine, source: Path, target: Path
) -> None:
    (source / queue.REGISTER).unlink()

    document, lines = export(imported, source, target)

    assert document["data"]["kept"] == 0
    assert {line["id"] for line in lines} == {"501", "502"}
    assert document["data"]["missing"] == [queue.REGISTER]
    assert [w["code"] for w in document["warnings"]] == ["LEGACY_REGISTER_MISSING"]


@pytest.mark.parametrize("role", ["local", None])
def test_a_machine_that_does_not_send_is_told_that_some_may_be_missing(
    imported: Machine, source: Path, target: Path, monkeypatch: pytest.MonkeyPatch, role: str | None
) -> None:
    if role is None:
        monkeypatch.delenv("MCC_HOST_ROLE")
    else:
        monkeypatch.setenv("MCC_HOST_ROLE", role)

    document, _ = export(imported, source, target)

    assert [w["code"] for w in document["warnings"]] == ["NOT_THE_RUNNER"]


@pytest.mark.parametrize("stem", [WINTER, RESERVE])
def test_the_old_file_of_a_video_that_mcc_rendered_again_is_stopped_too(
    imported: Machine, source: Path, target: Path, tmp_path: Path, stem: str
) -> None:
    sent(imported, stem, "503")
    edit(imported, stem, sha256="d" * 64)

    _, lines = export(imported, source, target)

    other, new = lines[2:]
    assert (new["huella"], new["estado"]) == ("d" * 64, "publicado")
    assert other == {
        "huella": old.sha256(source / "diario" / f"{stem}.mp4"),
        "archivo": f"{stem}.mp4",
        "estado": "enviado",
        "fecha": new["fecha"],
        "enlace": new["enlace"],
    }


def test_the_old_file_is_that_of_the_queue(imported: Machine, source: Path, target: Path) -> None:
    sent(imported, WINTER, "503")
    old.write(source, "diario/otro.mp4", b"otro montaje")
    queue.change(source, queue.QUEUE, lambda q: q[2].update(video="diario/otro.mp4"))

    _, lines = export(imported, source, target)

    assert [x["archivo"] for x in lines[2:]] == ["otro.mp4", f"{WINTER}.mp4"]
    assert lines[2]["huella"] == old.sha256(source / "diario" / "otro.mp4")


def test_an_old_file_that_cannot_be_read_stops_it(
    imported: Machine, source: Path, target: Path, tmp_path: Path
) -> None:
    sent(imported, WINTER, "503")
    video = source / "diario" / f"{WINTER}.mp4"
    video.unlink()
    video.symlink_to(tmp_path)

    refused(imported, "LEGACY_SOURCE_INVALID", "outside_source", *order(source, target))

    assert not target.exists()
    # Once its line of the queue has the link, nothing would send it.
    queue.change(source, queue.QUEUE, lambda q: q[2].update(enlace=LINK.format("503abcde")))
    assert len(export(imported, source, target)[1]) == 3


def test_only_what_is_of_the_account_is_added(
    imported: Machine, source: Path, target: Path
) -> None:
    sent(imported, WINTER, "503")
    path = queue.path(imported, WINTER)
    document = queue.publication(imported, WINTER)
    other = document | {"account_id": "instagram-otra", "post_id": "600", "sha256": "a" * 64}
    (path.parent / "instagram-otra.json").write_text(json.dumps(other), "utf-8")
    # A copy that a conflict of the cloud left is of the account by what it says, and this file
    # by its name.
    copy = document | {"post_id": "601", "sha256": "b" * 64}
    (path.parent / f"{ACCOUNT}.conflict1.json").write_text(json.dumps(copy), "utf-8")
    renamed = document | {"account_id": "instagram-otra", "post_id": "602", "sha256": "c" * 64}
    path.write_text(json.dumps(renamed), "utf-8")
    # Another project that publishes on the same account.
    shutil.copytree(path.parents[1], imported.store / "projects/otro/videos/20260304-nuevo")
    there = imported.store / "projects/otro/videos/20260304-nuevo/publications"
    for file in there.iterdir():
        file.unlink()
    more = document | {"post_id": "603", "sha256": "f" * 64}
    (there / f"{ACCOUNT}.json").write_text(json.dumps(more), "utf-8")

    _, lines = export(imported, source, target)

    assert {x["id"] for x in lines[2:] if "id" in x} == {"601", "602", "603"}


def test_what_another_account_sent_does_not_hide_it(
    imported: Machine, source: Path, target: Path
) -> None:
    sent(imported, WINTER, "503")
    line = queue.record(source, WINTER, "700", cuenta="otra")
    queue.change(source, queue.REGISTER, lambda r: [*r, line])
    queue.change(source, queue.QUEUE, lambda q: [*q, q[2] | {"cuenta": "otra"}])

    document, lines = export(imported, source, target)

    assert [x.get("id") for x in lines[2:]] == ["700", "503"]
    assert len(document["data"]["queue_pending"]) == 1


def test_the_last_attempt_that_counts_is_the_one_that_was_not_rejected(
    imported: Machine, source: Path, target: Path
) -> None:
    doubtful(imported, SUMMER)
    [first] = queue.publication(imported, SUMMER)["attempts"]
    late = "2026-03-30T14:00:00+02:00"
    edit(imported, SUMMER, attempts=[first, attempt("rejected", "778", None, late)])

    _, lines = export(imported, source, target)

    assert (lines[-1]["contenedor"], lines[-1]["fecha"]) == ("777", "2026-03-30T11:12:00Z")


def test_one_without_its_file_is_told_and_keeps_its_day(
    machine: Machine, source: Path, target: Path
) -> None:
    (source / "diario" / f"{FIRST}.mp4").unlink()
    queue.change(source, queue.REGISTER, lambda r: r[1:])
    queue.run(machine, source)

    document, lines = export(machine, source, target)

    [line] = [x for x in lines if x["archivo"] == f"{FIRST}.mp4"]
    assert (line["huella"], line["enlace"]) == (None, queue.URLS[FIRST])
    assert line["fecha"] == "2026-03-01"
    assert [x["file"] for x in document["data"]["without_fingerprint"]] == [f"{FIRST}.mp4"]
    assert [w["code"] for w in document["warnings"]] == ["EXPORT_WITHOUT_FINGERPRINT"]
    # Once it is the register of the old folder, it is not added again.
    shutil.copyfile(target, source / queue.REGISTER)
    target.unlink()
    assert export(machine, source, target)[0]["data"]["added"] == []


def test_what_the_old_queue_would_try_again_is_told(
    imported: Machine, source: Path, target: Path
) -> None:
    sent(imported, WINTER, "503")

    document, _ = export(imported, source, target)

    assert document["data"]["queue_pending"] == [
        {"card": WINTER, "scheduled": f"{WINTER[:10]}T13:10"}
    ]
    assert [w["code"] for w in document["warnings"]] == ["LEGACY_QUEUE_PENDING"]


def test_what_only_the_old_register_knows_is_looked_for_in_the_queue_too(
    imported: Machine, source: Path, target: Path
) -> None:
    gone = {"huella": "e" * 64, "archivo": "montaje.mp4", "estado": "publicado"}
    queue.change(source, queue.REGISTER, lambda r: [*r, gone])
    queue.change(
        source, queue.QUEUE, lambda q: [*q, queue.line("2026-03-05-x", video="diario/montaje.mp4")]
    )

    document, _ = export(imported, source, target)

    assert [x["card"] for x in document["data"]["queue_pending"]] == ["2026-03-05-x"]


def test_an_account_that_is_still_on_is_told(imported: Machine, source: Path, target: Path) -> None:
    path = imported.store / "accounts" / ACCOUNT / "account.yaml"
    text, changes = re.subn(r"enabled: false", "enabled: true", path.read_text("utf-8"))
    assert changes == 1
    path.write_text(text, "utf-8")

    document, _ = export(imported, source, target)

    assert [w["code"] for w in document["warnings"]] == ["ACCOUNT_STILL_ENABLED"]


@pytest.mark.parametrize(
    "case", ["direct", "dots", "linked_folder", "linked_file", "linked_source", "register", "store"]
)
def test_it_never_writes_in_the_old_folder_or_the_store(
    imported: Machine, source: Path, tmp_path: Path, case: str
) -> None:
    given, target = source, source / "nuevo.json"
    link = tmp_path / "enlace"
    if case == "dots":
        target = tmp_path / "salida" / ".." / source.name / "diario" / "nuevo.json"
        (tmp_path / "salida").mkdir()
    elif case == "linked_folder":
        link.symlink_to(source / "publicacion")
        target = link / "nuevo.json"
    elif case == "linked_file":
        link.symlink_to(source / "nuevo.json")
        target = link
    elif case == "linked_source":
        link.symlink_to(source)
        given = link
    elif case == "register":
        target = source / queue.REGISTER
    elif case == "store":
        target = imported.store / "nuevo.json"
    before, held = queue.stats(source), queue.stats(imported.store)

    refused(imported, "OUTPUT_PATH_INVALID", "inside_source", *order(given, target))

    assert queue.stats(source) == before
    assert queue.stats(imported.store) == held


def test_it_never_replaces_another_file(imported: Machine, source: Path, target: Path) -> None:
    export(imported, source, target)
    assert imported.ok(*order(source, target))["data"]["changed"] is False
    sent(imported, WINTER, "503")
    held = target.read_bytes()

    refused(imported, "OUTPUT_PATH_INVALID", "exists", *order(source, target))

    assert target.read_bytes() == held
    missing = target.parent / "no-existe" / "x.json"
    refused(imported, "OUTPUT_PATH_INVALID", "no_folder", *order(source, missing))
    refused(imported, "OUTPUT_PATH_INVALID", "not_a_file", *order(source, target.parent))
    os.mkfifo(target.parent / "tubo")
    refused(imported, "OUTPUT_PATH_INVALID", "exists", *order(source, target.parent / "tubo"))


def test_it_writes_nothing_if_something_cannot_be_read(
    imported: Machine, source: Path, target: Path
) -> None:
    register = (source / queue.REGISTER).read_text("utf-8")
    for broken, reason in (("{", "invalid_json"), ('["x"]', "invalid_record")):
        (source / queue.REGISTER).write_text(broken, "utf-8")
        refused(imported, "LEGACY_SOURCE_INVALID", reason, *order(source, target))
    (source / queue.REGISTER).write_text('[{"archivo": "\\ud800"}]', "utf-8")
    refused(imported, "LEGACY_SOURCE_INVALID", "not_utf8", *order(source, target))
    (source / queue.REGISTER).write_text(register, "utf-8")
    refused(imported, "LEGACY_SOURCE_INVALID", None, *order(source, target, project="otro"))
    queue.path(imported, WINTER).write_text("{", "utf-8")
    refused(imported, "MANIFEST_INVALID", None, *order(source, target))
    assert not target.exists()
