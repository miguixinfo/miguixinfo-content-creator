"""`mcc migrate shadow-report`: the rehearsals next to the old system (story 5.8, part b)."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from tests.integration import test_migrate_queue as queue
from tests.integration import test_shadow_run as runs
from tests.support import legacy as old
from tests.support.contracts import load

Machine = queue.Machine
machine, imported, surroundings = queue.machine, runs.imported, runs.surroundings
media, source, clock = queue.media, queue.source, queue.clock
PROJECT, ACCOUNT, refused = queue.PROJECT, queue.ACCOUNT, runs.refused
FIRST_DAY = date(2026, 3, 10)
URL = "https://www.instagram.com/reel/{}abcd/"


def sha(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def report(source: Path, *more: str, at: tuple[str, ...] = ("20:48",)) -> tuple[str, ...]:
    args = ("migrate", "shadow-report", "--from", str(source), "--project", PROJECT)
    times = tuple(x for time in at for x in ("--at", time))
    return (*args, "--account", ACCOUNT, *times, *more)


def decision(day: date, video: str | None, **changes: Any) -> dict[str, Any]:
    time = changes.pop("time", "20:48")
    at = f"{day}T{time}:00+01:00"
    publication = None
    if video is not None:
        publication = {
            "kind": "queue",
            "project_id": PROJECT,
            "publication_id": f"pub_{video}",
            "video_id": f"vid_{video}",
            "scheduled_at": f"{day}T20:45:00+01:00",
            "caption": f"Texto de {video}",
            "sha256": sha(video),
        }
    return {
        "schema_version": 1,
        "type": "decision",
        "account_id": ACCOUNT,
        "day": str(day),
        "at": at,
        "decided_at": f"{day}T{time[:3]}40:00+01:00",
        "late": False,
        "imported": True,
        "problem": None,
        "publishes": video is not None,
        "publication": publication,
        "impediments": [],
        "ignored": [],
        "left_out": [],
    } | changes


def rehearse(m: Machine, *lines: dict[str, Any], name: str = "202603-nube.jsonl") -> Path:
    path = m.folder(PROJECT) / "shadow" / name
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        for line in lines:
            jsonschema.validate(line, load("shadow-entry.schema.json"))
            file.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def publish(
    root: Path, day: date, video: str, time: str = "20:49:10", text: str | None = None, **more: Any
) -> None:
    """The old system published it that day: the text, the queue and the register say so."""
    old.write(root, f"publicacion/textos/{video}.txt", text or f"Texto de {video}\n")
    entry = {
        "cuando": f"{day}T20:45",
        "video": f"diario/{video}.mp4",
        "texto": f"publicacion/textos/{video}.txt",
        "ficha": f"{day}-{video}",
        "enlace": URL.format(video),
    }
    record = {
        "huella": sha(video),
        "archivo": f"{video}.mp4",
        "contenedor": "19",
        "estado": "publicado",
        "id": "95",
        "enlace": URL.format(video),
        "fecha": f"{day}T{time}+01:00",
    }
    queue.change(root, queue.QUEUE, lambda q: [*q, entry])
    queue.change(root, queue.REGISTER, lambda r: [*r, record | more])


@pytest.fixture
def after(clock: list[datetime], surroundings: None) -> list[datetime]:
    """The morning after a week that begins on `FIRST_DAY`."""
    clock[0] = datetime(2026, 3, 17, 8, 0, tzinfo=UTC)
    return clock


def days(document: dict[str, Any]) -> dict[str, Any]:
    return {d["day"]: d for d in document["data"]["days"]}


def one_day(m: Machine, source: Path, at: tuple[str, ...] = ("20:48",)) -> dict[str, Any]:
    found: dict[str, Any] = days(m.ok(*report(source, at=at)))[str(FIRST_DAY)]
    return found


def test_a_day_in_which_both_do_the_same_is_clean(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro")
    before = queue.stats(source)

    day = one_day(imported, source)

    assert (day["status"], day["differences"], day["problems"]) == ("clean", [], [])
    # Both sides are always shown, with their times.
    assert day["mcc"] == [
        {
            "reference": "pub_faro",
            "sha256": sha("faro"),
            "text": "Texto de faro",
            "at": f"{FIRST_DAY}T20:48:00+01:00",
        }
    ]
    assert day["legacy"][0]["at"] == f"{FIRST_DAY}T20:49:10+01:00"
    assert queue.stats(source) == before


@pytest.mark.parametrize(
    ("ours", "theirs", "kinds"),
    [
        ("faro", None, ["only_mcc"]),
        (None, {"video": "faro"}, ["only_legacy"]),
        ("faro", {"video": "ola", "text": "Texto de faro"}, ["video"]),
        ("faro", {"video": "faro", "text": "Otro texto"}, ["text"]),
        ("faro", {"video": "faro", "time": "21:03:01"}, ["time"]),
        ("faro", {"video": "faro", "time": "20:32:59"}, ["time"]),
        ("faro", {"video": "faro", "time": "21:03:00"}, []),
        ("faro", {"video": "ola", "time": "22:00:00"}, ["video", "text", "time"]),
        (None, None, []),
    ],
)
def test_each_difference_is_told_with_its_two_values(
    imported: Machine,
    source: Path,
    after: list[datetime],
    ours: str | None,
    theirs: dict[str, str] | None,
    kinds: list[str],
) -> None:
    rehearse(imported, decision(FIRST_DAY, ours))
    if theirs is not None:
        publish(source, FIRST_DAY, **theirs)

    day = one_day(imported, source)

    assert [d["kind"] for d in day["differences"]] == kinds
    assert day["status"] == ("different" if kinds else "clean")
    for found in day["differences"]:
        assert found["mcc"] == (day["mcc"][0] if ours else None)
        assert found["legacy"] == (day["legacy"][0] if theirs else None)
        assert found["explanation"] is None


def test_the_same_file_is_paired_whatever_the_order(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    lines = [decision(FIRST_DAY, "ola", time="09:39"), decision(FIRST_DAY, "faro")]
    rehearse(imported, *lines)
    publish(source, FIRST_DAY, "faro", time="09:40:00")
    publish(source, FIRST_DAY, "ola", time="20:49:00")

    day = one_day(imported, source, ("09:39", "20:48"))

    assert [d["kind"] for d in day["differences"]] == ["time", "time"]


def test_what_was_due_twice_counts_once(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    lines = [decision(FIRST_DAY, "faro", time="09:39"), decision(FIRST_DAY, "faro")]
    rehearse(imported, *lines)
    publish(source, FIRST_DAY, "faro")

    day = one_day(imported, source, ("09:39", "20:48"))

    assert len(day["mcc"]) == 1
    # mcc would have sent it in the morning.
    assert [d["kind"] for d in day["differences"]] == ["time"]


@pytest.mark.parametrize(
    ("lines", "problem"),
    [
        ([], "rehearsal_missing:20:48"),
        ([{"late": True}], "rehearsal_late:20:48"),
        ([{"imported": False, "problem": "LEGACY_SOURCE_INVALID"}], "legacy_source_invalid"),
    ],
)
def test_a_day_without_a_good_rehearsal_is_incomplete(
    imported: Machine,
    source: Path,
    after: list[datetime],
    lines: list[dict[str, Any]],
    problem: str,
) -> None:
    rehearse(imported, *(decision(FIRST_DAY, None, **x) for x in lines))
    # The next days are clean, so only this one cuts the count.
    week = [FIRST_DAY + timedelta(n) for n in range(1, 7)]
    rehearse(imported, *(decision(day, None) for day in week))

    document = imported.ok(*report(source, "--since", str(FIRST_DAY)))

    day = days(document)[str(FIRST_DAY)]
    assert day["status"] == "incomplete"
    assert any(problem in x for x in day["problems"])
    assert document["data"]["clean_days"] == 6


def test_every_time_of_the_routine_needs_its_rehearsal(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))

    day = one_day(imported, source, ("09:39", "20:48"))

    assert (day["status"], day["problems"]) == ("incomplete", ["rehearsal_missing:09:39"])


def test_a_good_rehearsal_counts_over_a_late_one(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    late = decision(FIRST_DAY, None, late=True, decided_at=f"{FIRST_DAY}T20:55:00+01:00")
    rehearse(imported, decision(FIRST_DAY, "faro"), late)
    publish(source, FIRST_DAY, "faro")

    assert one_day(imported, source)["status"] == "clean"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"estado": "enviado"}, "legacy_unconfirmed"),
        ({"fecha": "ayer"}, "legacy_register_unreadable"),
    ],
)
def test_a_doubt_of_the_old_register_is_not_a_clean_day(
    imported: Machine,
    source: Path,
    after: list[datetime],
    change: dict[str, str],
    problem: str,
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", **change)

    day = one_day(imported, source)

    assert (day["status"], day["problems"]) == ("incomplete", [problem])


def test_without_the_register_there_is_no_report(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    (source / queue.REGISTER).unlink()

    refused(imported, 3, "LEGACY_SOURCE_INVALID", *report(source))


def test_an_explained_difference_does_not_cut_the_count(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    week = [FIRST_DAY + timedelta(n) for n in range(7)]
    path = rehearse(imported, *(decision(day, None) for day in week))
    publish(source, week[-1], "faro")

    document = imported.ok(*report(source))
    [difference] = days(document)[str(week[-1])]["differences"]
    assert document["data"]["clean_days"] == 0
    before = path.read_bytes()

    explain = ("--explain", difference["id"], "--reason", "Lo subió Miguel", "--actor", "owner")
    document = imported.ok(*report(source, *explain))

    last = days(document)[str(week[-1])]
    assert (document["data"]["clean_days"], document["data"]["changed"]) == (7, True)
    [told] = last["differences"]
    # The difference stays (E05-REQ-03.3).
    assert told | {"explanation": None} == difference
    assert (last["status"], told["explanation"]["reason"]) == ("explained", "Lo subió Miguel")
    assert told["explanation"]["actor"] == "owner"
    assert told["explanation"]["explained_at"] == "2026-03-17T09:00:00+01:00"
    assert path.read_bytes().startswith(before)
    for line in path.read_text("utf-8").splitlines():
        jsonschema.validate(json.loads(line), load("shadow-entry.schema.json"))
    # Again, nothing is added; and without the option it is still explained.
    written = path.read_bytes()
    assert imported.ok(*report(source, *explain))["data"]["changed"] is False
    assert imported.ok(*report(source))["data"]["clean_days"] == 7
    assert path.read_bytes() == written


def test_an_explanation_is_of_that_difference_and_no_other(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", text="Otro texto")
    [difference] = one_day(imported, source)["differences"]
    imported.ok(*report(source, "--explain", difference["id"], "--reason", "Corregido a mano"))

    old.write(source, "publicacion/textos/faro.txt", "Un tercer texto")

    day = one_day(imported, source)
    assert (day["status"], day["differences"][0]["explanation"]) == ("different", None)


@pytest.mark.parametrize(
    ("more", "exit_code", "code"),
    [
        (("--explain", "dif_0000000000000000", "--reason", "x"), 4, "DIFFERENCE_NOT_FOUND"),
        (("--explain", "dif_0000000000000000"), 2, "USAGE_ERROR"),
        (("--reason", "x"), 2, "USAGE_ERROR"),
        (("--explain", "dif_0000000000000000", "--reason", " "), 2, "USAGE_ERROR"),
        (("--since", "ayer"), 2, "USAGE_ERROR"),
        (("--since", "20260310"), 2, "USAGE_ERROR"),
        (("--at", "25:00"), 2, "USAGE_ERROR"),
        (("--account", "otra"), 4, "ACCOUNT_NOT_FOUND"),
    ],
)
def test_a_wrong_order_writes_nothing(
    imported: Machine,
    source: Path,
    after: list[datetime],
    more: tuple[str, ...],
    exit_code: int,
    code: str,
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    before = queue.tree(imported.store)

    refused(imported, exit_code, code, *report(source, *more))

    assert queue.tree(imported.store) == before


def test_today_is_not_compared(imported: Machine, source: Path, after: list[datetime]) -> None:
    rehearse(imported, decision(date(2026, 3, 16), None), decision(date(2026, 3, 17), "faro"))

    assert list(days(imported.ok(*report(source)))) == ["2026-03-16"]


def test_without_rehearsals_there_are_no_days(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    before = queue.tree(imported.store)

    data = imported.ok(*report(source))["data"]

    assert (data["days"], data["clean_days"]) == ([], 0)
    assert queue.tree(imported.store) == before


def test_the_rehearsals_of_another_account_or_a_copy_do_not_count(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    rehearse(imported, decision(FIRST_DAY, "faro", account_id="otra"))
    rehearse(imported, decision(FIRST_DAY, "ola"), name="202603-nube (1).jsonl")
    rehearse(imported, decision(FIRST_DAY + timedelta(1), None), name="202603-pc.jsonl")

    document = imported.ok(*report(source))

    found = days(document)
    assert found[str(FIRST_DAY)]["mcc"] == []
    # What another machine rehearsed does.
    assert found[str(FIRST_DAY + timedelta(1))]["status"] == "clean"
    assert "SHADOW_FILE_IGNORED" in [w["code"] for w in document["warnings"]]


def test_a_line_that_is_not_valid_stops_the_report(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    path = rehearse(imported, decision(FIRST_DAY, None))
    path.write_text(path.read_text() + '{"schema_version": 1}\n')

    document = refused(imported, 3, "MANIFEST_INVALID", *report(source))

    assert document["error"]["details"]["line"] == 2


def test_a_real_rehearsal_and_what_the_old_system_did_then_match(
    imported: Machine, source: Path, clock: list[datetime]
) -> None:
    imported.ok(*runs.order(source))
    queue.change(source, queue.QUEUE, lambda q: q[2].update(enlace=runs.INVIERNO))
    record = queue.record(source, queue.WINTER, "503") | {"enlace": runs.INVIERNO}
    queue.change(source, queue.REGISTER, lambda r: [*r, record])
    clock[0] = datetime(2026, 3, 5, 8, 0, tzinfo=UTC)

    document = imported.ok(*report(source, at=("13:12",)))

    [day] = document["data"]["days"]
    assert (day["status"], day["differences"]) == ("clean", [])
    assert document["data"]["clean_days"] == 1


def add_record(root: Path, video: str, **more: Any) -> None:
    record = {
        "huella": sha(video),
        "archivo": f"{video}.mp4",
        "contenedor": "77",
        "estado": "publicado",
        "id": "96",
        "enlace": URL.format(video),
    }
    queue.change(root, queue.REGISTER, lambda r: [*r, record | more])


def test_a_rehearsal_at_a_time_that_nobody_said_is_not_hidden(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "ola", time="09:39"), decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro")

    day = one_day(imported, source)

    assert (day["status"], day["problems"]) == ("incomplete", ["rehearsal_undeclared:09:39"])


def test_what_mcc_would_send_again_is_a_difference(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro", time="09:39"), decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", time="09:40:00")

    day = one_day(imported, source, ("09:39", "20:48"))

    [found] = day["differences"]
    assert (day["status"], found["kind"]) == ("different", "repeated")
    assert (found["mcc"]["at"][11:16], found["legacy"]["at"][11:16]) == ("20:48", "09:40")


def test_what_only_the_old_queue_says_that_went_out_is_a_doubt(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro")
    queue.change(source, queue.REGISTER, lambda r: r[:-1])

    day = one_day(imported, source)

    assert (day["status"], day["problems"]) == ("incomplete", ["legacy_register_contradicted"])


@pytest.mark.parametrize(
    ("when", "wrong", "problem"),
    [
        ("2026-03-11", ["2026-03-11"], "legacy_time_unknown"),
        ("2026-03-01", [], ""),
        # Between the one of the 10th and the one of the 12th.
        (None, ["2026-03-10", "2026-03-11", "2026-03-12"], "legacy_register_unreadable"),
    ],
)
def test_a_line_without_its_time_only_spoils_the_days_that_it_may_be_of(
    imported: Machine,
    source: Path,
    after: list[datetime],
    when: str | None,
    wrong: list[str],
    problem: str,
) -> None:
    week = [FIRST_DAY + timedelta(n) for n in range(7)]
    videos = {0: "faro", 2: "ola"}
    rehearse(imported, *(decision(day, videos.get(n)) for n, day in enumerate(week)))
    publish(source, week[0], "faro")
    add_record(source, "duda", **({} if when is None else {"fecha": when}))
    publish(source, week[2], "ola")

    document = imported.ok(*report(source))

    found = days(document)
    assert [d for d in found if found[d]["status"] == "incomplete"] == wrong
    assert all(found[d]["problems"] == [problem] for d in wrong)


def test_a_broken_line_of_the_register_is_a_doubt(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    queue.change(source, queue.REGISTER, lambda r: [*r, "roto"])

    document = imported.ok(*report(source))

    assert days(document)[str(FIRST_DAY)]["problems"] == ["legacy_register_unreadable"]
    assert "LEGACY_REGISTER_UNREADABLE" in [w["code"] for w in document["warnings"]]


@pytest.mark.parametrize("name", [queue.REGISTER, queue.QUEUE])
def test_a_broken_file_of_the_old_system_stops_the_report(
    imported: Machine, source: Path, after: list[datetime], name: str
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    (source / name).write_text("{")

    refused(imported, 3, "LEGACY_SOURCE_INVALID", *report(source))


def test_the_folder_of_another_project_is_refused(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    imported.ok("project", "create", "otro", "--kind", "generated")
    args = [x if x != PROJECT else "otro" for x in report(source)]

    refused(imported, 3, "LEGACY_SOURCE_INVALID", *args)


def test_the_same_send_twice_in_the_register_is_one(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    at = f"{FIRST_DAY}T20:49:10+01:00"
    add_record(source, "faro", estado="enviado", enlace="", id="", fecha=at)
    publish(source, FIRST_DAY, "faro", contenedor="77")
    queue.change(source, queue.REGISTER, lambda r: [*r, r[-1]])

    day = one_day(imported, source)

    assert (day["status"], len(day["legacy"])) == ("clean", 1)


@pytest.mark.parametrize("state", ["enviado", "raro", None])
def test_only_what_is_known_to_be_out_is_certain(
    imported: Machine, source: Path, after: list[datetime], state: str | None
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", estado=state)

    assert one_day(imported, source)["problems"] == ["legacy_unconfirmed"]


def test_what_the_old_system_did_in_another_account_does_not_count(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro", cuenta="@otra.cuenta")
    queue.change(source, queue.QUEUE, lambda q: q[-1].update(cuenta="@otra.cuenta"))

    day = one_day(imported, source)

    assert (day["status"], day["legacy"]) == ("clean", [])


def test_a_day_is_explained_only_with_all_its_differences(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "ola", time="22:00:00")
    publish(source, FIRST_DAY, "sol", time="23:00:00")
    found = one_day(imported, source)["differences"]
    assert [d["kind"] for d in found] == ["video", "text", "time", "only_legacy"]
    assert len({d["id"] for d in found}) == 4

    for number, difference in enumerate(found):
        assert one_day(imported, source)["status"] == "different", number
        imported.ok(*report(source, "--explain", difference["id"], "--reason", "Correcto"))

    assert one_day(imported, source)["status"] == "explained"


def test_the_same_difference_of_another_day_has_another_name(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, *(decision(FIRST_DAY + timedelta(n), "faro") for n in range(2)))

    found = days(imported.ok(*report(source)))

    assert len({d["id"] for day in found.values() for d in day["differences"]}) == 2


def test_the_last_explanation_counts_whoever_gave_it(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    [difference] = one_day(imported, source)["differences"]
    older = {
        "schema_version": 1,
        "type": "explanation",
        "account_id": ACCOUNT,
        "day": str(FIRST_DAY),
        "difference_id": difference["id"],
        "reason": "Vieja",
        "actor": "agent",
        "explained_at": "2026-03-16T09:00:00+01:00",
    }
    rehearse(imported, older, name="202603-zzz.jsonl")
    rehearse(imported, older | {"account_id": "otra", "explained_at": "2026-03-18T09:00:00+01:00"})
    explain = ("--explain", difference["id"], "--reason", "Vieja", "--actor", "owner")

    assert imported.ok(*report(source, *explain))["data"]["changed"] is True
    assert imported.ok(*report(source, *explain))["data"]["changed"] is False

    [shown] = one_day(imported, source)["differences"]
    assert shown["explanation"]["actor"] == "owner"


def test_the_last_good_rehearsal_of_a_time_counts(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    last = decision(FIRST_DAY, "faro", decided_at=f"{FIRST_DAY}T20:45:00+01:00")
    # Written before in another machine, whose name comes later.
    first = decision(FIRST_DAY, "ola", impediments=[{"code": "x", "detail": ""}])
    rehearse(imported, last)
    rehearse(imported, first, name="202603-zzz.jsonl")
    publish(source, FIRST_DAY, "faro")

    day = one_day(imported, source)

    assert (day["status"], day["impediments"]) == ("clean", [])


def test_the_impediments_and_what_was_left_out_are_told(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    left = {"source": "diario/cola.json#2", "publication_id": None, "reasons": ["invalid_entry"]}
    line = decision(
        FIRST_DAY,
        "faro",
        publishes=False,
        impediments=[{"code": "store_paused", "detail": "PAUSE"}],
        left_out=[left],
    )
    rehearse(imported, line)

    day = one_day(imported, source)

    assert (day["mcc"], day["impediments"]) == ([], ["store_paused"])
    assert day["left_out"] == [left]


def test_a_text_with_a_key_is_not_shown_nor_taken_as_equal(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    key = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", text=f"Texto {key}")

    document = imported.ok(*report(source))

    assert key not in json.dumps(document)
    assert [d["kind"] for d in days(document)[str(FIRST_DAY)]["differences"]] == ["text"]


def test_the_register_is_read_in_the_zone_of_the_account(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro", time="00:10"))
    before = FIRST_DAY - timedelta(1)
    publish(source, FIRST_DAY, "faro", fecha=f"{before}T23:11:00Z")

    assert one_day(imported, source, ("00:10",))["status"] == "clean"


def test_a_day_that_does_not_exist_is_not_a_line(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None) | {"day": "2026-13-45"})

    refused(imported, 3, "MANIFEST_INVALID", *report(source))


@pytest.mark.parametrize("when", ["2026-03-10", None, "sin ficha"])
def test_whatever_the_old_queue_gives_for_published_is_never_silent(
    imported: Machine, source: Path, after: list[datetime], when: str | None
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro")
    queue.change(source, queue.REGISTER, lambda r: r[:-1])
    change = {"ficha": None} if when == "sin ficha" else {"cuando": when}
    queue.change(source, queue.QUEUE, lambda q: q[-1].update(change))

    day = one_day(imported, source)

    assert (day["status"], day["problems"]) == ("incomplete", ["legacy_register_contradicted"])


def test_the_same_file_with_another_link_is_another_publication(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro")
    changes = {"fecha": "2026-03-01T20:49:00+01:00", "enlace": URL.format("otro")}
    queue.change(source, queue.REGISTER, lambda r: r[-1].update(changes))

    assert one_day(imported, source)["problems"] == ["legacy_register_contradicted"]


def test_without_a_link_the_file_tells_what_is_recorded_and_its_text(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro", enlace="")

    assert one_day(imported, source)["status"] == "clean"


def test_what_went_out_late_and_is_not_in_the_register_leaves_no_later_day_clean(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    """The queue says when it was due, which may be the day before."""
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro")
    queue.change(source, queue.REGISTER, lambda r: r[:-1])
    queue.change(source, queue.QUEUE, lambda q: q[-1].update(cuando="2026-03-09T20:45:00+01:00"))

    assert one_day(imported, source)["problems"] == ["legacy_register_contradicted"]

    # One of long ago says nothing of this day.
    queue.change(source, queue.QUEUE, lambda q: q[-1].update(cuando="2026-03-02T20:45:00+01:00"))
    assert one_day(imported, source)["status"] == "clean"


def test_a_line_of_before_does_not_record_the_same_file_without_its_link(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro", enlace="")
    earlier = {"fecha": "2026-03-01T20:49:00+01:00"}
    queue.change(source, queue.REGISTER, lambda r: r[-1].update(earlier))

    assert one_day(imported, source)["problems"] == ["legacy_register_contradicted"]


@pytest.mark.parametrize(
    ("changes", "problems"),
    [
        ({"enlace": ["raro"]}, ["legacy_register_contradicted"]),
        ({"enlace": {"a": 1}}, ["legacy_register_contradicted"]),
        ({"cuenta": "@otra"}, []),
    ],
)
def test_a_line_of_the_queue_that_cannot_be_read_only_counts_if_it_is_of_the_account(
    imported: Machine,
    source: Path,
    after: list[datetime],
    changes: dict[str, Any],
    problems: list[str],
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    publish(source, FIRST_DAY, "faro")
    queue.change(source, queue.REGISTER, lambda r: r[:-1])
    queue.change(source, queue.QUEUE, lambda q: q[-1].update(ficha=None, **changes))

    assert one_day(imported, source)["problems"] == problems


def test_with_two_entries_of_the_queue_the_text_is_not_guessed(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "faro")
    queue.change(source, queue.QUEUE, lambda q: [*q, q[-1]])

    [found] = one_day(imported, source)["differences"]

    assert (found["kind"], found["legacy"]["text"]) == ("text", None)


def test_a_date_out_of_order_bounds_nothing(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, None))
    add_record(source, "uno", fecha="2027-03-01T20:49:00+01:00")
    add_record(source, "duda")
    add_record(source, "dos", fecha="2026-03-13T20:49:00+01:00")

    assert one_day(imported, source)["problems"] == ["legacy_register_unreadable"]


def test_a_doubtful_send_of_another_file_stays_a_doubt(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro"))
    at = f"{FIRST_DAY}T20:49:10+01:00"
    add_record(source, "ola", estado="enviado", fecha=at)
    publish(source, FIRST_DAY, "faro", contenedor="77")

    assert one_day(imported, source)["problems"] == ["legacy_unconfirmed"]


def test_another_video_in_between_is_not_a_repetition(
    imported: Machine, source: Path, after: list[datetime]
) -> None:
    rehearse(imported, decision(FIRST_DAY, "faro", time="09:39"), decision(FIRST_DAY, "faro"))
    publish(source, FIRST_DAY, "ola", time="09:40:00")

    day = one_day(imported, source, ("09:39", "20:48"))

    assert "repeated" not in [d["kind"] for d in day["differences"]]
