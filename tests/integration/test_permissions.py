"""E02-REQ-02 and 03: accounts, authorizations and budgets of a project."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from mcc.cli.api import create_app, execute
from mcc.shared.api import CommandError
from mcc.workspace.api import publishing_approval, spending_limit
from tests.integration import test_project_state as state
from tests.support.contracts import load

Machine = state.Machine
machine = state.machine
tree = state.tree

# A long string shaped like real keys, built so that no scanner takes it for one.
SECRET = "sk-" + "Zq7Lm2Xv9Tb4" * 4


def account(m: Machine, account_id: str = "insta", *extra: str) -> dict[str, Any]:
    args = ["account", "create", account_id, "--platform", "instagram", "--handle", "@uno"]
    args += ["--timezone", "Europe/Madrid", "--credential-ref", "INSTAGRAM_MAIN"]
    data: dict[str, Any] = m.ok(*args, *extra)["data"]
    return data


def linked(m: Machine, project_id: str = "uno", account_id: str = "insta") -> Path:
    folder = m.create(project_id)
    if not (m.store / "accounts" / account_id).exists():
        account(m, account_id)
    m.ok("project", "add-account", project_id, account_id)
    return folder


def enable(m: Machine, account_id: str = "insta", **changes: object) -> None:
    """No order enables publishing yet (E05), so the account is edited by hand."""
    path = m.store / "accounts" / account_id / "account.yaml"
    content = yaml.safe_load(path.read_text())
    content["publishing"]["enabled"] = True
    content |= changes
    path.write_text(yaml.safe_dump(content))


def shown(m: Machine, project_id: str = "uno") -> dict[str, Any]:
    project: dict[str, Any] = m.ok("project", "show", project_id)["data"]["project"]
    jsonschema.validate(project, load("project.schema.json"))
    return project


AUTHORIZE = ("project", "authorize", "uno", "insta", "--mode", "standing", "--source", "msg-1")
BUDGET = ("project", "set-budget", "uno", "--provider", "elevenlabs", "--unit", "credits")
LIMITS = ("--daily", "1000", "--monthly", "15000", "--source", "msg-2")


def refused(m: Machine, exit_code: int, code: str, *args: str) -> dict[str, Any]:
    """An order that fails and leaves the whole store as it was."""
    before = tree(m.store)
    result, document = m.run(*args)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    assert tree(m.store) == before
    return document


# Accounts.


def test_a_new_account_is_off_and_holds_only_the_name_of_its_credential(machine: Machine) -> None:
    data = account(machine)

    path = machine.store / "accounts" / "insta" / "account.yaml"
    content = yaml.safe_load(path.read_text())
    jsonschema.validate(content, load("account.schema.json"))
    assert data["changed"] is True
    assert content["publishing"]["enabled"] is False
    assert content["publishing"]["runner"] == "local"
    assert content["credential_ref"] == "INSTAGRAM_MAIN"
    assert content["credential_status"] == "unknown"
    assert machine.ok("account", "show", "insta")["data"]["account"] == content
    assert (machine.store / "store.json").is_file()
    # Repeating it changes nothing; other data under the same name is a conflict.
    assert account(machine)["changed"] is False
    other = create_order(platform="youtube", handle="@uno")
    document = refused(machine, 5, "ALREADY_EXISTS", *other)
    assert document["error"]["details"]["fields"] == ["platform"]


def create_order(**changes: str) -> list[str]:
    values = {
        "platform": "instagram",
        "handle": "@uno",
        "timezone": "Europe/Madrid",
        "credential-ref": "INSTAGRAM_MAIN",
    } | {name.replace("_", "-"): value for name, value in changes.items()}
    args = ["account", "create", "insta"]
    for name, value in values.items():
        args += [f"--{name}", value]
    return args


@pytest.mark.parametrize("zone", ["Europe/Madri", "localtime", "", "../../etc/passwd"])
def test_a_time_zone_that_does_not_exist(machine: Machine, zone: str) -> None:
    refused(machine, 3, "INVALID_TIMEZONE", *create_order(timezone=zone))


@pytest.mark.parametrize(
    "value",
    [
        SECRET,
        SECRET.lower(),
        "0123456789abcdef0123456789abcdef",
        "123e4567-e89b-12d3-a456-426614174000",
        "AKIA" + "ABCDEFGH" * 2,
        "EAAG" + "x9" * 40,
        "con espacios",
        "",
    ],
)
@pytest.mark.parametrize("human", [False, True])
def test_a_value_instead_of_a_name_is_refused_and_never_repeated(
    machine: Machine, value: str, human: bool
) -> None:
    machine.capsys.readouterr()
    args = create_order(credential_ref=value)

    exit_code = execute(create_app(), ["--human", *args] if human else args)

    output = machine.capsys.readouterr()
    assert exit_code == 3
    assert "INVALID_CREDENTIAL_REF" in output.out
    if value:
        assert value not in output.out + output.err
    assert tree(machine.store) == {}


def test_a_secret_written_by_hand_is_not_repeated_either(machine: Machine) -> None:
    account(machine)
    path = machine.store / "accounts" / "insta" / "account.yaml"
    path.write_text(path.read_text().replace("INSTAGRAM_MAIN", SECRET) + f"token: {SECRET}\n")

    exit_code, document = machine.run("account", "show", "insta")

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert document["error"]["details"]["field"] == "credential_ref"
    assert SECRET not in json.dumps(document)
    path.write_text(path.read_text().replace(f"credential_ref: {SECRET}", "credential_ref: X"))
    # Fields that mcc does not know are not shown.
    assert SECRET not in json.dumps(machine.ok("account", "show", "insta"))


def test_an_invalid_account_identifier_is_not_repeated(machine: Machine) -> None:
    order = create_order()
    order[2] = SECRET

    document = refused(machine, 3, "INVALID_IDENTIFIER", *order)

    assert SECRET not in json.dumps(document)


def test_a_dry_run_of_an_account_writes_nothing(machine: Machine) -> None:
    data = account(machine, "insta", "--dry-run")

    assert data["changed"] is False
    assert data["plan"]["creates"] == ["store.json", "accounts/insta/account.yaml"]
    assert tree(machine.store) == {}


def test_a_linked_accounts_folder_is_never_written(machine: Machine, tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (machine.store / "accounts").symlink_to(tmp_path / "outside")

    refused(machine, 3, "PATH_OUTSIDE_PROJECT", *create_order())

    assert list((tmp_path / "outside").iterdir()) == []


def test_an_account_that_does_not_exist(machine: Machine) -> None:
    machine.create()

    refused(machine, 4, "ACCOUNT_NOT_FOUND", "project", "add-account", "uno", "nada")
    refused(machine, 4, "ACCOUNT_NOT_FOUND", "account", "show", "nada")


def test_two_accounts_in_a_project_and_one_account_in_two_projects(machine: Machine) -> None:
    linked(machine, "uno", "insta")
    account(machine, "tube")
    machine.ok("project", "add-account", "uno", "tube")
    linked(machine, "dos", "insta")

    assert shown(machine)["accounts"] == ["insta", "tube"]
    assert shown(machine, "dos")["accounts"] == ["insta"]
    again = machine.ok("project", "add-account", "uno", "tube")["data"]
    assert again["changed"] is False


# Authorizations and budgets.


def test_an_authorization_and_a_budget_are_shown_with_date_author_and_source(
    machine: Machine,
) -> None:
    linked(machine)

    machine.ok(*AUTHORIZE)
    machine.ok(*BUDGET, *LIMITS)

    project = shown(machine)
    (authorization,) = project["authorizations"]
    (budget,) = project["budgets"]
    granted_at = authorization.pop("granted_at")
    authorized_at = budget.pop("authorized_at")
    assert datetime.fromisoformat(granted_at).utcoffset() is not None
    assert datetime.fromisoformat(authorized_at).utcoffset() is not None
    assert authorization == {
        "account_id": "insta",
        "mode": "standing",
        "scope": ["*"],
        "granted_by": "owner",
        "source": "msg-1",
        "revoked_at": None,
    }
    assert budget == {
        "provider": "elevenlabs",
        "unit": "credits",
        "daily": 1000,
        "monthly": 15000,
        "authorized_by": "owner",
        "source": "msg-2",
    }


@pytest.mark.parametrize(
    "args",
    [
        AUTHORIZE[:-2],
        (*AUTHORIZE[:-1], "  "),
        ("project", "authorize", "uno", "insta", "--revoke"),
        (*BUDGET, *LIMITS[:-2]),
        (*BUDGET, *LIMITS[:-1], ""),
        ("project", "authorize", "uno", "insta", "--source", "msg"),
        (*AUTHORIZE, "--revoke"),
        (*BUDGET, "--daily", "1", "--source", "msg"),
    ],
)
def test_an_order_without_source_or_incomplete_is_wrong_usage(
    machine: Machine, args: tuple[str, ...]
) -> None:
    linked(machine)

    refused(machine, 2, "USAGE_ERROR", *args)


@pytest.mark.parametrize("amount", ["-1", "nan", "inf"])
def test_an_amount_that_is_not_a_limit(machine: Machine, amount: str) -> None:
    linked(machine)

    args = (*BUDGET, "--daily", amount, "--monthly", "5", "--source", "m")
    refused(machine, 3, "MANIFEST_INVALID", *args)


def test_an_authorization_needs_the_account_in_the_project(machine: Machine) -> None:
    machine.create()
    account(machine)

    refused(machine, 4, "ACCOUNT_NOT_LINKED", *AUTHORIZE)
    revoke = ("project", "authorize", "uno", "insta", "--revoke", "--source", "m")
    refused(machine, 4, "ACCOUNT_NOT_LINKED", *revoke)


REVOKE = ("project", "authorize", "uno", "insta", "--revoke", "--source", "msg-3")


def test_a_revoked_authorization_stays_with_its_date(machine: Machine) -> None:
    linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    assert publishing_approval("uno", "insta").required is False

    machine.ok(*REVOKE)

    (authorization,) = shown(machine)["authorizations"]
    assert datetime.fromisoformat(authorization["revoked_at"]).utcoffset() is not None
    assert authorization["source"] == "msg-1"
    assert publishing_approval("uno", "insta").required is True
    before = shown(machine)
    # Repeating it records it again: the manifest stays, the history says it (story 5.3).
    assert machine.ok(*REVOKE)["data"]["changed"] is True
    assert shown(machine) == before


def test_the_last_decision_replaces_the_one_in_force(machine: Machine) -> None:
    linked(machine)
    machine.ok(*AUTHORIZE)
    assert machine.ok(*AUTHORIZE)["data"]["changed"] is False

    machine.ok(*AUTHORIZE[:5], "per_video", "--source", "msg-4")

    first, second = shown(machine)["authorizations"]
    assert first["revoked_at"] is not None
    assert (second["mode"], second["revoked_at"]) == ("per_video", None)
    assert publishing_approval("uno", "insta").required is True


def test_every_change_of_permissions_adds_one_event(machine: Machine) -> None:
    linked(machine)

    machine.ok(*AUTHORIZE, "--actor", "owner")
    machine.ok(*BUDGET, *LIMITS)
    machine.ok(*BUDGET, "--daily", "0", "--monthly", "2.5", "--source", "msg-5")
    machine.ok(*REVOKE)
    # A revocation is always recorded, also with nothing in force; the rest, only if new.
    machine.ok(*REVOKE)
    machine.ok(*BUDGET, "--daily", "0", "--monthly", "2.5", "--source", "msg-5")

    events = machine.events()
    for event in events:
        jsonschema.validate(event, load("event.schema.json"))
    fields = ("type", "actor", "source", "subject_id", "from", "to")
    assert [tuple(event[name] for name in fields) for event in events] == [
        ("authorization.granted", "owner", "msg-1", "insta", "none", "standing:*"),
        ("budget.approved", "agent", "msg-2", "elevenlabs:credits", "none", "1000/15000"),
        ("budget.approved", "agent", "msg-5", "elevenlabs:credits", "1000/15000", "0/2.5"),
        ("authorization.revoked", "agent", "msg-3", "insta", "standing:*", "none"),
        ("authorization.revoked", "agent", "msg-3", "insta", "none", "none"),
    ]


def test_a_lost_event_warns_and_keeps_the_permission(machine: Machine) -> None:
    folder = linked(machine)
    (folder / "events").write_text("")

    document = machine.ok(*AUTHORIZE)

    assert [w["code"] for w in document["warnings"]] == ["EVENT_NOT_RECORDED"]
    assert len(shown(machine)["authorizations"]) == 1


@pytest.mark.parametrize(
    "args",
    [("project", "add-account", "uno", "tube"), AUTHORIZE, (*BUDGET, *LIMITS), REVOKE],
)
def test_a_dry_run_of_a_permission_writes_nothing(machine: Machine, args: tuple[str, ...]) -> None:
    linked(machine)
    account(machine, "tube")
    if args == REVOKE:
        machine.ok(*AUTHORIZE)
    before = tree(machine.store)

    data = machine.ok(*args, "--dry-run")["data"]

    assert data["changed"] is False
    assert "plan" in data
    assert tree(machine.store) == before


@pytest.mark.parametrize("args", [AUTHORIZE, (*BUDGET, *LIMITS)])
def test_a_manifest_changed_since_it_was_read_is_a_conflict(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...]
) -> None:
    linked(machine)

    def other(path: Path) -> None:
        path.write_text(path.read_text() + "note: ajeno\n")

    state.change_behind_the_back(monkeypatch, other)

    exit_code, document = machine.run(*args)

    assert (exit_code, document["error"]["code"]) == (5, "REVISION_CONFLICT")
    assert machine.events() == []


def test_permissions_of_one_project_do_not_touch_another(machine: Machine) -> None:
    linked(machine)
    other = linked(machine, "dos")
    before = tree(other)

    machine.ok(*AUTHORIZE)
    machine.ok(*BUDGET, *LIMITS)
    machine.ok(*REVOKE)

    assert tree(other) == before


# What the facade answers.


def test_a_new_project_needs_approval_and_may_not_spend(machine: Machine) -> None:
    linked(machine)

    project = shown(machine)
    assert (project["authorizations"], project["budgets"]) == ([], [])
    assert publishing_approval("uno", "insta").required is True
    limit = spending_limit("uno", "elevenlabs", "credits")
    assert (limit.daily, limit.monthly, limit.allowed) == (0, 0, False)


def test_a_budget_covers_only_its_service_and_unit(machine: Machine) -> None:
    linked(machine)
    machine.ok(*BUDGET, *LIMITS)

    limit = spending_limit("uno", "elevenlabs", "credits")

    assert (limit.daily, limit.monthly, limit.allowed) == (1000, 15000, True)
    assert spending_limit("uno", "elevenlabs", "usd").allowed is False
    assert spending_limit("uno", "otro", "credits").allowed is False


def test_a_standing_authorization_covers_only_its_formats(machine: Machine) -> None:
    linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE, "--format", "reel", "--format", "short")

    assert publishing_approval("uno", "insta", "reel").required is False
    assert publishing_approval("uno", "insta", "largo").required is True
    assert publishing_approval("uno", "insta").required is True


def test_an_active_per_video_entry_wins_over_a_standing_one(machine: Machine) -> None:
    folder = linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    assert publishing_approval("uno", "insta").required is False
    path = folder / "project.yaml"
    content = yaml.safe_load(path.read_text())
    content["authorizations"].append(content["authorizations"][0] | {"mode": "per_video"})
    path.write_text(yaml.safe_dump(content))

    assert publishing_approval("uno", "insta").required is True


def _entry(key: str, change: Callable[[dict[str, Any]], object]) -> Callable[[Path], None]:
    def spoil(path: Path) -> None:
        content = yaml.safe_load(path.read_text())
        change(content[key][0])
        path.write_text(yaml.safe_dump(content))

    return spoil


def _twice(path: Path) -> None:
    content = yaml.safe_load(path.read_text())
    content["budgets"] *= 2
    path.write_text(yaml.safe_dump(content))


SPOILT = {
    "unknown mode": _entry("authorizations", lambda e: e.update(mode="always")),
    "unknown field": _entry("authorizations", lambda e: e.update(expires_at="2000")),
    "no revocation field": _entry("authorizations", lambda e: e.pop("revoked_at")),
    "empty scope": _entry("authorizations", lambda e: e.update(scope=[])),
    "no source": _entry("authorizations", lambda e: e.pop("source")),
    "text amount": _entry("budgets", lambda e: e.update(daily="1000")),
    "negative amount": _entry("budgets", lambda e: e.update(monthly=-1)),
    "same budget twice": _twice,
    "duplicate key": lambda p: p.write_text(p.read_text() + "budgets: []\n"),
    "broken": lambda p: p.write_text("{"),
    "gone": lambda p: p.unlink(),
    "unreadable": lambda p: (p.unlink(), p.mkdir()),
}


@pytest.mark.parametrize("spoil", SPOILT.values(), ids=SPOILT)
def test_a_project_that_cannot_be_trusted_permits_nothing(
    machine: Machine, spoil: Callable[[Path], object]
) -> None:
    folder = linked(machine)
    machine.ok(*AUTHORIZE)
    machine.ok(*BUDGET, *LIMITS)
    spoil(folder / "project.yaml")

    with pytest.raises(CommandError):
        publishing_approval("uno", "insta")
    with pytest.raises(CommandError):
        spending_limit("uno", "elevenlabs", "credits")


@pytest.mark.parametrize("damage", ["", "{"])
def test_an_account_that_cannot_be_read_gets_no_standing_permission(
    machine: Machine, damage: str
) -> None:
    linked(machine)
    machine.ok(*AUTHORIZE)
    path = machine.store / "accounts" / "insta" / "account.yaml"
    if damage:
        path.write_text(damage)
    else:
        path.unlink()

    with pytest.raises(CommandError):
        publishing_approval("uno", "insta")


def test_an_account_that_is_not_in_the_project_gets_no_answer(machine: Machine) -> None:
    machine.create()

    with pytest.raises(CommandError) as raised:
        publishing_approval("uno", "insta")

    assert raised.value.code == "ACCOUNT_NOT_LINKED"


def test_the_account_of_another_folder_is_rejected(machine: Machine) -> None:
    linked(machine)
    accounts = machine.store / "accounts"
    (accounts / "insta").rename(accounts / "otra")

    refused(machine, 3, "MANIFEST_INVALID", "account", "show", "otra")


def test_the_orders_answer_in_text_too(machine: Machine) -> None:
    linked(machine)
    for args in (AUTHORIZE, (*BUDGET, *LIMITS), REVOKE, ("account", "show", "insta")):
        machine.capsys.readouterr()
        assert execute(create_app(), ["--human", *args]) == 0
        out = machine.capsys.readouterr().out
        assert "insta" in out or "elevenlabs" in out


# Mutants that must die.


def test_an_authorization_covers_only_its_account(machine: Machine) -> None:
    linked(machine)
    account(machine, "tube")
    machine.ok("project", "add-account", "uno", "tube")
    enable(machine)
    enable(machine, "tube")
    machine.ok(*AUTHORIZE)

    assert publishing_approval("uno", "insta").required is False
    assert publishing_approval("uno", "tube").required is True
    revoke_tube = ("project", "authorize", "uno", "tube", "--revoke", "--source", "m")
    assert machine.ok(*revoke_tube)["data"]["changed"] is True
    assert publishing_approval("uno", "insta").required is False


def test_the_history_of_revoked_authorizations_is_kept(machine: Machine) -> None:
    linked(machine)
    machine.ok(*AUTHORIZE)
    machine.ok(*REVOKE)
    first = shown(machine)["authorizations"][0]

    machine.ok(*AUTHORIZE)

    old, new = shown(machine)["authorizations"]
    assert old == first
    assert new["revoked_at"] is None


@pytest.mark.parametrize(("daily", "monthly"), [("5", "0"), ("0", "5")])
def test_a_limit_of_zero_in_either_period_allows_nothing(
    machine: Machine, daily: str, monthly: str
) -> None:
    linked(machine)
    machine.ok(*BUDGET, "--daily", daily, "--monthly", monthly, "--source", "m")

    assert spending_limit("uno", "elevenlabs", "credits").allowed is False


def test_a_linked_account_without_a_manifest_cannot_be_authorized(machine: Machine) -> None:
    linked(machine)
    (machine.store / "accounts" / "insta" / "account.yaml").unlink()

    refused(machine, 4, "ACCOUNT_NOT_FOUND", *AUTHORIZE)


# A stop order never misses its cap.


@pytest.mark.parametrize(
    ("provider", "unit"),
    [("E", "usd"), ("e", "USD"), ("sk-abc123", "usd"), ("e", SECRET.lower()), ("e e", "usd")],
)
def test_a_service_or_unit_that_is_not_canonical_is_refused(
    machine: Machine, provider: str, unit: str
) -> None:
    linked(machine)
    order = ("project", "set-budget", "uno", "--source", "m", "--daily", "10", "--monthly", "5")
    machine.ok(*order, "--provider", "e", "--unit", "usd")

    stop = ("project", "set-budget", "uno", "--provider", provider, "--unit", unit)
    document = refused(machine, 3, "MANIFEST_INVALID", *stop, *LIMITS)

    assert SECRET.lower() not in json.dumps(document)
    assert "sk-abc123" not in json.dumps(document)


def _twice_in_capitals(path: Path) -> None:
    content = yaml.safe_load(path.read_text())
    content["budgets"].append(content["budgets"][0] | {"unit": "CREDITS"})
    path.write_text(yaml.safe_dump(content))


FUTURE = "2999-01-01T00:00:00+00:00"
NEVER = "9999-99-99T99:99:99Z"
SPOILT_BY_HAND = {
    "budgets that differ in case": _twice_in_capitals,
    "capital provider": _entry("budgets", lambda e: e.update(provider="ElevenLabs")),
    "blank source": _entry("authorizations", lambda e: e.update(source="   ")),
    "impossible grant": _entry("authorizations", lambda e: e.update(granted_at=NEVER)),
    "future grant": _entry("authorizations", lambda e: e.update(granted_at=FUTURE)),
    "impossible revocation": _entry("authorizations", lambda e: e.update(revoked_at=NEVER)),
    "blank budget source": _entry("budgets", lambda e: e.update(source=" ")),
    "impossible budget date": _entry("budgets", lambda e: e.update(authorized_at=NEVER)),
    "future budget date": _entry("budgets", lambda e: e.update(authorized_at=FUTURE)),
}


@pytest.mark.parametrize("spoil", SPOILT_BY_HAND.values(), ids=SPOILT_BY_HAND)
def test_a_permission_edited_into_nonsense_permits_nothing(
    machine: Machine, spoil: Callable[[Path], object]
) -> None:
    folder = linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    machine.ok(*BUDGET, *LIMITS)
    spoil(folder / "project.yaml")

    with pytest.raises(CommandError) as raised:
        publishing_approval("uno", "insta")
    assert raised.value.code == "MANIFEST_INVALID"
    with pytest.raises(CommandError):
        spending_limit("uno", "elevenlabs", "credits")


def test_a_grant_from_a_clock_slightly_ahead_is_accepted(machine: Machine) -> None:
    folder = linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    soon = (datetime.now(UTC) + timedelta(minutes=1)).isoformat(timespec="seconds")
    _entry("authorizations", lambda e: e.update(granted_at=soon))(folder / "project.yaml")

    assert publishing_approval("uno", "insta").required is False


# Archived, paused and disabled.


@pytest.mark.parametrize("args", [AUTHORIZE, (*BUDGET, *LIMITS)])
@pytest.mark.parametrize("extra", [(), ("--dry-run",)])
def test_an_archived_project_accepts_no_new_permission(
    machine: Machine, args: tuple[str, ...], extra: tuple[str, ...]
) -> None:
    linked(machine)
    machine.ok("project", "archive", "uno")

    refused(machine, 5, "INVALID_TRANSITION", *args, *extra)


def test_an_archived_project_may_still_revoke(machine: Machine) -> None:
    linked(machine)
    machine.ok(*AUTHORIZE)
    machine.ok("project", "archive", "uno")

    assert machine.ok(*REVOKE)["data"]["changed"] is True


def _order(*args: str) -> Callable[[Machine], object]:
    return lambda m: m.ok(*args)


BLOCKS: dict[str, Callable[[Machine], object]] = {
    "store_paused": lambda m: (m.store / "PAUSE").write_text(""),
    "project_paused": _order("project", "pause", "uno"),
    "project_archived": _order("project", "archive", "uno"),
}


@pytest.mark.parametrize("reason", BLOCKS)
def test_a_project_that_may_not_send_has_no_permission(machine: Machine, reason: str) -> None:
    linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    machine.ok(*BUDGET, *LIMITS)
    assert publishing_approval("uno", "insta").reason is None
    assert spending_limit("uno", "elevenlabs", "credits").reason is None

    BLOCKS[reason](machine)

    approval = publishing_approval("uno", "insta")
    assert (approval.allowed, approval.required, approval.reason) == (False, True, reason)
    limit = spending_limit("uno", "elevenlabs", "credits")
    assert (limit.daily, limit.monthly, limit.allowed, limit.reason) == (0, 0, False, reason)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        (
            {
                "publishing": {
                    "enabled": False,
                    "runner": "local",
                    "max_per_day": None,
                    "stale_after_h": None,
                    "slots": [],
                    "reserve_after": None,
                }
            },
            "account_disabled",
        ),
        ({"credential_status": "invalid"}, "credential_invalid"),
        ({"timezone": "Europe/Madri"}, "timezone_invalid"),
    ],
)
def test_an_account_that_cannot_publish_gets_no_standing_permission(
    machine: Machine, changes: dict[str, object], reason: str
) -> None:
    linked(machine)
    machine.ok(*AUTHORIZE)
    enable(machine, "insta", **changes)

    approval = publishing_approval("uno", "insta")

    assert (approval.allowed, approval.reason) == (False, reason)


def test_without_a_standing_authorization_or_a_budget_the_reason_says_so(
    machine: Machine,
) -> None:
    linked(machine)
    enable(machine)

    assert publishing_approval("uno", "insta").reason == "no_standing_authorization"
    assert spending_limit("uno", "elevenlabs", "credits").reason == "no_budget"


# Nothing typed in the wrong place is repeated.


@pytest.mark.parametrize(
    "args",
    [
        [*create_order(), SECRET],
        [*create_order(), f"--{SECRET}"],
        [*create_order(), f"--token={SECRET}"],
        create_order(platform=SECRET),
        create_order(runner=SECRET),
        [SECRET],
        ["account", SECRET],
        [*BUDGET, "--daily", SECRET, "--monthly", "1", "--source", "m"],
        ["project", "pause", "uno", "--actor", SECRET],
        ["doctor", "--profile", SECRET],
        ["--version", SECRET],
    ],
)
@pytest.mark.parametrize("human", [False, True])
def test_a_usage_error_never_repeats_what_was_typed(
    machine: Machine, args: list[str], human: bool
) -> None:
    machine.capsys.readouterr()

    exit_code = execute(create_app(), ["--human", *args] if human else args)

    output = machine.capsys.readouterr()
    assert exit_code == 2
    assert "USAGE_ERROR" in output.out
    assert SECRET not in output.out + output.err
    assert tree(machine.store) == {}


def test_a_usage_error_still_says_what_is_wrong(machine: Machine) -> None:
    def reason(*args: str) -> str:
        document = machine.run(*args)[1]
        text: str = document["error"]["details"]["reason"]
        return text

    assert "--source" in reason(*AUTHORIZE[:-2])
    assert "--actor" in reason("project", "pause", "uno", "--actor", "x1")
    assert "owner" in reason("project", "pause", "uno", "--actor", "x1")
    assert "--daily" in reason(*BUDGET, "--daily", "x1", "--monthly", "1", "--source", "m")
    assert "--actor" in reason("project", "pause", "uno", "--actr", "x1")
    assert "extra argument" in reason("project", "pause", "uno", "x1")


@pytest.mark.parametrize(
    "value", ["sk-abc123", "instagram-main", "Instagram", "SK_LIVE_ABC", "A" * 17, "_A", "A_"]
)
def test_a_credential_name_looks_like_an_environment_variable(machine: Machine, value: str) -> None:
    document = refused(machine, 3, "INVALID_CREDENTIAL_REF", *create_order(credential_ref=value))

    assert value not in json.dumps(document["error"]["details"])


# Linking again.


def test_linking_an_account_again_does_not_revive_its_permission(machine: Machine) -> None:
    folder = linked(machine)
    enable(machine)
    machine.ok(*AUTHORIZE)
    path = folder / "project.yaml"
    content = yaml.safe_load(path.read_text()) | {"accounts": []}
    path.write_text(yaml.safe_dump(content))
    before = tree(machine.store)
    plan = machine.ok("project", "add-account", "uno", "insta", "--dry-run")["data"]["plan"]
    assert (plan["from"], plan["to"]) == ("standing:*", "none")
    assert tree(machine.store) == before

    machine.ok("project", "add-account", "uno", "insta")

    (entry,) = shown(machine)["authorizations"]
    assert entry["revoked_at"] is not None
    assert entry["source"] == "msg-1"
    assert publishing_approval("uno", "insta").required is True
    event = machine.events()[-1]
    assert (event["type"], event["source"], event["subject_id"]) == (
        "authorization.revoked",
        "relink",
        "insta",
    )
