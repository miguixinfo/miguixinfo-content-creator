"""E03-REQ-10, INV-11 and INV-13.5: `mcc brain grade`."""

import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from mcc.brain.adapters.outbound.cards import CardFiles
from mcc.workspace.api import project_videos
from tests.support.brain import Sandbox, sandbox, snapshot

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
TODAY = date(2026, 6, 15)
ACCOUNT = "instagram-viajera"
BODY = "Cuerpo de la ficha.\r\n\n---\nsin tocar   \n"
# Built in two pieces so that the repository scanner does not take the fixture for a real one.
SECRET = "ghp_" + "Ab3dEf6hIj9lMn2pQr5tUv8x"


@pytest.fixture
def box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Sandbox:
    monkeypatch.setattr("mcc.brain.wiring._now", lambda: NOW)
    monkeypatch.setattr("mcc.brain.wiring._today", lambda: TODAY)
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
    order = ["brain", "new", "learning", "gancho", "--project", "viajes", "--niche", "faros"]
    assert box.run(*order, "--platform", "instagram", "--summary", "Inventado.")[0] == 0
    path = card_path(box)
    header = path.read_text(encoding="utf-8").split("\n---\n")[0]
    path.write_bytes(f"{header}\n---\n{BODY}".encode())
    return box


def card_path(box: Sandbox, project: str = "viajes") -> Path:
    return box.brain(project) / "learnings" / "gancho.md"


def videos(
    box: Sandbox,
    hook: str,
    count: int,
    views: int,
    *,
    batch: str = "a",
    project: str = "viajes",
    account: str = ACCOUNT,
    length: str = "short",
) -> list[Path]:
    made = []
    for number in range(count):
        slug = f"{hook}-{batch}-{number}"
        order = ["video", "create", slug, "--project", project, "--date", "20260301"]
        exit_code, document = box.run(*order, "--length-class", length)
        assert exit_code == 0, document
        folder = box.store / "projects" / project / "videos" / f"20260301-{slug}"
        manifest = json.loads((folder / "video.json").read_text(encoding="utf-8"))
        manifest["legacy"] = {"hook": hook}
        (folder / "video.json").write_text(json.dumps(manifest), encoding="utf-8")
        measure = {
            "source": "inventada",
            "fetched_at": "2026-03-08T00:00:00+01:00",
            "age_days": 7,
            "views": views,
        }
        (folder / "metrics").mkdir()
        (folder / "metrics" / f"{account}.jsonl").write_text(json.dumps(measure), encoding="utf-8")
        made.append(folder)
    return made


def both(box: Sandbox, count: int, best: int = 150, other: int = 100, batch: str = "a") -> None:
    videos(box, "pregunta", count, best, batch=batch)
    videos(box, "dato", count, other, batch=batch)


def grade(box: Sandbox, to: str, *more: str, project: str = "viajes") -> tuple[int, Any]:
    order = ["brain", "grade", "gancho", "--project", project, "--to", to]
    if to != "hipotesis":
        order += ["--field", "hook", "--better", "pregunta", "--than", "dato"]
        order += ["--length-class", "short"]
    return box.run(*order, *more)


def header(box: Sandbox) -> dict[str, Any]:
    text = card_path(box).read_bytes().decode()
    return dict(CardFiles().parse(text.encode()).header)


def events(box: Sandbox) -> list[dict[str, Any]]:
    folder = box.store / "projects" / "viajes" / "events"
    lines = [
        json.loads(line)
        for path in sorted(folder.glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    return [line for line in lines if line["type"] == "learning.graded"]


def test_four_videos_per_option_say_how_many_are_missing(box: Sandbox) -> None:
    both(box, 4)
    before = snapshot(box.store)

    exit_code, document = grade(box, "indicio")

    assert (exit_code, document["command"]) == (3, "brain grade"), document
    error = document["error"]
    assert error["code"] == "THRESHOLD_NOT_MET"
    assert error["details"]["reason"] == "too_few_videos"
    assert error["details"]["missing"] == {"better": 1, "than": 1}
    assert "1" in error["message"]
    assert snapshot(box.store) == before


def test_an_accepted_change_keeps_its_proof_body_and_one_event(box: Sandbox) -> None:
    both(box, 5)
    old = header(box)

    exit_code, document = grade(box, "indicio", "--actor", "owner", "--reason", "Toca.")

    assert exit_code == 0, document
    data = document["data"]
    assert (data["changed"], data["from"], data["status"]) == (True, "hipotesis", "indicio")
    new = header(box)
    assert new == old | {"status": "indicio", "evidence": new["evidence"]}
    (entry,) = new["evidence"]
    assert entry == data["evidence"]
    assert {k: v for k, v in entry.items() if k not in ("better", "than")} == {
        "date": "2026-06-15",
        "from": "hipotesis",
        "to": "indicio",
        "actor": "owner",
        "reason": "Toca.",
        "project_id": "viajes",
        "platform": "instagram",
        "niche": "faros",
        "field": "hook",
        "metric": "views",
        "length_class": "short",
    }
    assert [
        (entry[s]["value"], entry[s]["median"], entry[s]["count"]) for s in ("better", "than")
    ] == [("pregunta", 150, 5), ("dato", 100, 5)]
    assert len(set(entry["better"]["videos"] + entry["than"]["videos"])) == 10
    assert card_path(box).read_bytes().endswith(f"---\n{BODY}".encode())
    (event,) = events(box)
    assert (event["subject_id"], event["from"], event["to"], event["actor"], event["reason"]) == (
        "gancho",
        "hipotesis",
        "indicio",
        "owner",
        "Toca.",
    )

    before = snapshot(box.store)
    exit_code, document = grade(box, "indicio")

    assert (exit_code, document["data"]["changed"]) == (0, False), document
    assert snapshot(box.store) == before


def test_probado_needs_a_new_batch(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0
    both(box, 4, batch="b")

    exit_code, document = grade(box, "probado")

    assert exit_code == 3
    assert document["error"]["details"]["missing"] == {"better": 1, "than": 1}

    both(box, 1, batch="c")
    first = header(box)["evidence"][0]
    exit_code, document = grade(box, "probado")

    assert exit_code == 0, document
    evidence = header(box)["evidence"]
    assert evidence[0] == first
    entry = evidence[1]
    assert (entry["better"]["count"], entry["new"]["better"]["count"]) == (10, 5)
    used = set(first["better"]["videos"] + first["than"]["videos"])
    assert not used & set(entry["new"]["better"]["videos"] + entry["new"]["than"]["videos"])
    assert len(events(box)) == 2


def test_probado_is_refused_when_the_new_batch_has_no_advantage(box: Sandbox) -> None:
    # The total keeps the advantage thanks to the first batch; the new one does not.
    both(box, 5, best=300)
    assert grade(box, "indicio")[0] == 0
    videos(box, "pregunta", 5, 100, batch="b")
    videos(box, "dato", 5, 100, batch="b")

    exit_code, document = grade(box, "probado")

    assert (exit_code, document["error"]["details"]["reason"]) == (3, "no_advantage")


@pytest.mark.parametrize(
    "change",
    [
        ("--metric", "likes"),
        ("--length-class", "largo"),
        ("--field", "format"),
        ("--better", "dato", "--than", "pregunta"),
    ],
)
def test_the_next_grade_compares_the_same(box: Sandbox, change: tuple[str, ...]) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0
    before = snapshot(box.store)

    for target in ("probado", "descartado"):
        exit_code, document = grade(box, target, *change)
        assert (exit_code, document["error"]["details"]["reason"]) == (3, "different_comparison")
    # Asking again for the grade it has, about something else, is not a repetition.
    assert grade(box, "indicio", *change)[0] == 5
    assert snapshot(box.store) == before


@pytest.mark.parametrize(("best", "expected"), [(100, 0), (200, 3)])
def test_descartado(box: Sandbox, best: int, expected: int) -> None:
    both(box, 5, best=best)

    exit_code, document = grade(box, "descartado")

    assert exit_code == expected, document
    if expected:
        assert document["error"]["details"]["reason"] == "advantage_holds"
    assert header(box)["status"] == ("hipotesis" if expected else "descartado")


def test_back_to_hypothesis_takes_a_reason_and_no_data(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0

    assert grade(box, "hipotesis")[0] == 2
    assert grade(box, "hipotesis", "--reason", "  ")[0] == 2
    exit_code, document = grade(box, "hipotesis", "--reason", "Cambió la red.")

    assert exit_code == 0, document
    new = header(box)
    assert (new["status"], len(new["evidence"])) == ("hipotesis", 2)
    assert new["evidence"][1] == {
        "date": "2026-06-15",
        "from": "indicio",
        "to": "hipotesis",
        "actor": "agent",
        "reason": "Cambió la red.",
        "project_id": "viajes",
        "platform": "instagram",
        "niche": "faros",
    }
    assert grade(box, "hipotesis", "--reason", "Otra.")[1]["data"]["changed"] is False


@pytest.mark.parametrize(
    "order",
    [
        ("--field", "hook"),
        ("--field", "hook", "--better", "a", "--than", "a", "--length-class", "short"),
        ("--field", "hook", "--better", "a", "--than", "b"),
        ("--field", "hook", "--better", " ", "--than", "b", "--length-class", "short"),
    ],
)
def test_incomplete_orders_are_usage_errors(box: Sandbox, order: tuple[str, ...]) -> None:
    base = ("brain", "grade", "gancho", "--project", "viajes", "--to", "indicio")

    assert box.run(*base, *order)[0] == 2


def test_a_jump_says_where_one_may_go(box: Sandbox) -> None:
    both(box, 20)

    exit_code, document = grade(box, "probado")

    assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    assert document["error"]["details"]["targets"] == ["indicio", "descartado"]


def test_unreadable_data_refuses_the_change(box: Sandbox) -> None:
    both(box, 5)
    (folder,) = videos(box, "otro", 1, 5)
    (folder / "metrics" / f"{ACCOUNT}.jsonl").write_text("{roto", encoding="utf-8")
    before = snapshot(box.store)

    exit_code, document = grade(box, "indicio")

    assert exit_code == 3
    details = document["error"]["details"]
    assert details["reason"] == "incomplete_data"
    assert [e["reason"] for e in details["excluded"]] == ["unreadable_line"]
    assert snapshot(box.store) == before


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ([("platform: instagram", "platform: null")], "no_platform"),
        ([("niche: faros", "niche: puentes")], "other_niche"),
    ],
)
def test_the_scope_of_the_learning_rules_what_counts(
    box: Sandbox, changes: list[tuple[str, str]], reason: str
) -> None:
    both(box, 5)
    path = card_path(box)
    for old, new in changes:
        path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))

    exit_code, document = grade(box, "indicio")

    assert (exit_code, document["error"]["details"]["reason"]) == (3, reason)


def test_a_project_without_niche_has_no_evidence(box: Sandbox) -> None:
    manifest = box.store / "projects" / "viajes" / "project.yaml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("niche: faros", "niche: null"), encoding="utf-8")

    exit_code, document = grade(box, "indicio")

    assert (exit_code, document["error"]["details"]["reason"]) == (3, "no_niche")


def test_only_the_videos_of_the_project_and_network_of_the_learning(box: Sandbox) -> None:
    both(box, 4)
    for project, account in (("astro", "instagram-cielo"), ("viajes", "youtube-viajera")):
        for hook, views in (("pregunta", 150), ("dato", 100)):
            videos(box, hook, 5, views, batch=account, project=project, account=account)
    videos(box, "pregunta", 1, 150, batch="largo", length="largo")

    exit_code, document = grade(box, "indicio")

    assert exit_code == 3, document
    assert document["error"]["details"]["missing"] == {"better": 1, "than": 1}


def by_hand(box: Sandbox, status: str = "probado") -> None:
    path = card_path(box)
    path.write_bytes(path.read_bytes().replace(b"status: hipotesis", f"status: {status}".encode()))


def test_a_grade_written_by_hand_is_a_hypothesis_everywhere(box: Sandbox) -> None:
    by_hand(box)

    exit_code, context = box.run("brain", "context", "--project", "viajes")
    assert exit_code == 0
    (found,) = [i for i in context["data"]["items"] if i["id"] == "gancho"]
    assert (found["status"], found["declared_status"]) == ("hipotesis", "probado")
    assert [w["code"] for w in context["warnings"]].count("UNBACKED_GRADE") == 1

    exit_code, index = box.run("brain", "index", "--project", "viajes")
    assert exit_code == 0
    (item,) = index["data"]["items"]
    assert (item["status"], item["declared_status"]) == ("hipotesis", "probado")
    assert "UNBACKED_GRADE" in [w["code"] for w in index["warnings"]]
    written = (box.brain("viajes") / "INDEX.md").read_text(encoding="utf-8")
    assert "| hipotesis |" in written
    assert "declarado probado, sin pruebas" in written

    order = ["brain", "new", "learning", "gancho", "--project", "viajes", "--niche", "faros"]
    again = box.run(*order, "--platform", "instagram", "--summary", "Inventado.")[1]
    assert again["data"]["card"]["status"] == "hipotesis"

    both(box, 20)
    assert grade(box, "descartado")[0] == 3
    exit_code, document = grade(box, "probado")
    assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION")

    exit_code, document = grade(box, "hipotesis", "--reason", "Sin pruebas.")
    assert (exit_code, document["data"]["changed"]) == (0, True), document
    assert header(box)["status"] == "hipotesis"


def test_a_graded_learning_keeps_its_grade_until_its_status_is_edited(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0

    def status() -> str:
        items = box.run("brain", "context", "--project", "viajes")[1]["data"]["items"]
        return next(str(i["status"]) for i in items if i["id"] == "gancho")

    assert status() == "indicio"
    assert (
        box.run("brain", "index", "--project", "viajes")[1]["data"]["items"][0]["status"]
        == "indicio"
    )
    path = card_path(box)
    path.write_bytes(path.read_bytes().replace(b"status: indicio", b"status: probado"))
    assert status() == "hipotesis"


def test_dry_run_writes_nothing(box: Sandbox) -> None:
    both(box, 5)
    before = snapshot(box.store)

    exit_code, document = grade(box, "indicio", "--dry-run")

    assert exit_code == 0, document
    assert document["data"]["changed"] is False
    assert document["data"]["plan"] == {"writes": ["projects/viajes/brain/learnings/gancho.md"]}
    assert document["data"]["evidence"]["to"] == "indicio"
    assert snapshot(box.store) == before


def test_an_edit_during_the_order_is_kept(box: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    both(box, 5)

    def edit_meanwhile(project_id: str) -> Any:
        path = card_path(box)
        path.write_bytes(path.read_bytes() + b"Editado.\n")
        return project_videos(project_id)

    monkeypatch.setattr("mcc.brain.wiring.project_videos", edit_meanwhile)

    exit_code, document = grade(box, "indicio")

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert card_path(box).read_bytes().endswith(b"Editado.\n")
    assert header(box)["status"] == "hipotesis"
    assert events(box) == []


@pytest.mark.parametrize(("state", "expected"), [("pause", 0), ("archive", 5)])
def test_a_paused_project_grades_and_an_archived_one_does_not(
    box: Sandbox, state: str, expected: int
) -> None:
    both(box, 5)
    assert box.run("project", state, "viajes")[0] == 0

    assert grade(box, "indicio")[0] == expected


def test_what_is_not_there_or_looks_like_a_credential(box: Sandbox) -> None:
    order = ["brain", "grade", "otro", "--project", "viajes", "--to", "hipotesis"]
    exit_code, document = box.run(*order, "--reason", "x")
    assert (exit_code, document["error"]["code"]) == (4, "LEARNING_NOT_FOUND")

    order[2] = "../gancho"
    assert box.run(*order, "--reason", "x")[0] == 3

    by_hand(box)
    before = snapshot(box.store)
    for more in (["--reason", SECRET], ["--reason", "dos\nlíneas"]):
        exit_code, document = grade(box, "hipotesis", *more)
        assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")
        assert SECRET not in json.dumps(document)
    exit_code, document = grade(box, "indicio", "--better", SECRET)
    assert exit_code == 3
    assert SECRET not in json.dumps(document)
    assert snapshot(box.store) == before


def test_evidence_only_goes_on_learnings_and_holds_valid_figures(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0
    path = card_path(box)
    text = path.read_bytes()

    for old, new in ((b"median: 150", b"median: .nan"), (b"median: 100", b"median: -1")):
        path.write_bytes(text.replace(old, new))
        exit_code, document = box.run("brain", "index", "--project", "viajes")
        assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID")

    method = box.brain("viajes") / "voice.md"
    method.write_bytes(
        text.replace(b"status: indicio", b"status: por-decidir").split(b"scope:")[0]
        + b"evidence: []\n---\n"
    )
    exit_code, document = box.run("brain", "index", "--project", "viajes")
    assert "evidence" in [i["field"] for i in document["data"]["invalid"]]


def tamper(box: Sandbox, change: Any) -> None:
    """Edit the header as a person could, leaving the rest of the card."""
    path = card_path(box)
    parsed = CardFiles().parse(path.read_bytes())
    new = dict(parsed.header)
    change(new)
    path.write_bytes(CardFiles().render(new, parsed.body))


def seen(box: Sandbox) -> tuple[str, list[str]]:
    """The grade that `context` and `index` give, and their warnings about it."""
    found = []
    messages = []
    for order in ("context", "index"):
        exit_code, document = box.run("brain", order, "--project", "viajes")
        assert exit_code == 0, document
        items = document["data"]["items"]
        found += [i["status"] for i in items if i["path"].endswith("gancho.md")]
        messages += [w["message"] for w in document["warnings"] if w["code"] == "UNBACKED_GRADE"]
    assert len(set(found)) == 1
    return found[0], messages


def test_an_incomplete_proof_is_named_and_never_crashes(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0
    tamper(box, lambda h: h["evidence"][0].pop("field"))

    status, messages = seen(box)
    assert (status, len(messages)) == ("hipotesis", 2)
    before = snapshot(box.store)
    for target in ("indicio", "probado", "descartado"):
        exit_code, document = grade(box, target)
        assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID"), document
        assert document["error"]["details"]["field"] == "evidence.0.field"
    assert snapshot(box.store) == before

    assert grade(box, "hipotesis", "--reason", "Prueba rota.")[0] == 0
    assert grade(box, "indicio")[0] == 0
    assert seen(box) == ("indicio", [])


def test_a_proof_with_a_video_that_is_not_there_does_not_count(box: Sandbox) -> None:
    both(box, 5)
    (extra,) = videos(box, "pregunta", 1, 150, batch="extra")
    assert grade(box, "indicio")[0] == 0
    assert seen(box) == ("indicio", [])

    shutil.rmtree(extra)

    status, messages = seen(box)
    assert status == "hipotesis"
    assert len(messages) == 2
    assert all("evidence_video_missing" in message for message in messages)
    order = ["brain", "new", "learning", "gancho", "--project", "viajes", "--niche", "faros"]
    again = box.run(*order, "--platform", "instagram", "--summary", "Inventado.")[1]
    assert again["data"]["card"]["status"] == "hipotesis"
    exit_code, document = grade(box, "probado")
    assert (exit_code, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    # The videos that are left still give the grade: a new proof replaces the old one.
    videos(box, "pregunta", 1, 150, batch="otra")
    assert grade(box, "indicio")[0] == 0
    assert seen(box) == ("indicio", [])


def test_the_learnings_of_another_project_need_their_videos(box: Sandbox) -> None:
    both(box, 5)
    assert grade(box, "indicio")[0] == 0

    def foreign() -> str:
        items = box.run("brain", "context", "--project", "astro")[1]["data"]["items"]
        return next(str(i["status"]) for i in items if i["path"].endswith("gancho.md"))

    assert foreign() == "indicio"
    shutil.rmtree(box.store / "projects" / "viajes" / "videos" / "20260301-dato-a-0")
    assert foreign() == "hipotesis"


@pytest.mark.parametrize("option", ["--better", "--than"])
def test_the_videos_without_annotation_are_no_option(box: Sandbox, option: str) -> None:
    both(box, 5)
    before = snapshot(box.store)

    exit_code, document = grade(box, "indicio", option, "(sin anotar)")

    assert (exit_code, document["error"]["code"]) == (3, "CARD_INVALID"), document
    assert document["error"]["details"]["field"] == option.removeprefix("--")
    assert snapshot(box.store) == before


def test_a_discarded_claim_cannot_be_proven_the_other_way_round(box: Sandbox) -> None:
    both(box, 5, best=100)
    assert grade(box, "descartado")[0] == 0
    (entry,) = header(box)["evidence"]
    assert (entry["better"]["value"], entry["than"]["value"]) == ("pregunta", "dato")
    assert grade(box, "hipotesis", "--reason", "Otra vez.")[0] == 0
    videos(box, "dato", 5, 900, batch="b")
    before = snapshot(box.store)

    exit_code, document = grade(box, "indicio", "--better", "dato", "--than", "pregunta")

    assert (exit_code, document["error"]["details"]["reason"]) == (3, "swapped_claim")
    assert snapshot(box.store) == before
