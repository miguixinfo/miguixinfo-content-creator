"""Story 5.7, review: nothing that the old system already posted may be sent again (INV-7)."""

import builtins
import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from mcc.migration.adapters.outbound.store import PublicationRegister
from mcc.publishing.application.checks import same_file_elsewhere
from mcc.publishing.application.schedule import _require_approved_render
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound import manifests
from mcc.workspace.api import send_permission
from mcc.workspace.domain.approval import decided_by_publication
from mcc.workspace.domain.send_permission import (
    History,
    HistoryEvent,
    SendPermission,
    rejected_after_note,
)
from tests.integration import test_migrate_queue as queued
from tests.support import legacy as old

machine = queued.machine
media = queued.media
source = queued.source
clock = queued.clock
Machine = queued.Machine
PROJECT, ACCOUNT = queued.PROJECT, queued.ACCOUNT
FIRST, WINTER, SUMMER, RESERVE = queued.FIRST, queued.WINTER, queued.SUMMER, queued.RESERVE
QUEUE, REGISTER = queued.QUEUE, queued.REGISTER
change, command, run, path = queued.change, queued.command, queued.run, queued.path
publication, entry, folder = queued.publication, queued.entry, queued.folder
video_id, schedule, record = queued.video_id, queued.schedule, queued.record
LINK = "https://www.instagram.com/reel/TERCEROccc/"


def codes(m: Machine, stem: str, account: str = ACCOUNT) -> frozenset[str]:
    return frozenset(send_permission(PROJECT, video_id(m, stem), account).codes)


def preflight(m: Machine, stem: str) -> tuple[int, dict[str, Any]]:
    args = ["publish", "preflight", video_id(m, stem), "--project", PROJECT]
    result: tuple[int, dict[str, Any]] = m.run(*args, "--account", ACCOUNT)
    return result


def found(answer: dict[str, Any]) -> set[str]:
    return {i["code"] for i in answer["data"]["impediments"]}


def note(m: Machine, stem: str) -> str:
    video = json.loads((folder(m, stem) / "video.json").read_text("utf-8"))
    return str(video["legacy"]["publication"])


def assert_refused(m: Machine, stem: str) -> None:
    for code, answer in (m.run(*schedule(m, stem)), preflight(m, stem)):
        assert (code, answer["error"]["code"]) == (5, "ALREADY_PUBLISHED")


def posted_and_deleted(source: Path, stem: str, **more: Any) -> None:
    """The old system posts it and removes the file; only the fingerprint names it."""
    line = record(source, stem, "503", **more)
    del line["archivo"], line["enlace"]
    (source / "diario" / f"{stem}.mp4").unlink()
    change(source, REGISTER, lambda r: r.append(line))


def rejected(day: str) -> dict[str, Any]:
    at = f"{day}T13:10:00+01:00"
    return {
        "attempt_id": "a1",
        "host_id": "h1",
        "started_at": at,
        "remote_handle": None,
        "commit_started_at": at,
        "outcome": "rejected",
        "error": "no",
    }


def write(m: Machine, stem: str, **more: Any) -> None:
    path(m, stem).write_text(json.dumps(publication(m, stem) | more), "utf-8")


def legacy_posts_winter(source: Path) -> None:
    change(source, QUEUE, lambda q: q[2].update(enlace=LINK))
    change(source, REGISTER, lambda r: r.append(record(source, WINTER, "503", enlace=LINK)))


# The register names a file that only the store still has.


@pytest.mark.parametrize(
    ("state", "status"), [("publicado", "published"), ("enviado", "publishing")]
)
def test_a_fingerprint_of_a_stored_render_is_a_send(
    machine: Machine, source: Path, state: str, status: str
) -> None:
    run(machine, source)
    posted_and_deleted(source, WINTER, estado=state)

    data = run(machine, source)

    assert publication(machine, WINTER)["status"] == status
    assert data["unmatched_publications"] == []
    assert note(machine, WINTER) != "queued"
    assert_refused(machine, WINTER)


def test_even_one_that_mcc_had_changed(machine: Machine, source: Path) -> None:
    run(machine, source)
    write(machine, WINTER, scheduled_at="2027-01-05T10:00:00+01:00")
    posted_and_deleted(source, WINTER)

    run(machine, source)

    assert publication(machine, WINTER)["status"] == "published"


def test_the_spare_video_that_was_posted_and_deleted(machine: Machine, source: Path) -> None:
    run(machine, source)
    posted_and_deleted(source, RESERVE)

    data = run(machine, source)

    assert publication(machine, RESERVE)["status"] == "published"
    assert data["unmatched_publications"] == []
    assert run(machine, source)["changed"] is False


def test_a_video_that_did_not_come_from_the_source(machine: Machine, source: Path) -> None:
    run(machine, source)
    manifest = folder(machine, WINTER) / "video.json"
    video = json.loads(manifest.read_text("utf-8"))
    del video["legacy"]
    manifest.write_text(json.dumps(video), "utf-8")
    posted_and_deleted(source, WINTER)

    run(machine, source)

    assert publication(machine, WINTER)["status"] == "published"


# An old refusal never cancels a newer post.


def test_the_publication_is_written_before_the_note_of_the_video(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(machine, source)
    write(machine, WINTER, attempts=[rejected("2026-03-02")])
    legacy_posts_winter(source)
    real = manifests._replace

    def cut(disk: Any, target: Path, content: bytes, expected: Any) -> Any:
        if target == folder(machine, WINTER) / "video.json":
            raise RuntimeError("corte inventado")
        return real(disk, target, content, expected)

    monkeypatch.setattr(manifests, "_replace", cut)
    code, _ = machine.run(*command(source))

    assert code != 0
    assert note(machine, WINTER) == "queued"
    assert publication(machine, WINTER)["status"] == "published"
    assert "already_published" in codes(machine, WINTER)


@pytest.mark.parametrize("status", ["scheduled", "draft"])
def test_a_refusal_that_the_publication_left_behind_overrules_nothing(
    machine: Machine, source: Path, status: str
) -> None:
    run(machine, source)
    manifest = folder(machine, WINTER) / "video.json"
    video = json.loads(manifest.read_text("utf-8"))
    video["legacy"]["publication"] = "published"
    manifest.write_text(json.dumps(video), "utf-8")
    write(machine, WINTER, status=status, attempts=[rejected("2026-03-09")])

    assert "already_published" in codes(machine, WINTER)


@pytest.mark.parametrize(
    ("published_on", "noted", "later"),
    [
        (None, None, True),
        ("2026-03-01", None, True),
        ("2026-03-02", None, False),
        (None, "2026-03-01T10:00:00+01:00", True),
        (None, "2026-03-03T10:00:00+01:00", False),
    ],
)
def test_a_refusal_counts_only_if_it_is_later_than_the_note(
    published_on: str | None, noted: str | None, later: bool
) -> None:
    events: tuple[HistoryEvent, ...] = ()
    if noted:
        at = datetime.fromisoformat(noted)
        events = (HistoryEvent(at, "video.publication_recorded", "v1", "published"),)
    video = {"id": "v1", "legacy": {"published_on": published_on}}
    document = {"attempts": [rejected("2026-03-02")]}

    assert rejected_after_note(document, video, History(events)) is later


@pytest.mark.parametrize("name", [QUEUE, REGISTER])
def test_a_send_of_this_account_is_recorded_among_lines_of_another(
    machine: Machine, source: Path, name: str
) -> None:
    run(machine, source)
    write(machine, WINTER, attempts=[rejected("2026-03-02")])
    legacy_posts_winter(source)
    if name == QUEUE:
        change(source, QUEUE, lambda q: q.append(queued.line(WINTER, cuenta="@otra")))
    else:
        stray = record(source, WINTER, "999", cuenta="@otra", enlace="")
        change(source, REGISTER, lambda r: r.append(stray))

    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["status"], document["post_id"]) == ("published", "503")
    assert "unknown_account" in entry(data, WINTER)["reasons"]
    assert data["ready"] is False
    assert "already_published" in codes(machine, WINTER)


def test_a_register_line_of_another_account_is_not_accepted(machine: Machine, source: Path) -> None:
    stray = record(source, WINTER, "503", cuenta="@otra")
    change(source, REGISTER, lambda r: r.append(stray))

    data = run(machine, source)

    assert not path(machine, WINTER).exists()
    assert entry(data, WINTER)["reasons"] == ["unknown_account"]
    assert data["ready"] is False


# Another account: the publication decides only for the very file that was approved.


def test_another_fingerprint_leaves_the_note_in_charge_of_another_account(
    machine: Machine, source: Path
) -> None:
    change(source, REGISTER, lambda r: r[0].update(huella="ab" * 32))

    run(machine, source)

    assert publication(machine, FIRST)["sha256"] == "ab" * 32
    assert "already_published" in codes(machine, FIRST, "instagram-otra")


def test_the_same_fingerprint_leaves_it_to_the_repeated_file_check(
    machine: Machine, source: Path
) -> None:
    run(machine, source)

    assert "already_published" not in codes(machine, FIRST, "instagram-otra")


def test_without_a_fingerprint_on_either_side_another_account_learns_nothing() -> None:
    document: dict[str, Any] = {"status": "published", "sha256": None, "attempts": []}

    assert decided_by_publication(document, "otra", "origen", None) is None
    assert decided_by_publication(document, "otra", "origen", "ab" * 32) is None


def test_a_pending_attempt_that_began_to_commit_may_have_gone_out() -> None:
    attempt = rejected("2026-03-02") | {"outcome": "pending"}
    document = {"status": "failed", "sha256": "ab" * 32, "attempts": [attempt]}

    assert decided_by_publication(document, "origen", "origen", "ab" * 32, True) is True
    attempt["commit_started_at"] = None
    assert decided_by_publication(document, "origen", "origen", "ab" * 32) is None


# A send whose file is unknown.


def lose_the_print(source: Path) -> bytes:
    file = source / "diario" / f"{FIRST}.mp4"
    content = file.read_bytes()
    file.unlink()
    change(source, REGISTER, lambda r: r[0].pop("huella") and None)
    return content


def test_it_blocks_the_account_until_miguel_confirms(machine: Machine, source: Path) -> None:
    lose_the_print(source)
    # The same time that `schedule` is asked for below.
    change(source, QUEUE, lambda q: q[2].update(cuando="2027-01-10T10:00"))

    data = run(machine, source)

    assert data["ready"] is False
    assert "no_fingerprint" in entry(data, FIRST)["reasons"]
    assert "unidentified_publication" in found(preflight(machine, WINTER)[1])
    # A standing approval only holds for an account that is on.
    account = machine.store / "accounts" / ACCOUNT / "account.yaml"
    account.write_text(account.read_text("utf-8").replace("enabled: false", "enabled: true"))
    code, answer = machine.run(*schedule(machine, WINTER))
    assert (code, answer["error"]["code"]) == (5, "DUPLICATE_CONTENT")

    write(machine, FIRST, owner_confirmation="Mensaje inventado de Miguel")

    assert "unidentified_publication" not in found(preflight(machine, WINTER)[1])
    assert machine.run(*schedule(machine, WINTER))[0] == 0
    assert run(machine, source)["ready"] is True


@pytest.mark.parametrize("state", ["publicado", "enviado"])
def test_the_file_that_comes_back_identifies_it(machine: Machine, source: Path, state: str) -> None:
    change(source, REGISTER, lambda r: r[0].update(estado=state))
    if state == "enviado":
        change(source, QUEUE, lambda q: q[0].pop("enlace") and None)
        change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))
    content = lose_the_print(source)
    run(machine, source)
    old.write(source, f"diario/{FIRST}.mp4", content)

    data = run(machine, source)

    assert publication(machine, FIRST)["sha256"] is not None
    assert "no_fingerprint" not in entry(data, FIRST)["reasons"]
    assert "unidentified_publication" not in found(preflight(machine, WINTER)[1])


# Without the register.


def test_without_the_register_nothing_is_scheduled_or_ready(machine: Machine, source: Path) -> None:
    (source / REGISTER).unlink()
    change(source, QUEUE, lambda q: q[0].pop("enlace") and None)
    change(source, QUEUE, lambda q: q[0].update(cuando="2026-03-05T10:00"))
    change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))

    result = machine.ok(*command(source))

    assert result["data"]["ready"] is False
    assert any(REGISTER in w["message"] for w in result["warnings"])
    for stem in (FIRST, WINTER, SUMMER):
        assert publication(machine, stem)["status"] == "draft"
        assert "register_missing" in entry(result["data"], stem)["reasons"]


# What cannot be read is never taken for nothing, and never raises.


@pytest.mark.parametrize(
    "broken",
    [
        {"attempts": 5},
        {"attempts": [5]},
        {"status": "enviada"},
        {"sha256": 5},
        {"schema_version": 2},
        {"video_id": "vid_de_otro"},
        {"account_id": "instagram-otra"},
        "{",
        '{"status": "draft", "status": "draft"}',
    ],
)
def test_a_publication_that_cannot_be_trusted_is_an_impediment(
    machine: Machine, source: Path, broken: dict[str, Any] | str
) -> None:
    run(machine, source)
    if isinstance(broken, str):
        path(machine, WINTER).write_text(broken, "utf-8")
    else:
        document = publication(machine, WINTER) | broken
        path(machine, WINTER).write_text(json.dumps(document), "utf-8")

    assert "publication_unreadable" in codes(machine, WINTER, "instagram-otra")


# Times with their offset.


@pytest.mark.parametrize(
    ("written", "local"),
    [
        ("2026-03-04T13:10Z", "2026-03-04T14:10:00+01:00"),
        ("2026-03-04T13:10+05:00", "2026-03-04T09:10:00+01:00"),
    ],
)
def test_a_time_with_an_offset_is_kept_in_the_zone_of_the_account(
    machine: Machine, source: Path, written: str, local: str
) -> None:
    change(source, QUEUE, lambda q: q[2].update(cuando=written))

    run(machine, source)

    assert publication(machine, WINTER)["scheduled_at"] == local


# Failures and guards.


def test_a_publication_that_cannot_be_written_is_reported(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = PublicationRegister.adopt

    def failing(self: PublicationRegister, *args: Any) -> Any:
        if args[3].sha256 == old.sha256(source / "diario" / f"{WINTER}.mp4"):
            raise CommandError("STORE_BUSY", "inventado", "inventado")
        return real(self, *args)

    monkeypatch.setattr(PublicationRegister, "adopt", failing)

    result = machine.ok(*command(source))

    data = result["data"]
    assert (entry(data, WINTER)["outcome"], data["failures"], data["ready"]) == ("failed", 1, False)
    assert "IMPORT_INCOMPLETE" in [w["code"] for w in result["warnings"]]


def test_a_draft_that_names_no_file_matches_no_approval() -> None:
    with pytest.raises(CommandError):
        _require_approved_render(SendPermission(()), {"render_id": None, "sha256": None})


def test_preflight_measures_nothing_for_a_draft_that_names_no_file(
    machine: Machine, source: Path
) -> None:
    (source / "diario" / f"{WINTER}.mp4").unlink()
    run(machine, source)

    impediments = preflight(machine, WINTER)[1]["data"]["impediments"]

    assert {"code": "publication_file", "detail": "no dice qué archivo se envió"} in impediments


def test_two_publications_that_name_no_file_are_not_duplicates() -> None:
    ids = {"publication_id": "p1", "video_id": "v1", "account_id": "a"}
    one = ids | {"sha256": None, "status": "draft", "source": None}
    other = one | {"publication_id": "p2", "video_id": "v2", "status": "published", "attempts": []}

    assert same_file_elsewhere("x", one, [("x", other)], None) == (None, None)


def test_the_source_is_only_ever_opened_to_read(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags: list[int] = []
    modes: list[str] = []
    real_os, real_io = os.open, io.open

    def inside(file: object) -> bool:
        return isinstance(file, str | Path) and Path(file).is_relative_to(source)

    def low(file: Any, how: int, *args: Any, **more: Any) -> int:
        if inside(file):
            flags.append(how)
        return real_os(file, how, *args, **more)

    def high(file: Any, mode: str = "r", *args: Any, **more: Any) -> Any:
        if inside(file):
            modes.append(mode)
        return real_io(file, mode, *args, **more)

    monkeypatch.setattr(os, "open", low)
    monkeypatch.setattr(io, "open", high)
    monkeypatch.setattr(builtins, "open", high)

    run(machine, source)

    assert flags and all(f & os.O_ACCMODE == os.O_RDONLY for f in flags)
    assert not any(set(mode) & set("wax+") for mode in modes)
