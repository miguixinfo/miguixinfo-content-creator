"""`mcc migrate relief-check`: whether the account may go over to `mcc` (story 5.10, part b).

E05-REQ-01.12, 02.5, 02.6 and 02.7. The source is synthetic.
"""

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.migration import wiring
from mcc.shared.api import WarningInfo
from tests.integration import test_export_registry as exporting
from tests.integration import test_migrate_legacy as base
from tests.integration import test_migrate_queue as queue
from tests.integration import test_shadow_report as shadow
from tests.support import legacy as old

Machine = queue.Machine
machine, surroundings = queue.machine, shadow.surroundings
media, source, clock, after = queue.media, queue.source, queue.clock, shadow.after
PROJECT, ACCOUNT, refused = queue.PROJECT, queue.ACCOUNT, shadow.refused
SUMMER, WINTER = queue.SUMMER, queue.WINTER
REFERENCES = {
    "videos_rebuilt": "PR 46",
    "upload_rehearsed": "mensaje del 8 de enero",
    "metrics_equal": "informe del 7 de enero",
    "cut_simulated": "PR 103",
}
MEASURED = ["shadow_days", "import_complete", "no_doubts", "routine_paused", "free_window"]


@pytest.fixture
def ready(machine: Machine, source: Path, after: list[datetime]) -> Machine:
    """A week of clean rehearsals, all brought, and the routine stopped."""
    link = exporting.LINK.format("503abcde")
    queue.change(source, queue.QUEUE, lambda q: q[2].update(enlace=link))
    line = queue.record(source, WINTER, "503")
    queue.change(source, queue.REGISTER, lambda r: [*r, line])
    queue.run(machine, source)
    week = (shadow.FIRST_DAY + timedelta(n) for n in range(7))
    shadow.rehearse(machine, *(shadow.decision(day, None) for day in week))
    old.write(source, "diario/PAUSA", "")
    return machine


def order(source: Path, *more: str, done: dict[str, str] = REFERENCES) -> tuple[str, ...]:
    args = ("migrate", "relief-check", "--from", str(source), "--project", PROJECT)
    given = (x for k, v in done.items() for x in ("--done", f"{k}={v}"))
    return (*args, "--account", ACCOUNT, "--at", "20:48", *given, *more)


def unmet(m: Machine, source: Path, **more: Any) -> dict[str, Any]:
    """The details of each criterion that is not met. Nothing is noted then."""
    before = queue.tree(m.store)
    data = m.ok(*order(source, **more))["data"]
    found = {c["criterion"]: c["details"] for c in data["criteria"] if not c["met"]}
    assert data["ready"] is data["changed"] is (not found)
    assert sorted(c["criterion"] for c in data["criteria"]) == sorted([*MEASURED, *REFERENCES])
    if found:
        assert queue.tree(m.store) == before
    return found


def reasons(found: dict[str, Any], where: str | None) -> list[str]:
    return [x["reason"] for x in found["import_complete"]["missing"] if x["source"] == where]


def reliefs(m: Machine) -> list[dict[str, Any]]:
    return [e for e in m.events(PROJECT) if e["type"] == "account.relief_ready"]


def test_with_every_criterion_it_is_ready_and_says_so_in_the_history(
    ready: Machine, source: Path
) -> None:
    before = queue.stats(source)
    account = (ready.store / "accounts" / ACCOUNT / "account.yaml").read_bytes()

    assert unmet(ready, source) == {}

    [event] = reliefs(ready)
    assert (event["subject_id"], event["from"], event["to"]) == (ACCOUNT, "legacy", "ready")
    assert event["at"].startswith("2026-03-17T08:00:00")
    assert event["actor"] == "agent"
    assert f"from={source}" in event["reason"]
    assert all(f"{k}={v}" in event["reason"] for k, v in REFERENCES.items())
    # It switches nothing on, and the old folder is only read.
    assert (ready.store / "accounts" / ACCOUNT / "account.yaml").read_bytes() == account
    assert queue.stats(source) == before


@pytest.mark.parametrize("missing", sorted(REFERENCES))
def test_what_mcc_does_not_measure_needs_its_reference(
    ready: Machine, source: Path, missing: str
) -> None:
    done = {k: v for k, v in REFERENCES.items() if k != missing}

    assert unmet(ready, source, done=done) == {missing: {"reference": None}}


def test_six_clean_days_are_not_enough(ready: Machine, source: Path) -> None:
    shadow.publish(source, shadow.FIRST_DAY, "faro")

    found = unmet(ready, source)

    assert found["shadow_days"] == {"clean_days": 6, "needed": 7}


def test_what_the_old_system_published_since_is_told_with_its_fingerprint(
    ready: Machine, source: Path
) -> None:
    line = queue.record(source, SUMMER, "504")
    queue.change(source, queue.REGISTER, lambda r: [*r, line])

    found = unmet(ready, source)

    assert list(found) == ["import_complete"]
    missing = found["import_complete"]["missing"]
    assert missing[0] == {
        "source": f"{queue.REGISTER}#3",
        "reason": "fingerprint",
        "sha256": line["huella"],
    }
    assert reasons(found, f"cerebro/videos/{SUMMER}.json") == ["not_up_to_date"]


def _new_card(root: Path) -> str:
    stem = "2026-03-20-nuevo"
    old.write(root, f"cerebro/videos/{stem}.json", old.card(stem, url="", publicado=""))
    return "import_again"


def _no_hour(root: Path) -> str:
    queue.change(root, queue.QUEUE, lambda q: q[3].pop("cuando") and None)
    return "missing_time"


def _no_print(root: Path) -> str:
    queue.change(root, queue.REGISTER, lambda r: r[0].update(huella="x") and None)
    return "broken_fingerprint"


@pytest.mark.parametrize("lose", [_new_card, _no_hour, _no_print])
def test_what_the_import_would_still_bring_or_lacks_is_told(
    ready: Machine, source: Path, lose: Callable[[Path], str]
) -> None:
    reason = lose(source)

    found = unmet(ready, source)

    assert list(found) == ["import_complete"]
    assert reason in {x["reason"] for x in found["import_complete"]["missing"]}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"texto": "publicacion/textos/nada.txt"}, "missing_text"),
        ({"texto": "publicacion/textos/largo.txt"}, "limit:caption_length"),
        ({"video": "diario/nada.mp4"}, "queued_video_missing"),
        ({"cuando": None}, "missing_time"),
        ({"cuando": "2026-03-29T02:30"}, "invalid_time"),
    ],
)
def test_what_waits_there_and_will_not_go_out_here_is_missing_also_once_brought(
    ready: Machine, source: Path, change: dict[str, Any], reason: str
) -> None:
    old.write(source, "publicacion/textos/largo.txt", "a" * 2201)
    queue.change(source, queue.QUEUE, lambda q: q[3].update(change))
    queue.run(ready, source)
    assert queue.publication(ready, SUMMER)["status"] == "draft"

    found = unmet(ready, source)

    assert list(found) == ["import_complete"]
    assert reason in reasons(found, f"{queue.QUEUE}#3")


def test_two_hours_for_one_video_are_missing_also_once_brought(
    ready: Machine, source: Path
) -> None:
    queue.change(source, queue.QUEUE, lambda q: [*q, q[3] | {"cuando": "2026-04-01T10:00"}])
    queue.run(ready, source)

    found = unmet(ready, source)

    assert reasons(found, f"{queue.QUEUE}#4") == ["conflicting_queue_entries"]


def test_one_that_mcc_took_out_of_its_queue_is_told(ready: Machine, source: Path) -> None:
    exporting.edit(ready, SUMMER, status="draft", scheduled_at=None)

    assert reasons(unmet(ready, source), f"{queue.QUEUE}#3") == ["not_scheduled"]


def test_an_old_line_that_expired_does_not_count(ready: Machine, source: Path) -> None:
    queue.change(source, queue.QUEUE, lambda q: q[3].update(cuando="2026-03-10T10:00") and None)
    queue.run(ready, source)

    assert unmet(ready, source) == {}


@pytest.mark.parametrize(
    ("name", "line", "reason"),
    [
        (queue.REGISTER, {"archivo": "x.mp4", "estado": "publicado"}, "no_video"),
        (queue.REGISTER, "x", "invalid_entry"),
        (queue.QUEUE, {"cuando": "2026-04-01T10:00"}, "invalid_entry"),
        (queue.QUEUE, queue.line("2026-04-02-sin-ficha"), "not_scheduled"),
        (
            queue.QUEUE,
            queue.line("2026-03-02-sin-ficha", enlace=f"{queue.URLS[queue.FIRST][:-1]}z/"),
            "not_",
        ),
    ],
)
def test_a_line_that_cannot_be_placed_is_told(
    ready: Machine, source: Path, name: str, line: object, reason: str
) -> None:
    dated = line | {"fecha": "2026-03-01"} if isinstance(line, dict) else line
    queue.change(source, name, lambda lines: [*lines, dated])
    number = len(json.loads((source / name).read_text("utf-8"))) - 1

    found = unmet(ready, source)

    [told] = reasons(found, f"{name}#{number}")
    assert told.startswith(reason)


def test_what_the_import_would_change_of_what_is_there_is_told(
    ready: Machine, source: Path
) -> None:
    def measure(card: dict[str, Any]) -> None:
        card["mediciones"] = [{"dia": 7, "me_gusta": 3}]

    queue.change(source, f"cerebro/videos/{queue.FIRST}.json", measure)
    assert reasons(unmet(ready, source), None) == ["import_again"]
    queue.run(ready, source)
    assert unmet(ready, source) == {}

    path = ready.folder(PROJECT) / "project.yaml"
    project = base.read(path)
    assert project["authorizations"]
    path.write_text(json.dumps(project | {"authorizations": []}), "utf-8")
    assert "import_again" in reasons(unmet(ready, source), None)


def test_what_is_of_another_account_does_not_hold_it(ready: Machine, source: Path) -> None:
    other = {"huella": "e" * 64, "archivo": "x.mp4", "estado": "publicado", "cuenta": "otra"}
    queue.change(source, queue.REGISTER, lambda r: [*r, other | {"fecha": "2026-03-01"}])
    near = queue.line("2026-03-17-ajeno", cuando="2026-03-17T10:00", cuenta="otra")
    queue.change(source, queue.QUEUE, lambda q: [*q, near])
    document = queue.publication(ready, SUMMER)
    there = queue.path(ready, SUMMER).parent / "instagram-otra.json"
    changes = {"account_id": "instagram-otra", "scheduled_at": "2026-03-17T10:00:00+01:00"}
    there.write_text(json.dumps(document | changes), "utf-8")

    assert unmet(ready, source) == {}


def test_a_video_that_another_account_has_too_does_not_hold_it(
    ready: Machine, source: Path
) -> None:
    theirs = {"red": "youtube", "enlace": "https://youtu.be/x"}
    queue.change(source, queue.QUEUE, lambda q: [*q, q[0] | theirs])
    line = queue.record(source, queue.SECOND, "900", cuenta="otra")
    queue.change(source, queue.REGISTER, lambda r: [*r, line])
    queue.run(ready, source)
    assert unmet(ready, source) == {}
    # One that waits here as well is left out by the import: nobody would send it.
    queue.change(source, queue.QUEUE, lambda q: [*q, q[3] | theirs])
    (queue.path(ready, SUMMER)).unlink()

    assert "unknown_account" in reasons(unmet(ready, source), f"{queue.QUEUE}#3")


@pytest.mark.parametrize("gone", [True, False])
def test_a_reserve_that_went_through_the_queue_does_not_hold_it(
    ready: Machine, source: Path, gone: bool
) -> None:
    stem = queue.RESERVE
    line = queue.line(stem, cuando="2026-04-02T10:00")
    if gone:
        link = exporting.LINK.format("700abcde")
        line |= {"enlace": link, "cuando": "2026-03-05T10:00"}
        record = queue.record(source, stem, "700", enlace=link, fecha="2026-03-05T10:02:00")
        queue.change(source, queue.REGISTER, lambda r: [*r, record])
    queue.change(source, queue.QUEUE, lambda q: [*q, line])
    queue.run(ready, source)
    assert queue.publication(ready, stem)["status"] == ("published" if gone else "scheduled")

    found = unmet(ready, source)

    # It went out on the first days, before the rehearsals.
    assert found == {}
    if gone:
        (source / f"diario/{stem}.mp4").unlink()
        assert unmet(ready, source) == {}


def test_an_expired_line_without_its_card_does_not_hold_it(ready: Machine, source: Path) -> None:
    queue.change(source, queue.QUEUE, lambda q: [*q, queue.line("2026-03-05-sin-ficha")])

    assert unmet(ready, source) == {}
    # Nor one that did go out, under another name.
    link = queue.URLS[queue.FIRST]
    line = queue.line("2026-03-02-otra-ficha", enlace=link)
    queue.change(source, queue.QUEUE, lambda q: [*q[:-1], line])
    assert unmet(ready, source) == {}


@pytest.mark.parametrize("state", ["enviado", "publicado"])
@pytest.mark.parametrize("more", [{}, {"red": "youtube"}])
def test_what_the_register_names_is_missing_whatever_its_queue_says(
    ready: Machine, source: Path, state: str, more: dict[str, str]
) -> None:
    stem = "2026-03-05-sin-ficha"
    record = {"archivo": f"{stem}.mp4", "estado": state, "fecha": "2026-03-05"}
    queue.change(source, queue.QUEUE, lambda q: [*q, queue.line(stem) | more])
    queue.change(source, queue.REGISTER, lambda r: [*r, record])
    queue.run(ready, source)

    assert reasons(unmet(ready, source), f"cerebro/videos/{stem}.json") == ["publication"]


def test_a_line_that_waits_is_missing_though_another_of_its_card_went_out(
    ready: Machine, source: Path
) -> None:
    stem = "2026-03-02-otra-ficha"
    gone = queue.line(stem, enlace=queue.URLS[queue.FIRST])
    waits = queue.line(stem, cuando="2026-04-02T10:00")
    queue.change(source, queue.QUEUE, lambda q: [*q, gone, waits])
    queue.run(ready, source)

    assert reasons(unmet(ready, source), f"{queue.QUEUE}#5") == ["not_scheduled"]


def test_what_has_its_link_is_not_expected_again(ready: Machine, source: Path) -> None:
    link = {"enlace": queue.URLS[queue.FIRST], "cuando": "2026-03-17T10:00"}
    queue.change(source, queue.QUEUE, lambda q: q[0].update(link) and None)
    queue.run(ready, source)

    assert unmet(ready, source) == {}


def test_if_it_cannot_be_noted_it_says_so(
    ready: Machine, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = (WarningInfo("EVENT_NOT_RECORDED", "x"),)
    monkeypatch.setattr(wiring, "note_change", lambda *_: lost)

    document = ready.ok(*order(source))

    assert (document["data"]["ready"], document["data"]["changed"]) == (True, False)
    assert document["meta"]["executed"] is False
    assert [w["code"] for w in document["warnings"]] == ["EVENT_NOT_RECORDED"]


def test_what_is_late_follows_the_limit_of_the_account(
    ready: Machine, source: Path, after: list[datetime]
) -> None:
    path = ready.store / "accounts" / ACCOUNT / "account.yaml"
    account = base.read(path)
    account["publishing"]["stale_after_h"] = 30
    path.write_text(json.dumps(account), "utf-8")
    at = (after[0] - timedelta(hours=25)).isoformat()
    exporting.edit(ready, SUMMER, scheduled_at=at)

    assert "free_window" in unmet(ready, source)


def test_who_checked_it_is_noted(ready: Machine, source: Path) -> None:
    assert ready.ok(*order(source, "--actor", "owner"))["data"]["ready"] is True
    assert [e["actor"] for e in reliefs(ready)] == ["owner"]


def test_a_doubtful_send_stops_it(ready: Machine, source: Path) -> None:
    exporting.doubtful(ready, SUMMER)

    found = unmet(ready, source)

    number = queue.publication(ready, SUMMER)["publication_id"]
    assert found["no_doubts"] == {"publications": [number]}


def test_the_routine_has_to_be_stopped(ready: Machine, source: Path, tmp_path: Path) -> None:
    (source / "diario/PAUSA").unlink()
    assert unmet(ready, source) == {"routine_paused": {"file": "diario/PAUSA"}}
    # A link that leads nowhere does not stop the old queue.
    (source / "diario/PAUSA").symlink_to(source / "diario/nada")
    assert list(unmet(ready, source)) == ["routine_paused"]
    (source / "diario/PAUSA").unlink()
    # Any other thing with that name does.
    (source / "diario/PAUSA").mkdir()
    assert unmet(ready, source) == {}


@pytest.mark.parametrize(
    ("ahead", "free"),
    [
        (timedelta(hours=3, minutes=59), False),
        (timedelta(hours=4), False),
        (timedelta(hours=4, minutes=1), True),
        # Overdue: it would go out at once.
        (-timedelta(hours=1), False),
        # So late that it goes out no more.
        (-timedelta(hours=20, minutes=1), True),
    ],
)
@pytest.mark.parametrize("side", ["mcc", "legacy"])
def test_nothing_may_be_due_in_four_hours(
    ready: Machine, source: Path, after: list[datetime], ahead: timedelta, free: bool, side: str
) -> None:
    at = after[0] + ahead
    if side == "mcc":
        exporting.edit(ready, SUMMER, scheduled_at=at.isoformat())
        name = queue.publication(ready, SUMMER)["publication_id"]
    else:
        queue.change(source, queue.QUEUE, lambda q: q[3].update(cuando=at.isoformat()))
        name = SUMMER

    found = unmet(ready, source)

    assert ("free_window" not in found) is free
    if not free:
        assert [x["reference"] for x in found["free_window"]["publications"]] == [name]


def test_an_account_that_is_on_has_nothing_to_check(ready: Machine, source: Path) -> None:
    path = ready.store / "accounts" / ACCOUNT / "account.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: false", "enabled: true"), "utf-8")

    refused(ready, 5, "ACCOUNT_ENABLED", *order(source))

    assert reliefs(ready) == []


@pytest.mark.parametrize(
    "done",
    [
        "shadow_days=x",
        "otro=x",
        "cut_simulated",
        "cut_simulated= ",
        f"cut_simulated={queue.SECRET}",
    ],
)
def test_a_reference_is_only_for_what_mcc_does_not_measure(
    ready: Machine, source: Path, done: str
) -> None:
    document = refused(ready, 2, "USAGE_ERROR", *order(source, "--done", done, done={}))

    assert queue.SECRET not in json.dumps(document)
    twice = ("--done", "cut_simulated=otra")
    refused(ready, 2, "USAGE_ERROR", *order(source, *twice))
    assert reliefs(ready) == []
