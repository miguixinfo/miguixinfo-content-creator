"""`mcc publish enable` and `disable` (story 5.10, part c).

INV-6.10 to 6.12, INV-7.12, INV-7.13, INV-8.4 and INV-13. Nothing here uses the network.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcc.publishing import wiring
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.events import FileEventLog
from mcc.workspace.adapters.outbound.manifests import ManifestFolder
from tests.integration import test_export_registry as exporting
from tests.integration import test_migrate_queue as queue
from tests.integration import test_queue_plan as plans
from tests.integration import test_relief_check as relief
from tests.integration import test_send_permission as sending
from tests.integration import test_shadow_report as shadow
from tests.support import legacy as old

Machine = plans.Machine
machine, video = plans.machine, plans.video
media, source, clock = queue.media, queue.source, queue.clock
surroundings, after, legacy = shadow.surroundings, shadow.after, relief.ready
tree, refused = queue.tree, shadow.refused
OWNER = "mensaje del 8 de enero"
AUTHORIZE = ("project", "authorize", "uno", "insta")


def enable(account: str = "insta", *more: str, source: str | None = OWNER) -> tuple[str, ...]:
    given = () if source is None else ("--source", source)
    return ("publish", "enable", "--account", account, *given, *more)


def disable(account: str = "insta") -> tuple[str, ...]:
    return ("publish", "disable", "--account", account)


def is_on(m: Machine, account: str = "insta") -> bool:
    found: bool = m.ok("account", "show", account)["data"]["account"]["publishing"]["enabled"]
    return found


def switches(m: Machine, project: str = "uno") -> list[dict[str, Any]]:
    return [e for e in m.events(project) if e["type"].startswith("account.publishing_")]


@pytest.fixture
def off(machine: Machine, video: bytes, monkeypatch: pytest.MonkeyPatch) -> Machine:
    """An account of this system that is off, with its permission and its credential."""
    plans.add(machine, video, "una", 1)
    plans.settings(machine, enabled=False)
    machine.ok(*AUTHORIZE, "--mode", "standing", "--source", "a")
    sending.account_file(machine, lambda a: a.update(credential_status="valid"))
    monkeypatch.setattr(wiring, "_now", lambda: plans.NOON)
    return machine


def test_switching_it_on_and_off_leaves_who_when_and_where(off: Machine) -> None:
    data = off.ok(*enable("insta", "--execute", "--actor", "owner"))["data"]
    assert (data["changed"], data["enabled"], is_on(off)) == (True, True, True)
    document = off.ok(*disable())
    data = document["data"]
    assert (data["changed"], data["enabled"], is_on(off)) == (True, False, False)
    assert document["warnings"] == []

    on, out = switches(off)
    assert (on["type"], on["from"], on["to"]) == (
        "account.publishing_enabled",
        "disabled",
        "enabled",
    )
    assert (on["actor"], on["source"], on["subject_id"]) == ("owner", OWNER, "insta")
    assert (out["type"], out["to"]) == ("account.publishing_disabled", "disabled")
    assert (out["actor"], out["source"]) == ("agent", "mcc publish disable")
    assert all(datetime.fromisoformat(e["at"]) for e in (on, out))


def test_doing_it_again_changes_nothing(off: Machine) -> None:
    off.ok(*enable("insta", "--execute"))
    before = tree(off.store)
    document = off.ok(*enable("insta", "--execute"))
    assert (document["data"]["changed"], document["meta"]["executed"]) == (False, False)
    assert off.ok(*enable())["data"]["plan"] == {"changes": False, "impediments": []}
    assert tree(off.store) == before
    off.ok(*disable())
    before = tree(off.store)
    assert off.ok(*disable())["data"]["changed"] is False
    assert tree(off.store) == before


@pytest.mark.parametrize("given", [None, "", "  ", queue.SECRET])
def test_without_the_decision_of_miguel_it_is_a_mistaken_order(
    off: Machine, given: str | None
) -> None:
    before = tree(off.store)
    for more in ((), ("--execute",)):
        document = refused(off, 2, "USAGE_ERROR", *enable("insta", *more, source=given))
        assert queue.SECRET not in json.dumps(document)
    assert tree(off.store) == before


def test_without_execute_it_only_says_what_it_would_do(off: Machine) -> None:
    before = tree(off.store)

    document = off.ok(*enable())

    assert document["data"]["plan"] == {"changes": True, "impediments": []}
    assert (document["data"]["changed"], document["meta"]["executed"]) == (False, False)
    assert tree(off.store) == before


def _revoke(m: Machine) -> None:
    m.ok(*AUTHORIZE, "--revoke", "--source", "b")


def _ask_each(m: Machine) -> None:
    m.ok(*AUTHORIZE, "--mode", "per_video", "--source", "b")


def _revoke_elsewhere(m: Machine) -> None:
    # Another machine won the manifest: only the event tells.
    sending.record(m, sending.line("authorization.revoked", "insta", sending.later(60)))


def _archive(m: Machine) -> None:
    m.ok("project", "archive", "uno")


def _youtube(m: Machine) -> None:
    sending.account_file(m, lambda a: a.update(platform="youtube"))


def _credential(status: str) -> Any:
    return lambda m: sending.account_file(m, lambda a: a.update(credential_status=status))


@pytest.mark.parametrize(
    ("spoil", "exit_code", "code", "impediment"),
    [
        (_revoke, 6, "AUTHORIZATION_REQUIRED", "no_standing_authorization"),
        (_ask_each, 6, "AUTHORIZATION_REQUIRED", "no_standing_authorization"),
        (_revoke_elsewhere, 6, "AUTHORIZATION_REQUIRED", "no_standing_authorization"),
        (_credential("invalid"), 6, "AUTHORIZATION_REQUIRED", "credential_not_valid"),
        (_credential("unknown"), 6, "AUTHORIZATION_REQUIRED", "credential_not_valid"),
        (_archive, 6, "AUTHORIZATION_REQUIRED", "no_standing_authorization"),
        (_youtube, 6, "AUTHORIZATION_REQUIRED", "platform_unsupported"),
        (
            lambda m: plans.change(m, "una", **plans.DOUBTFUL),
            9,
            "PUBLICATION_UNKNOWN",
            "doubtful_send",
        ),
    ],
)
def test_what_is_missing_keeps_it_off(
    off: Machine, spoil: Any, exit_code: int, code: str, impediment: str
) -> None:
    spoil(off)
    before = tree(off.store)

    document = refused(off, exit_code, code, *enable("insta", "--execute"))

    assert document["error"]["details"]["impediments"] == [impediment]
    if impediment == "doubtful_send":
        assert "mcc publish reconcile" in document["error"]["hint"]
    plan = off.ok(*enable())["data"]["plan"]
    assert (plan["changes"], [i["code"] for i in plan["impediments"]]) == (False, [impediment])
    assert tree(off.store) == before
    assert is_on(off) is False


def test_the_permission_of_any_project_that_uses_it_is_enough(off: Machine) -> None:
    off.create("dos")
    off.ok("project", "add-account", "dos", "insta")
    off.ok("project", "authorize", "dos", "insta", "--mode", "standing", "--source", "c")
    _revoke(off)

    assert off.ok(*enable("insta", "--execute"))["data"]["changed"] is True

    # Every history that has the account says so.
    assert len(switches(off)) == len(switches(off, "dos")) == 1


def test_only_that_account_changes(off: Machine) -> None:
    other = off.store / "accounts" / "insta"
    kept = off.store / "accounts" / "otra"
    kept.mkdir()
    text = (other / "account.yaml").read_text("utf-8")
    (kept / "account.yaml").write_text(text.replace("account_id: insta", "account_id: otra"))
    off.create("dos")
    before, project = tree(kept), tree(off.folder("dos"))

    off.ok(*enable("insta", "--execute"))
    off.ok(*disable())

    assert tree(kept) == before
    assert tree(off.folder("dos")) == project


@pytest.mark.parametrize("how", ["store", "project", "credential", "broken"])
def test_it_is_always_switched_off(off: Machine, how: str) -> None:
    off.ok(*enable("insta", "--execute"))
    if how == "store":
        (off.store / "PAUSE").write_text("")
    elif how == "project":
        off.ok("project", "pause", "uno")
    elif how == "credential":
        _credential("invalid")(off)
    else:
        # A publication that cannot be read, or its project.
        (off.folder() / "project.yaml").write_text("{")

    assert off.ok(*disable())["data"]["changed"] is True

    assert "enabled: false" in (off.store / "accounts/insta/account.yaml").read_text("utf-8")


# INV-7.12: an account of the old system.


@pytest.fixture
def old_account(legacy: Machine, after: list[datetime], monkeypatch: pytest.MonkeyPatch) -> Machine:
    monkeypatch.setattr(wiring, "_now", lambda: after[0])
    path = legacy.store / "accounts" / queue.ACCOUNT / "account.yaml"
    text = path.read_text("utf-8")
    assert "credential_status: unknown" in text
    path.write_text(text.replace("credential_status: unknown", "credential_status: valid"), "utf-8")
    return legacy


@pytest.mark.parametrize(
    ("minutes", "goes"), [(None, False), (61, False), (60, True), (59, True), (-6, False)]
)
def test_an_account_of_the_old_system_needs_a_check_of_the_last_hour(
    old_account: Machine,
    source: Path,
    after: list[datetime],
    minutes: int | None,
    goes: bool,
) -> None:
    order = enable(queue.ACCOUNT, "--execute")
    if minutes is not None:
        assert old_account.ok(*relief.order(source))["data"]["ready"] is True
        after[0] += timedelta(minutes=minutes)
    if goes:
        assert old_account.ok(*order)["data"]["changed"] is True
    else:
        document = refused(old_account, 5, "RELIEF_REQUIRED", *order)
        assert document["error"]["details"]["impediments"] == ["relief_not_ready"]
    assert is_on(old_account, queue.ACCOUNT) is goes


def test_a_check_from_before_it_was_switched_off_is_worth_nothing(
    old_account: Machine, source: Path, after: list[datetime]
) -> None:
    old_account.ok(*relief.order(source))
    order = enable(queue.ACCOUNT, "--execute")
    after[0] += timedelta(minutes=1)
    old_account.ok(*order)
    after[0] += timedelta(minutes=1)
    old_account.ok(*disable(queue.ACCOUNT))
    after[0] += timedelta(minutes=1)

    # The old system may have published meanwhile.
    refused(old_account, 5, "RELIEF_REQUIRED", *order)
    old_account.ok(*relief.order(source))
    assert old_account.ok(*order)["data"]["changed"] is True


def test_with_clocks_that_differ_a_check_is_spent_all_the_same(
    old_account: Machine, source: Path, after: list[datetime]
) -> None:
    old_account.ok(*relief.order(source))
    order = enable(queue.ACCOUNT, "--execute")
    # The machine that switches it is three minutes behind.
    after[0] -= timedelta(minutes=3)
    old_account.ok(*order)
    old_account.ok(*disable(queue.ACCOUNT))
    after[0] += timedelta(minutes=10)

    refused(old_account, 5, "RELIEF_REQUIRED", *order)


def test_without_its_event_it_is_not_switched_on_but_it_is_switched_off(
    off: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(self: FileEventLog, event: object) -> None:
        raise OSError("lleno")

    before = (off.store / "accounts/insta/account.yaml").read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(FileEventLog, "append", fails)
        refused(off, 3, "CONTENT_ROOT_NOT_WRITABLE", *enable("insta", "--execute"))
    assert (off.store / "accounts/insta/account.yaml").read_bytes() == before
    off.ok(*enable("insta", "--execute"))

    monkeypatch.setattr(FileEventLog, "append", fails)
    document = off.ok(*disable())

    assert [w["code"] for w in document["warnings"]] == ["EVENT_NOT_RECORDED"]
    assert is_on(off) is False


def test_if_it_cannot_be_written_it_stays_off_and_the_history_says_so(
    off: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: object) -> None:
        raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "lleno", "libera espacio")

    with monkeypatch.context() as patch:
        patch.setattr(ManifestFolder, "replace", fails)
        refused(off, 3, "CONTENT_ROOT_NOT_WRITABLE", *enable("insta", "--execute"))

    assert is_on(off) is False
    assert [e["to"] for e in switches(off)] == ["enabled", "disabled"]


def test_it_is_switched_off_also_if_the_projects_cannot_be_listed(
    off: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    off.ok(*enable("insta", "--execute"))
    real = Path.iterdir

    def fails(self: Path) -> Any:
        if self.name == "projects":
            raise PermissionError("no")
        return real(self)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", fails)
        document = off.ok(*disable())

    assert (document["data"]["changed"], is_on(off)) == (True, False)
    assert [w["code"] for w in document["warnings"]] == ["EVENT_NOT_RECORDED"]


def test_a_history_that_cannot_be_read_gives_no_check(old_account: Machine, source: Path) -> None:
    old_account.ok(*relief.order(source))
    # Another project allows it, so only the check is missing.
    old_account.create("dos")
    old_account.ok("project", "add-account", "dos", queue.ACCOUNT)
    old_account.ok(
        "project", "authorize", "dos", queue.ACCOUNT, "--mode", "standing", "--source", "c"
    )
    with next(old_account.folder(queue.PROJECT).glob("events/*.jsonl")).open("a") as file:
        file.write("{roto\n{}\n")

    order = enable(queue.ACCOUNT, "--execute")
    document = refused(old_account, 5, "RELIEF_REQUIRED", *order)

    assert document["error"]["details"]["impediments"] == ["relief_not_ready"]


def test_the_way_there_and_back_repeats_nothing(
    old_account: Machine, source: Path, after: list[datetime], tmp_path: Path
) -> None:
    """The whole relief on a synthetic copy, and its way back (INV-7)."""
    old_account.ok(*relief.order(source))
    old_account.ok(*enable(queue.ACCOUNT, "--execute"))
    exporting.sent(old_account, queue.SUMMER, "777")
    old_account.ok(*disable(queue.ACCOUNT))

    target = tmp_path / "vuelta.json"
    data = old_account.ok(*exporting.order(source, target))["data"]

    prints = {x["huella"] for x in json.loads(target.read_text("utf-8"))}
    assert old.sha256(source / "diario" / f"{queue.SUMMER}.mp4") in prints
    assert [x["card"] for x in data["queue_pending"]] == [queue.SUMMER]
