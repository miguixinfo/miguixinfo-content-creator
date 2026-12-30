"""`mcc migrate shadow-run`: the rehearsal next to the old system (story 5.8, part a)."""

import json
import shutil
import socket
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.migration import wiring
from mcc.migration.application.import_legacy import ImportLegacy
from mcc.publishing import wiring as publishing
from mcc.publishing.api import ShadowDecision, shadow_decision
from mcc.shared.api import CommandResult
from mcc.studio import wiring as studio
from mcc.workspace import wiring as workspace
from tests.integration import test_migrate_queue as queue
from tests.support.contracts import load

Machine = queue.Machine
machine = queue.machine
media, source, clock = queue.media, queue.source, queue.clock
PROJECT, ACCOUNT, WINTER = queue.PROJECT, queue.ACCOUNT, queue.WINTER
# The routine publishes at 13:10 in Madrid; `clock` begins the day before.
INVIERNO = "https://www.instagram.com/reel/INVIERNOcc/"
BEFORE = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def surroundings(clock: list[datetime], monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("el ensayo ha usado la red")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(publishing, "_publisher", refuse)
    clock[0] = BEFORE
    # What the import writes in the history carries the same clock.
    monkeypatch.setattr(workspace, "_now", lambda: clock[0].isoformat(timespec="seconds"))


def order(source: Path, at: str = "13:12", **changes: str) -> tuple[str, ...]:
    values = {"from": str(source), "project": PROJECT, "account": ACCOUNT, "at": at} | changes
    return ("migrate", "shadow-run", *(x for k, v in values.items() for x in (f"--{k}", v)))


def book(m: Machine) -> list[dict[str, Any]]:
    found = []
    for file in sorted((m.folder(PROJECT) / "shadow").glob("*.jsonl")):
        assert file.name == "202603-nube.jsonl"
        for line in file.read_text("utf-8").splitlines():
            found.append(json.loads(line))
            jsonschema.validate(found[-1], load("shadow-entry.schema.json"))
    return found


@pytest.fixture
def imported(machine: Machine, source: Path) -> Machine:
    queue.run(machine, source)
    return machine


def refused(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    result, document = m.run(*args)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    return document


@pytest.mark.parametrize(("at", "publishes"), [("13:08", False), ("13:10", True), ("13:12", True)])
def test_it_decides_as_if_it_were_the_time_of_the_routine(
    imported: Machine, source: Path, at: str, publishes: bool
) -> None:
    before = queue.stats(source)
    held = queue.path(imported, WINTER).read_bytes()

    document = imported.ok(*order(source, at))

    decision = document["data"]["decision"]
    assert (decision["publishes"], decision["at"][11:16]) == (publishes, at), decision[
        "impediments"
    ]
    assert (decision["day"], decision["late"], decision["imported"]) == ("2026-03-04", False, True)
    if publishes:
        found = decision["publication"]
        assert (found["kind"], found["caption"]) == ("queue", f"Texto de {WINTER} #uno")
        assert found["scheduled_at"] == "2026-03-04T13:10:00+01:00"
        assert found["publication_id"] == queue.publication(imported, WINTER)["publication_id"]
        assert decision["ignored"] == ["quality_not_passed"]
    else:
        assert decision["publication"] is None
    assert book(imported) == [decision]
    # The old folder and the publication stay as they were (E05-REQ-02.4, INV-7.9).
    assert queue.stats(source) == before
    assert queue.path(imported, WINTER).read_bytes() == held


def test_it_brings_what_the_old_system_did_since(imported: Machine, source: Path) -> None:
    queue.change(
        source,
        queue.QUEUE,
        lambda q: q[2].update(enlace=INVIERNO),
    )
    queue.change(source, queue.REGISTER, lambda r: [*r, queue.record(source, WINTER, "503")])

    decision = imported.ok(*order(source))["data"]["decision"]

    assert (decision["publishes"], decision["publication"]) == (False, None)
    assert queue.publication(imported, WINTER)["status"] == "published"


def test_every_run_adds_a_line(imported: Machine, source: Path) -> None:
    imported.ok(*order(source, "13:08"))
    before = (imported.folder(PROJECT) / "shadow" / "202603-nube.jsonl").read_bytes()
    imported.ok(*order(source, "13:12"))

    assert [x["publishes"] for x in book(imported)] == [False, True]
    after = (imported.folder(PROJECT) / "shadow" / "202603-nube.jsonl").read_bytes()
    assert after.startswith(before)


def test_an_account_that_is_on_is_not_rehearsed(imported: Machine, source: Path) -> None:
    path = imported.store / "accounts" / ACCOUNT / "account.yaml"
    path.write_text(path.read_text().replace("enabled: false", "enabled: true"))
    before = queue.tree(imported.store)

    refused(imported, 5, "ACCOUNT_ENABLED", *order(source))

    assert queue.tree(imported.store) == before


def test_what_is_paused_says_that_nothing_would_go_out(imported: Machine, source: Path) -> None:
    (imported.store / "PAUSE").touch()

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    assert "store_paused" in [i["code"] for i in decision["impediments"]]


def test_a_paused_project_says_that_nothing_would_go_out(imported: Machine, source: Path) -> None:
    imported.ok("project", "pause", PROJECT)

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    assert "project_paused" in [i["code"] for i in decision["impediments"]]


def test_a_revoked_authorization_is_not_left_aside(imported: Machine, source: Path) -> None:
    imported.ok("project", "authorize", PROJECT, ACCOUNT, "--revoke", "--source", "mensaje-9")

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    assert decision["publication"] is None
    held = queue.publication(imported, WINTER)
    assert held["status"] == "draft"
    lacking = {x["publication_id"]: x["reasons"] for x in decision["left_out"]}
    assert "not_authorized" in lacking[held["publication_id"]]


def test_a_day_that_cannot_be_imported_is_written_as_incomplete(
    imported: Machine, source: Path
) -> None:
    (source / "diario" / "cola.json").write_text("{")

    document = refused(imported, 3, "LEGACY_SOURCE_INVALID", *order(source))

    [line] = book(imported)
    assert (line["imported"], line["problem"]) == (False, "LEGACY_SOURCE_INVALID")
    assert (line["publishes"], document["data"]["decision"]) == (False, line)


def test_a_rehearsal_after_its_time_is_told(
    imported: Machine, source: Path, clock: list[datetime]
) -> None:
    clock[0] = datetime(2026, 3, 4, 12, 13, tzinfo=UTC)

    document = imported.ok(*order(source))

    assert document["data"]["decision"]["late"] is True
    assert "SHADOW_LATE" in [w["code"] for w in document["warnings"]]


@pytest.mark.parametrize("at", ["25:00", "9:39", "2026-03-04T13:10+01:00", ""])
def test_a_time_that_is_not_one_is_refused(imported: Machine, source: Path, at: str) -> None:
    before = queue.tree(imported.store)

    refused(imported, 2, "USAGE_ERROR", *order(source, at))

    assert queue.tree(imported.store) == before


@pytest.mark.parametrize("what", ["project", "account"])
def test_the_folder_of_another_one_changes_nothing(
    imported: Machine, source: Path, what: str
) -> None:
    imported.ok("project", "create", "otro", "--kind", "generated")
    content = (imported.store / "accounts" / ACCOUNT / "account.yaml").read_text()
    other = imported.store / "accounts" / "otra" / "account.yaml"
    other.parent.mkdir()
    other.write_text(content.replace(f"account_id: {ACCOUNT}", "account_id: otra"))
    before = queue.tree(imported.store)

    changes = {"project": {"project": "otro"}, "account": {"account": "otra"}}[what]
    refused(imported, 3, "LEGACY_SOURCE_INVALID", *order(source, **changes))

    assert queue.tree(imported.store) == before


def test_only_its_project_changes(imported: Machine, source: Path) -> None:
    imported.ok("project", "create", "otro", "--kind", "generated")
    before = queue.tree(imported.store / "projects" / "otro")

    imported.ok(*order(source))

    assert queue.tree(imported.store / "projects" / "otro") == before


def test_the_source_may_be_read_only(imported: Machine, source: Path, tmp_path: Path) -> None:
    copy = tmp_path / "solo-lectura"
    shutil.copytree(source, copy)
    for path in [copy, *copy.rglob("*")]:
        path.chmod(0o555 if path.is_dir() else 0o444)
    before = queue.stats(copy)

    assert imported.ok(*order(copy))["data"]["decision"]["publishes"] is True

    assert queue.stats(copy) == before


def settings(m: Machine, **changes: Any) -> None:
    path = m.store / "accounts" / ACCOUNT / "account.yaml"
    document = yaml.safe_load(path.read_text())
    document["publishing"] |= changes
    path.write_text(yaml.safe_dump(document, allow_unicode=True))


def as_the_queue(m: Machine, patch: pytest.MonkeyPatch, clock: list[datetime], at: str) -> Any:
    """What `queue tick` says with the account on, here, at that time and with the quality
    given for good: (what would go out, its codes)."""
    hour, minute = (int(x) for x in at.split(":"))
    clock[0] = datetime(2026, 3, 4, hour - 1, minute, tzinfo=UTC)
    patch.setattr(publishing, "_now", lambda: clock[0])
    patch.setattr(studio, "render_control", lambda folder, render: True)
    settings(m, enabled=True)
    patch.setenv("MCC_HOST_ROLE", "cloud")
    real = workspace.send_permission
    patch.setattr(
        publishing,
        "send_permission",
        lambda p, v, a, control, attempt_id: real(p, v, a, control, lambda: clock[0], attempt_id),
    )
    m.env["MCC_HOST_ROLE"] = "cloud"
    plan = m.ok("queue", "tick", "--account", ACCOUNT)["data"]["plan"]
    settings(m, enabled=False)
    del m.env["MCC_HOST_ROLE"]
    if plan["publication"] is not None:
        codes = [i["code"] for i in plan["impediments"]] + [v["rule"] for v in plan["violations"]]
        return plan["publication"]["video_id"] if plan["ready"] else None, codes
    reserve = plan["reserve"] or {"video_id": None, "not_ready": []}
    lacking = [code for x in reserve["not_ready"] for code in x["impediments"]]
    return reserve["video_id"], lacking


@pytest.fixture
def empty_day(imported: Machine, source: Path) -> Machine:
    """Nothing waits for today, and the time of the reserve has come."""
    queue.change(source, queue.QUEUE, lambda q: q.pop(2) and None)
    settings(imported, reserve_after="13:00")
    return imported


@pytest.mark.parametrize("role", [None, "local", "cloud"])
def test_an_empty_day_takes_the_reserve_wherever_it_runs(
    empty_day: Machine,
    source: Path,
    clock: list[datetime],
    monkeypatch: pytest.MonkeyPatch,
    role: str | None,
) -> None:
    if role is not None:
        empty_day.env["MCC_HOST_ROLE"] = role

    decision = empty_day.ok(*order(source))["data"]["decision"]

    faro = queue.video_id(empty_day, queue.RESERVE)
    assert decision["publishes"] is True
    assert (decision["publication"]["kind"], decision["publication"]["video_id"]) == (
        "reserve",
        faro,
    )
    assert as_the_queue(empty_day, monkeypatch, clock, "13:12") == (faro, [])


def test_a_reserve_that_waits_for_another_day_does_not_go_out(
    empty_day: Machine, source: Path, clock: list[datetime], monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_day.ok(*order(source, "12:00"))
    path = queue.path(empty_day, queue.RESERVE)
    held = json.loads(path.read_text())
    held |= {"status": "scheduled", "scheduled_at": "2026-03-05T13:10:00+01:00"}
    path.write_text(json.dumps(held))

    decision = empty_day.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    assert [i["code"] for i in decision["impediments"]] == ["already_scheduled"]
    assert as_the_queue(empty_day, monkeypatch, clock, "13:12") == (None, ["already_scheduled"])


def test_an_approval_of_a_replaced_authorization_stops_it(
    imported: Machine, source: Path, clock: list[datetime], monkeypatch: pytest.MonkeyPatch
) -> None:
    grant = ("project", "authorize", PROJECT, ACCOUNT, "--mode", "standing", "--source")
    imported.ok(*grant, "mensaje-9")

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    codes = [i["code"] for i in decision["impediments"]]
    assert "no_standing_authorization" in codes
    assert as_the_queue(imported, monkeypatch, clock, "13:12") == (None, codes)


def test_a_full_day_says_why_nothing_goes_out(imported: Machine, source: Path) -> None:
    queue.change(source, queue.QUEUE, lambda q: q[2].update(enlace=INVIERNO))
    queue.change(source, queue.REGISTER, lambda r: [*r, queue.record(source, WINTER, "503")])

    decision = imported.ok(*order(source, "13:30"))["data"]["decision"]

    assert decision["publication"] is None
    assert [i["code"] for i in decision["impediments"]] == ["daily_limit_reached"]


def test_a_broken_limit_of_the_network_stops_it(
    imported: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = queue.path(imported, WINTER)
    held = json.loads(path.read_text())
    path.write_text(json.dumps(held | {"caption": "a" * 2300}))

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["publishes"] is False
    assert "caption_length" in [i["code"] for i in decision["impediments"]]


def test_a_broken_entry_of_the_old_queue_is_in_the_line(imported: Machine, source: Path) -> None:
    queue.change(source, queue.QUEUE, lambda q: [*q[:2], "roto", q[3]])

    imported.ok(*order(source))

    [line] = book(imported)
    assert "diario/cola.json#2" in [x["source"] for x in line["left_out"]]


def test_an_import_with_failures_is_not_whole(
    imported: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = ImportLegacy.run

    def failing(*args: Any) -> CommandResult:
        found = run(*args)
        return replace(found, data={**found.data, "failures": 1})

    monkeypatch.setattr(ImportLegacy, "run", failing)

    decision = imported.ok(*order(source))["data"]["decision"]

    assert (decision["imported"], decision["problem"]) == (False, "IMPORT_INCOMPLETE")


def test_switching_the_account_on_halfway_stops_the_rehearsal(
    imported: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = ImportLegacy.run

    def switched(*args: Any) -> CommandResult:
        found = run(*args)
        settings(imported, enabled=True)
        return found

    monkeypatch.setattr(ImportLegacy, "run", switched)

    refused(imported, 5, "ACCOUNT_ENABLED", *order(source))

    assert book(imported) == []


def test_an_import_that_ends_after_the_time_is_late(
    imported: Machine, source: Path, clock: list[datetime], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = ImportLegacy.run

    def slow(*args: Any) -> CommandResult:
        found = run(*args)
        clock[0] = datetime(2026, 3, 4, 12, 13, tzinfo=UTC)
        return found

    monkeypatch.setattr(ImportLegacy, "run", slow)

    assert imported.ok(*order(source))["data"]["decision"]["late"] is True


def test_what_looks_like_a_key_is_not_written(
    imported: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    found = ShadowDecision(False, None, (("video_unreadable", f"está en {key}"),))
    monkeypatch.setattr(wiring, "shadow_decision", lambda *a: found)

    decision = imported.ok(*order(source))["data"]["decision"]

    assert decision["impediments"] == [{"code": "video_unreadable", "detail": "[oculto]"}]
    assert book(imported) == [decision]


def test_the_quality_is_only_left_aside_for_what_was_imported(
    imported: Machine, source: Path
) -> None:
    path = queue.path(imported, WINTER)
    held = json.loads(path.read_text())
    path.write_text(json.dumps(held | {"legacy_digest": None}))

    decision = shadow_decision(
        ACCOUNT, datetime(2026, 3, 4, 12, 12, tzinfo=UTC), lambda folder, render: False
    )

    assert decision.publishes is False
    assert ([c for c, _ in decision.impediments], decision.ignored) == (["quality_not_passed"], ())


def test_wiring_names_its_contract() -> None:
    assert [d.name for d in wiring.contract_documents()] == ["shadow-entry.schema.json"]
