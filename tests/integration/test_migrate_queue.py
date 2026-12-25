"""Story 5.7: `migrate legacy` brings the queue, what was published and the spare video.

E05-REQ-01 and 01.1 to 01.11, INV-6, 6.9, 7, 7.7, 7.8, 11 and 13. The source is synthetic.
"""

import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import jsonschema
import pytest

from mcc.migration import wiring
from mcc.publishing.adapters.outbound.documents import JsonPublications
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound import manifests
from mcc.workspace.api import send_permission
from mcc.workspace.domain.approval import decided_by_publication
from tests.integration import test_migrate_legacy as base
from tests.support import legacy as old
from tests.support.contracts import load
from tests.support.video_files import make

Machine = base.Machine
machine = base.machine
tree = base.tree
PROJECT, ACCOUNT = base.PROJECT, base.ACCOUNT
command, run, stats = base.command, base.run, base.stats

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 3, 3, 12, 0, tzinfo=UTC)
FIRST = "2026-03-01-primero"
SECOND = "2026-03-02-segundo"
WINTER = "2026-03-04-invierno"
SUMMER = "2026-03-30-verano"
RESERVE = "reserva-faro"
URLS = {
    FIRST: "https://www.instagram.com/reel/PRIMEROaaa/",
    SECOND: "https://www.instagram.com/reel/SEGUNDObbb/",
}
QUEUE = "diario/cola.json"
REGISTER = "publicacion/publicados-instagram.json"
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """The clock of the import, which a test may move."""
    at = [NOW]
    monkeypatch.setattr(wiring, "_now", lambda: at[0])
    return at


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    """Small real videos, one for each card, and one that is far too short."""
    folder = tmp_path_factory.mktemp("media")
    sizes = {FIRST: 20, SECOND: 21, WINTER: 22, SUMMER: 23, RESERVE: 24, "short": 10}
    return {
        name: make(folder / f"{name}.mp4", frames=frames, fps=5).read_bytes()
        for name, frames in sizes.items()
    }


def line(stem: str, **more: Any) -> dict[str, Any]:
    return {
        "cuando": f"{stem[:10]}T13:10",
        "video": f"diario/{stem}.mp4",
        "texto": f"publicacion/textos/{stem}.txt",
        "ficha": stem,
    } | more


def record(root: Path, stem: str, number: str, **more: Any) -> dict[str, Any]:
    return {
        "huella": old.sha256(root / "diario" / f"{stem}.mp4"),
        "archivo": f"{stem}.mp4",
        "contenedor": f"1{number}",
        "estado": "publicado",
        "id": number,
        "enlace": URLS.get(stem, f"https://www.instagram.com/reel/{number}abcde/"),
        "fecha": f"{stem[:10]}T13:11:00",
    } | more


@pytest.fixture
def source(tmp_path: Path, media: dict[str, bytes]) -> Path:
    """Two published, two waiting (winter and summer time) and the spare video."""
    root = tmp_path / "antigua"
    old.write(root, "diario/RUTINA.md", old.ROUTINE)
    old.write(root, "estudio/videos/1.json", {"titulo": "guion"})
    for stem in (FIRST, SECOND, WINTER, SUMMER, RESERVE):
        old.write(root, f"diario/{stem}.mp4", media[stem])
        old.write(root, f"publicacion/textos/{stem}.txt", f"Texto de {stem} #uno\n")
    for stem in (FIRST, SECOND, WINTER, SUMMER):
        card = old.card(stem, url=URLS.get(stem, ""), publicado=stem[:10])
        old.write(root, f"cerebro/videos/{stem}.json", card)
    queue = [line(FIRST, enlace=URLS[FIRST]), line(SECOND, enlace=URLS[SECOND])]
    old.write(root, QUEUE, [*queue, line(WINTER), line(SUMMER)])
    old.write(root, REGISTER, [record(root, FIRST, "501"), record(root, SECOND, "502")])
    return root


def change(root: Path, name: str, edit: Any) -> None:
    content = json.loads((root / name).read_text("utf-8"))
    old.write(root, name, edit(content) or content)


def folder(m: Machine, stem: str) -> Path:
    if stem == RESERVE:
        found = list((m.folder(PROJECT) / "videos").glob(f"*-{RESERVE}"))
        assert len(found) == 1
        return found[0]
    return m.folder(PROJECT) / "videos" / f"{stem[:10].replace('-', '')}-{stem[11:]}"


def path(m: Machine, stem: str) -> Path:
    return folder(m, stem) / "publications" / f"{ACCOUNT}.json"


def publication(m: Machine, stem: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path(m, stem).read_text("utf-8"))
    jsonschema.validate(document, load("publication.schema.json"))
    JsonPublications().parse("p", path(m, stem).read_bytes())
    return document


def entry(data: dict[str, Any], stem: str) -> dict[str, Any]:
    found = [e for e in data["publications"] if Path(e["source"]).stem == stem]
    assert len(found) == 1, data["publications"]
    result: dict[str, Any] = found[0]
    return result


def video_id(m: Machine, stem: str) -> str:
    return str(json.loads((folder(m, stem) / "video.json").read_text("utf-8"))["id"])


def schedule(m: Machine, stem: str, at: str = "2027-01-10T10:00+01:00") -> list[str]:
    args = ["publish", "schedule", video_id(m, stem), "--project", PROJECT]
    return [*args, "--account", ACCOUNT, "--at", at]


# E05-REQ-01 and 01.1.


def test_the_published_ones_keep_their_fingerprint_link_and_date(
    machine: Machine, source: Path
) -> None:
    data = run(machine, source)

    assert data["ready"] is True
    assert data["without_publication"] == []
    for stem, number in ((FIRST, "501"), (SECOND, "502")):
        document = publication(machine, stem)
        assert (document["status"], document["imported"]) == ("published", True)
        assert document["sha256"] == old.sha256(source / "diario" / f"{stem}.mp4")
        assert (document["post_id"], document["url"]) == (number, URLS[stem])
        assert document["published_at"] == f"{stem[:10]}T13:11:00+01:00"
        assert document["caption"] == f"Texto de {stem} #uno"
        assert document["attempts"] == []
        video = json.loads((folder(machine, stem) / "video.json").read_text("utf-8"))
        assert document["render_id"] == video["renders"][0]["render_id"]
        assert entry(data, stem)["outcome"] == "created"
    types = [e["type"] for e in machine.events(PROJECT)]
    assert types.count("publication.imported") == 5
    account = base.read(machine.store / "accounts" / ACCOUNT / "account.yaml")
    assert account["publishing"]["enabled"] is False


# E05-REQ-01.2.


def test_a_doubtful_send_stays_doubtful_and_nothing_sends_it(
    machine: Machine, source: Path
) -> None:
    change(source, QUEUE, lambda q: q[0].pop("enlace") and None)
    change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))
    change(source, REGISTER, lambda r: r[0].update(estado="enviado", enlace="", id=""))

    data = run(machine, source)

    document = publication(machine, FIRST)
    assert document["status"] == "publishing"
    [attempt] = document["attempts"]
    assert (attempt["outcome"], attempt["remote_handle"]) == ("unknown", "1501")
    assert document["post_id"] is document["published_at"] is None
    assert entry(data, FIRST)["status"] == "publishing"
    refused = machine.run(*schedule(machine, FIRST))
    assert (refused[0], refused[1]["error"]["code"]) == (5, "ALREADY_PUBLISHED")


def test_a_register_line_in_an_unknown_state_counts_as_doubtful(
    machine: Machine, source: Path
) -> None:
    change(source, QUEUE, lambda q: q[0].pop("enlace") and None)
    change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))
    change(source, REGISTER, lambda r: r[0].pop("estado") and None)

    data = run(machine, source)

    assert publication(machine, FIRST)["status"] == "publishing"
    assert "unknown_register_state" in entry(data, FIRST)["reasons"]


# E05-REQ-01.3.


def test_what_waits_is_scheduled_with_its_text_in_the_zone_of_the_account(
    machine: Machine, source: Path
) -> None:
    run(machine, source)

    winter, summer = publication(machine, WINTER), publication(machine, SUMMER)
    assert winter["scheduled_at"] == "2026-03-04T13:10:00+01:00"
    assert summer["scheduled_at"] == "2026-03-30T13:10:00+02:00"
    for stem, document in ((WINTER, winter), (SUMMER, summer)):
        assert (document["status"], document["imported"]) == ("scheduled", False)
        assert document["caption"] == f"Texto de {stem} #uno"
        assert document["ai_label"] is True
        assert document["post_id"] is None
    # Never sendable by itself: the account is off and no quality control is on record.
    permission = send_permission(PROJECT, video_id(machine, WINTER), ACCOUNT)
    assert {"account_disabled", "quality_not_passed"} <= permission.codes


def test_the_hour_that_october_repeats_is_the_first(machine: Machine, source: Path) -> None:
    change(source, QUEUE, lambda q: q[2].update(cuando="2026-10-25T02:30"))

    run(machine, source)

    assert publication(machine, WINTER)["scheduled_at"] == "2026-10-25T02:30:00+02:00"


# E05-REQ-01.4.


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("no_text", "missing_text"),
        ("long_text", "limit:caption_length"),
        ("late", "expired"),
        ("short_video", "limit:duration"),
        ("no_time", "missing_time"),
        ("skipped_hour", "invalid_time"),
        ("twice", "conflicting_queue_entries"),
        ("secret", "text_not_storable"),
        ("outside", "text_outside_source"),
    ],
)
def test_a_pending_one_that_cannot_go_out_stays_a_draft_and_says_why(
    machine: Machine, source: Path, media: dict[str, bytes], case: str, reason: str
) -> None:
    text = source / "publicacion" / "textos" / f"{WINTER}.txt"
    if case == "no_text":
        text.unlink()
    elif case == "long_text":
        text.write_text("a" * 2201, "utf-8")
    elif case == "secret":
        text.write_text(f"Clave {SECRET}", "utf-8")
    elif case == "short_video":
        (source / "diario" / f"{WINTER}.mp4").write_bytes(media["short"])
    elif case == "twice":
        change(source, QUEUE, lambda q: q.append(line(WINTER, cuando="2026-03-06T10:00")))
    else:
        more = {
            "late": {"cuando": "2026-03-02T15:59"},
            "no_time": {"cuando": None},
            "skipped_hour": {"cuando": "2026-03-29T02:30"},
            "outside": {"texto": "../fuera.txt"},
        }[case]
        change(source, QUEUE, lambda q: q[2].update(more))

    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["status"], document["scheduled_at"]) == ("draft", None)
    assert reason in entry(data, WINTER)["reasons"]
    assert publication(machine, SUMMER)["status"] == "scheduled"
    assert SECRET not in json.dumps(data) + base.everything(machine.store)
    assert run(machine, source)["changed"] is False


def test_exactly_twenty_hours_late_is_still_scheduled(machine: Machine, source: Path) -> None:
    change(source, QUEUE, lambda q: q[2].update(cuando="2026-03-02T17:00"))

    run(machine, source)

    assert publication(machine, WINTER)["status"] == "scheduled"


def test_without_its_file_it_stays_a_draft_with_nothing_to_send(
    machine: Machine, source: Path
) -> None:
    (source / "diario" / f"{WINTER}.mp4").unlink()

    planned = run(machine, source, "--dry-run")
    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["status"], document["scheduled_at"]) == ("draft", None)
    assert document["render_id"] is document["sha256"] is None
    assert (document["imported"], document["caption"]) == (False, f"Texto de {WINTER} #uno")
    for report in (planned, data):
        assert "no_video_file" in entry(report, WINTER)["reasons"]
        assert entry(report, WINTER)["status"] == "draft"
        assert report["ready"] is False
    assert data["without_publication"] == []
    assert run(machine, source)["changed"] is False
    for order in (
        schedule(machine, WINTER),
        ["publish", "preflight", *schedule(machine, WINTER)[2:-2]],
    ):
        code, answer = machine.run(*order)
        assert (code != 0, answer["ok"]) == (True, False)
    assert publication(machine, WINTER) == document


def test_a_queued_file_that_goes_missing_later_takes_the_hour_back(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    scheduled = publication(machine, WINTER)
    (source / "diario" / f"{WINTER}.mp4").unlink()

    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["status"], document["scheduled_at"]) == ("draft", None)
    # What it was of is not forgotten.
    assert document["sha256"] == scheduled["sha256"]
    assert (entry(data, WINTER)["outcome"], data["ready"]) == ("updated", False)


def test_a_changed_file_leaves_a_draft_and_is_not_ready(
    machine: Machine, source: Path, media: dict[str, bytes]
) -> None:
    run(machine, source)
    path(machine, WINTER).unlink()
    (source / "diario" / f"{WINTER}.mp4").write_bytes(media["short"])

    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["status"], document["sha256"]) == ("draft", None)
    assert "video_changed" in entry(data, WINTER)["reasons"]
    assert data["ready"] is False


@pytest.mark.parametrize(
    ("status", "digest", "valid"),
    [("draft", "ab" * 32, True), ("draft", None, False), ("scheduled", "ab" * 32, False)],
)
def test_only_an_imported_draft_may_say_no_file(
    machine: Machine, source: Path, status: str, digest: str | None, valid: bool
) -> None:
    run(machine, source)
    document = publication(machine, WINTER) | {
        "render_id": None,
        "sha256": None,
        "status": status,
        "legacy_digest": digest,
    }
    content = json.dumps(document).encode()

    if valid:
        JsonPublications().parse("p", content)
    else:
        with pytest.raises(CommandError):
            JsonPublications().parse("p", content)


def test_a_queued_video_with_a_card_that_cannot_be_named_is_not_ready(
    machine: Machine, source: Path
) -> None:
    old.write(source, "cerebro/videos/notas.json", old.card("notas"))
    change(source, QUEUE, lambda q: q.append(line(WINTER, ficha="notas")))

    result = machine.ok(*command(source))

    assert result["data"]["ready"] is False
    assert any(f"{QUEUE}#4: no_video_card" in w["message"] for w in result["warnings"])


def test_two_ids_for_one_video_are_named_and_neither_is_chosen(
    machine: Machine, source: Path
) -> None:
    change(source, REGISTER, lambda r: r.append(record(source, FIRST, "509")))

    data = run(machine, source)

    assert publication(machine, FIRST)["post_id"] is None
    assert "conflicting_post_ids" in entry(data, FIRST)["reasons"]


def test_the_old_note_is_overruled_only_by_a_send_on_record(machine: Machine, source: Path) -> None:
    run(machine, source)
    draft = publication(machine, WINTER)
    origin = f"instagram-{PROJECT}"

    assert decided_by_publication(draft, "otra", origin, draft["sha256"]) is None
    done = publication(machine, FIRST)
    assert decided_by_publication(done, "otra", origin, done["sha256"]) is False


def test_judging_by_the_register_skips_no_other_check_of_the_approval(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    manifest = folder(machine, WINTER) / "video.json"
    video = json.loads(manifest.read_text("utf-8"))
    video["legacy"]["publication"] = "published"
    # The approval rests on a grant that is not there.
    for approved in (video["approval"], video["decisions"][-1]):
        approved["authorization"] = approved["authorization"] | {"number": 99}
    manifest.write_text(json.dumps(video), "utf-8")
    attempt = {
        "attempt_id": "a1",
        "host_id": "h1",
        "started_at": "2026-03-05T13:10:00+01:00",
        "remote_handle": None,
        "commit_started_at": "2026-03-05T13:10:00+01:00",
        "outcome": "rejected",
        "error": "no",
    }
    failed = publication(machine, WINTER) | {"status": "failed", "attempts": [attempt]}
    path(machine, WINTER).write_text(json.dumps(failed), "utf-8")

    codes = send_permission(PROJECT, video["id"], ACCOUNT).codes

    assert "already_published" not in codes
    assert "no_standing_authorization" in codes


def test_the_same_file_is_never_scheduled_twice(
    machine: Machine, source: Path, media: dict[str, bytes]
) -> None:
    (source / "diario" / f"{SUMMER}.mp4").write_bytes(media[WINTER])
    (source / "diario" / f"{WINTER}.mp4").write_bytes(media[WINTER])

    data = run(machine, source)

    assert publication(machine, WINTER)["status"] == "scheduled"
    assert publication(machine, SUMMER)["status"] == "draft"
    assert "duplicate_file" in entry(data, SUMMER)["reasons"]
    assert run(machine, source)["changed"] is False


def test_a_pending_one_that_is_already_out_by_its_file_is_not_scheduled(
    machine: Machine, source: Path, media: dict[str, bytes]
) -> None:
    (source / "diario" / f"{WINTER}.mp4").write_bytes(media[FIRST])

    data = run(machine, source)

    # The register speaks of that file, so it may be out: never scheduled.
    assert publication(machine, WINTER)["status"] != "scheduled"
    assert entry(data, WINTER)["status"] != "scheduled"


# E05-REQ-01.5.


def test_importing_again_changes_nothing_even_later(
    machine: Machine, source: Path, clock: list[datetime]
) -> None:
    first = run(machine, source)
    before = stats(machine.store, skip="-")
    events = machine.events(PROJECT)
    clock[0] = datetime(2026, 3, 3, 23, 0, tzinfo=UTC)

    second = run(machine, source)

    assert second["changed"] is False
    assert stats(machine.store, skip="-") == before
    assert machine.events(PROJECT) == events
    assert [e["publication_id"] for e in second["publications"]] == [
        e["publication_id"] for e in first["publications"]
    ]
    assert {e["outcome"] for e in second["publications"]} == {"unchanged"}
    assert [r["outcome"] for r in second["reserve"]] == ["existing"]


def test_a_dry_run_writes_nothing_and_says_what_will_be_done(
    machine: Machine, source: Path
) -> None:
    before = stats(source)

    planned = run(machine, source, "--dry-run")

    assert tree(machine.store) == {}
    assert planned["changed"] is False
    done = run(machine, source)
    keys = ("source", "outcome", "status", "reasons")
    assert [[e[k] for k in keys] for e in planned["publications"]] == [
        [e[k] for k in keys] for e in done["publications"]
    ]
    created = [p for p in planned["plan"]["creates"] if "/publications/" in p]
    assert len(created) == 5
    assert all((machine.store / p).is_file() for p in created)
    assert planned["ready"] == done["ready"] is True
    assert stats(source) == before


def test_a_dry_run_over_a_store_that_has_it_all_plans_nothing(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    change(source, QUEUE, lambda q: q[2].update(cuando="2026-03-05T10:00"))
    before = stats(machine.store, skip="-")

    planned = run(machine, source, "--dry-run")

    assert stats(machine.store, skip="-") == before
    assert entry(planned, WINTER)["outcome"] == "updated"
    assert planned["plan"]["creates"] == []


@pytest.mark.parametrize("fail_at", [1, 3, 5])
def test_an_interrupted_import_is_finished_by_the_next(
    machine: Machine, source: Path, monkeypatch: pytest.MonkeyPatch, fail_at: int
) -> None:
    real = manifests._replace
    seen = [0]

    def cut(disk: Any, target: Path, content: bytes, expected: Any) -> Any:
        if target.parent.name == "publications":
            seen[0] += 1
            if seen[0] == fail_at:
                raise RuntimeError("corte inventado")
        return real(disk, target, content, expected)

    monkeypatch.setattr(manifests, "_replace", cut)
    code, _ = machine.run(*command(source))
    assert code != 0
    monkeypatch.setattr(manifests, "_replace", real)
    kept = {p: p.read_bytes() for p in machine.store.rglob("publications/*.json")}
    assert len(kept) == fail_at - 1

    data = run(machine, source)

    found = list(machine.store.rglob("publications/*.json"))
    assert len(found) == 5
    assert all(p.read_bytes() == content for p, content in kept.items())
    assert data["ready"] is True
    assert len(list((machine.folder(PROJECT) / "videos").iterdir())) == 5


# E05-REQ-01.6.


def test_what_the_old_system_publishes_later_becomes_published(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    identifier = publication(machine, WINTER)["publication_id"]
    link = "https://www.instagram.com/reel/TERCEROccc/"
    change(source, QUEUE, lambda q: q[2].update(enlace=link))
    change(source, REGISTER, lambda r: r.append(record(source, WINTER, "503", enlace=link)))

    data = run(machine, source)

    document = publication(machine, WINTER)
    assert (document["publication_id"], document["status"]) == (identifier, "published")
    assert (document["post_id"], document["url"], document["imported"]) == ("503", link, True)
    assert (data["changed"], entry(data, WINTER)["outcome"]) == (True, "updated")
    assert run(machine, source)["changed"] is False


def test_a_doubtful_send_that_is_confirmed_becomes_published(
    machine: Machine, source: Path
) -> None:
    change(source, QUEUE, lambda q: q[0].pop("enlace") and None)
    change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))
    change(source, REGISTER, lambda r: r[0].update(estado="enviado", enlace="", id=""))
    run(machine, source)
    change(source, REGISTER, lambda r: r[0].update(estado="publicado", id="501"))

    run(machine, source)

    document = publication(machine, FIRST)
    assert (document["status"], document["post_id"]) == ("published", "501")
    assert [a["outcome"] for a in document["attempts"]] == ["published"]


# E05-REQ-01.7.


def test_a_published_line_that_disappears_is_kept_and_warned(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    kept = path(machine, FIRST).read_bytes()
    change(source, REGISTER, lambda r: r[1:])
    change(source, QUEUE, lambda q: q[1:])
    change(source, f"cerebro/videos/{FIRST}.json", lambda c: c.update(url=""))

    result = machine.ok(*command(source))

    assert path(machine, FIRST).read_bytes() == kept
    assert entry(result["data"], FIRST)["outcome"] == "kept_sent"
    assert "PUBLICATION_CHANGED" in [w["code"] for w in result["warnings"]]


# E05-REQ-01.8.


def test_a_time_changed_by_mcc_is_kept_and_named(machine: Machine, source: Path) -> None:
    run(machine, source)
    machine.ok(
        "publish", "unschedule", video_id(machine, WINTER), "--project", PROJECT,
        "--account", ACCOUNT,
    )  # fmt: skip
    kept = path(machine, WINTER).read_bytes()

    result = machine.ok(*command(source))

    assert path(machine, WINTER).read_bytes() == kept
    assert entry(result["data"], WINTER)["outcome"] == "kept_changed"
    assert result["data"]["changed"] is False
    assert any(WINTER in w["message"] for w in result["warnings"])


def test_a_pending_one_follows_the_source_while_mcc_leaves_it(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    change(source, QUEUE, lambda q: q[2].update(cuando="2026-03-05T10:00"))
    run(machine, source)
    assert publication(machine, WINTER)["scheduled_at"] == "2026-03-05T10:00:00+01:00"

    change(source, QUEUE, lambda q: [*q[:2], q[3]])
    data = run(machine, source)

    # Taken out of the queue: it must not go out from here either.
    assert publication(machine, WINTER)["status"] == "draft"
    assert entry(data, WINTER)["outcome"] == "updated"
    assert run(machine, source)["changed"] is False


# E05-REQ-01.9 and the entries that cannot be trusted.


def test_a_fingerprint_that_no_video_has_is_named_and_not_ready(
    machine: Machine, source: Path
) -> None:
    stray = {"huella": "ab" * 32, "archivo": "perdido.mp4", "estado": "publicado"}
    change(source, REGISTER, lambda r: r.append(stray))

    data = run(machine, source)

    assert data["ready"] is False
    assert [u["file"] for u in data["unmatched_publications"]] == ["perdido.mp4"]


@pytest.mark.parametrize(
    ("name", "item", "reason"),
    [
        (QUEUE, "roto", "invalid_entry"),
        (QUEUE, {"ficha": "2026-03-09-nadie", "cuando": "2026-03-09T10:00"}, "no_video_card"),
        (REGISTER, 7, "invalid_entry"),
    ],
)
def test_a_broken_entry_is_reported_and_stops_the_handover(
    machine: Machine, source: Path, name: str, item: Any, reason: str
) -> None:
    change(source, name, lambda c: c.append(item))

    result = machine.ok(*command(source))

    assert result["data"]["ready"] is False
    assert any(reason in w["message"] for w in result["warnings"])


def test_an_entry_of_another_account_is_not_accepted(machine: Machine, source: Path) -> None:
    change(source, QUEUE, lambda q: q[2].update(cuenta="@otra"))

    data = run(machine, source)

    assert not path(machine, WINTER).exists()
    assert entry(data, WINTER)["reasons"] == ["unknown_account"]
    assert (entry(data, WINTER)["outcome"], data["ready"]) == ("excluded", False)


def test_a_published_one_without_id_or_time_says_so_and_guesses_nothing(
    machine: Machine, source: Path
) -> None:
    def strip(register: list[dict[str, Any]]) -> None:
        del register[0]["id"]
        del register[1]["fecha"]

    change(source, REGISTER, strip)
    for stem in (FIRST, SECOND):
        change(source, f"cerebro/videos/{stem}.json", lambda c: c.pop("publicado") and None)

    data = run(machine, source)

    first, second = publication(machine, FIRST), publication(machine, SECOND)
    assert first["post_id"] is None
    assert "missing_post_id" in entry(data, FIRST)["reasons"]
    assert (second["published_at"], second["post_id"]) == (None, "502")
    assert "missing_published_time" in entry(data, SECOND)["reasons"]


def test_with_only_the_day_the_time_is_marked_unknown(machine: Machine, source: Path) -> None:
    change(source, REGISTER, lambda r: r[0].pop("fecha") and None)

    run(machine, source)

    document = publication(machine, FIRST)
    assert document["published_at"] == "2026-03-01T00:00:00+01:00"
    assert document["time_unknown"] is True


def test_a_hand_published_video_enters_with_the_link_of_its_card(
    machine: Machine, source: Path
) -> None:
    change(source, REGISTER, lambda r: r[1:])
    change(source, QUEUE, lambda q: q[1:])

    run(machine, source)

    document = publication(machine, FIRST)
    assert (document["status"], document["url"]) == ("published", URLS[FIRST])
    assert (document["caption"], document["post_id"]) == (None, None)


def test_a_published_one_whose_file_is_gone_keeps_the_fingerprint(
    machine: Machine, source: Path
) -> None:
    (source / "diario" / f"{FIRST}.mp4").unlink()

    data = run(machine, source)

    document = publication(machine, FIRST)
    assert document["render_id"] is None
    assert len(document["sha256"]) == 64
    assert data["ready"] is True
    code, answer = machine.run(
        "publish", "preflight", video_id(machine, FIRST), "--project", PROJECT,
        "--account", ACCOUNT,
    )  # fmt: skip
    assert (code, answer["error"]["code"]) == (5, "ALREADY_PUBLISHED")


def test_two_fingerprints_for_one_video_are_not_both_lost_silently(
    machine: Machine, source: Path
) -> None:
    change(source, REGISTER, lambda r: r.append(record(source, FIRST, "509", huella="cd" * 32)))

    data = run(machine, source)

    assert "extra_fingerprint" in entry(data, FIRST)["reasons"]
    assert data["ready"] is False


# E05-REQ-01.10.


def test_the_spare_video_comes_in_as_reserve_with_a_draft(machine: Machine, source: Path) -> None:
    moment = datetime(2026, 2, 10, 12, tzinfo=MADRID).timestamp()
    os.utime(source / "diario" / f"{RESERVE}.mp4", (moment, moment))

    data = run(machine, source)

    video = json.loads((folder(machine, RESERVE) / "video.json").read_text("utf-8"))
    assert folder(machine, RESERVE).name == f"20260210-{RESERVE}"
    assert (video["reserve"], video["status"]) == (True, "approved")
    assert video["approval"]["approved_by"] == "standing"
    document = publication(machine, RESERVE)
    assert (document["status"], document["caption"]) == ("draft", f"Texto de {RESERVE} #uno")
    assert [r["outcome"] for r in data["reserve"]] == ["imported"]
    # A new date does not make a twin: it is known by its path.
    os.utime(source / "diario" / f"{RESERVE}.mp4")
    assert run(machine, source)["changed"] is False
    assert folder(machine, RESERVE).name == f"20260210-{RESERVE}"


def test_a_spare_video_without_text_is_warned(machine: Machine, source: Path) -> None:
    (source / "publicacion" / "textos" / f"{RESERVE}.txt").unlink()

    result = machine.ok(*command(source))

    assert publication(machine, RESERVE)["caption"] == ""
    assert "missing_text" in entry(result["data"], RESERVE)["reasons"]
    assert any(RESERVE in w["message"] for w in result["warnings"])


# E05-REQ-01.11 and INV-4.


def test_a_read_only_source_is_imported_and_left_as_it_was(machine: Machine, source: Path) -> None:
    paths = [source, *source.rglob("*")]
    for item in paths:
        item.chmod(0o555 if item.is_dir() else 0o444)
    before = stats(source)
    try:
        run(machine, source)
        run(machine, source)
        assert stats(source) == before
    finally:
        for item in paths:
            item.chmod(0o755 if item.is_dir() else 0o644)


# INV-6, 6.9, 7, 7.7 and 7.8.


def test_a_revoked_authorization_stays_revoked_and_schedules_nothing(
    machine: Machine, source: Path
) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    run(machine, source)
    machine.ok("project", "authorize", PROJECT, ACCOUNT, "--revoke", "--source", "inventado")

    data = run(machine, source)

    assert data["authorization"]["outcome"] == "revoked_kept"
    project = base.read(machine.folder(PROJECT) / "project.yaml")
    assert all(a["revoked_at"] is not None for a in project["authorizations"])
    permission = send_permission(PROJECT, video_id(machine, WINTER), ACCOUNT)
    assert not permission.allowed
    assert publication(machine, WINTER)["status"] == "draft"
    assert "not_authorized" in entry(data, WINTER)["reasons"]


def test_a_video_that_is_not_approved_is_not_scheduled(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("project", "pause", PROJECT)

    data = run(machine, source)

    assert publication(machine, WINTER)["status"] == "draft"
    assert "not_approved" in entry(data, WINTER)["reasons"]


def test_what_was_published_is_not_scheduled_again(machine: Machine, source: Path) -> None:
    run(machine, source)

    code, document = machine.run(*schedule(machine, FIRST))

    assert (code, document["error"]["code"]) == (5, "ALREADY_PUBLISHED")


def test_the_register_decides_over_the_old_note(machine: Machine, source: Path) -> None:
    run(machine, source)
    identifier = video_id(machine, FIRST)

    def legacy_rule() -> bool:
        return "already_published" in send_permission(PROJECT, identifier, ACCOUNT).codes

    assert legacy_rule()
    # The network said no to that send: the old note no longer rules (INV-7.7).
    attempt = {
        "attempt_id": "a1",
        "host_id": "h1",
        "started_at": "2026-03-02T13:10:00+01:00",
        "remote_handle": None,
        "commit_started_at": "2026-03-02T13:10:00+01:00",
        "outcome": "rejected",
        "error": "no",
    }
    failed = publication(machine, FIRST) | {
        "status": "failed",
        "imported": False,
        "post_id": None,
        "url": None,
        "published_at": None,
        "scheduled_at": "2026-03-01T13:10:00+01:00",
        "attempts": [attempt],
    }
    path(machine, FIRST).write_text(json.dumps(failed), "utf-8")
    assert not legacy_rule()
    # With no publication the old note rules again (INV-7.8).
    path(machine, FIRST).unlink()
    assert legacy_rule()


def test_a_publication_half_brought_up_to_date_does_not_open_the_door(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    manifest = folder(machine, WINTER) / "video.json"
    video = json.loads(manifest.read_text("utf-8"))
    video["legacy"]["publication"] = "published"
    manifest.write_text(json.dumps(video), "utf-8")

    permission = send_permission(PROJECT, video["id"], ACCOUNT)

    assert "already_published" in permission.codes


# INV-13 and INV-11.


def test_another_project_is_not_touched(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", "otro", "--kind", "generated")
    before = stats(machine.folder("otro"), skip="-")

    run(machine, source)
    run(machine, source)

    assert stats(machine.folder("otro"), skip="-") == before


def test_the_order_answers_the_envelope_and_the_exit_code(machine: Machine, source: Path) -> None:
    shutil.rmtree(source / "publicacion" / "textos")

    code, document = machine.run(*command(source))

    assert code == 0
    jsonschema.validate(document, load("cli-envelope.schema.json"))
    assert {w["code"] for w in document["warnings"]} == {"PUBLICATION_INCOMPLETE"}
    sources = [e["source"] for e in document["data"]["publications"]]
    assert sources == sorted(sources)


def test_an_archived_project_is_not_ready(machine: Machine, source: Path) -> None:
    machine.ok("project", "create", PROJECT, "--kind", "generated")
    machine.ok("project", "archive", PROJECT)

    data = run(machine, source)

    assert data["ready"] is False
    assert len(data["without_publication"]) == 5
    assert not list(machine.store.rglob("publications/*.json"))


def test_a_queued_video_whose_card_cannot_be_read_is_not_ready(
    machine: Machine, source: Path
) -> None:
    (source / "cerebro" / "videos" / f"{WINTER}.json").write_text("{roto", "utf-8")

    data = run(machine, source)

    assert data["ready"] is False
    assert f"cerebro/videos/{WINTER}.json" in data["without_publication"]


def test_a_write_that_fails_is_counted_and_the_others_come_in(
    machine: Machine, source: Path
) -> None:
    run(machine, source)
    path(machine, WINTER).write_text("{", "utf-8")
    path(machine, SUMMER).unlink()

    result = machine.run(*command(source))

    # What cannot be read may hide a send: the import stops before writing.
    assert (result[0], result[1]["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert not path(machine, SUMMER).exists()
