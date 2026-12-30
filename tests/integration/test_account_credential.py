"""The credential of an account that the network rejects, and `mcc doctor --account` (story 5.5)."""

import json
from typing import Any

import httpx
import pytest

from mcc.publishing import wiring
from mcc.shared.api import CommandError
from mcc.workspace.api import ProjectChange, note_change
from mcc.workspace.application.accounts import Accounts
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_reconcile as reconciles
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_queue_plan as plans
from tests.integration import test_queue_send as sends
from tests.integration import test_send_permission as sending
from tests.support.instagram import FakeInstagram, error, lost

Machine = state.Machine
machine = state.machine
tree = state.tree
video, clock, network = sends.video, sends.clock, sends.network
add, settings, refused = plans.add, plans.settings, reconciles.refused
TICK = sends.TICK
DOCTOR = ("doctor", "--online", "--account", "insta")
REJECTIONS = [(401, 100, None), (401, 190, None), (403, 200, None), (400, 190, None)]


def status(m: Machine, account: str = "insta") -> str:
    found: str = m.ok("account", "show", account)["data"]["account"]["credential_status"]
    return found


@pytest.mark.parametrize("where", ["accounts", "upload", "recent", "publish"])
@pytest.mark.parametrize("fault", REJECTIONS)
def test_a_rejection_stops_the_account_and_says_how_to_go_on(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    where: str,
    fault: tuple[int, int, int | None],
) -> None:
    add(machine, video, "una", -1)
    add(machine, video + b"\0", "otra", -0.5)
    settings(machine, max_per_day=5)
    network.faults[where] = lambda n: error(*fault)

    document = refused(machine, 8, "AUTH_REJECTED", *TICK)

    assert status(machine) == "invalid"
    hint = document["error"]["hint"]
    assert "INSTAGRAM_MAIN" in hint
    assert "mcc doctor --online --account insta --execute" in hint
    event = machine.events()[-1]
    assert (event["type"], event["subject_id"]) == ("account.credential_rejected", "insta")
    assert "secreto" not in json.dumps(document) + json.dumps(event)
    # The next one does not reach the network, though it is due.
    network.requests.clear()
    network.faults.clear()
    before = tree(machine.store)
    refused(machine, 8, "AUTH_REJECTED", *TICK)
    assert (network.requests, tree(machine.store)) == ([], before)


def test_a_blocked_application_stops_it_without_proposing_another_key(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    network.faults["container"] = lambda n: error(400, 200, 5258005)

    hint = refused(machine, 8, "AUTH_REJECTED", *TICK)["error"]["hint"]

    assert status(machine) == "invalid"
    assert "revisar su aplicación" in hint and "renovarla" not in hint


@pytest.mark.parametrize("answer", [lost, lambda: error(500, 2), lambda: error(403, 4)])
def test_a_network_that_fails_or_a_limit_says_nothing_of_the_credential(
    machine: Machine, video: bytes, network: FakeInstagram, answer: Any
) -> None:
    add(machine, video, "una", -1)
    network.faults["recent"] = lambda n: answer()

    refused(machine, 8, "PROVIDER_UNAVAILABLE", *TICK)

    assert status(machine) == "unknown"


SOMEBODY = {
    "no body": lambda: httpx.Response(403, text="Forbidden"),
    "unknown failure": lambda: error(403, 1),
    "passing failure": lambda: error(403, 2, is_transient=True),
    "limit of posts": lambda: error(403, 9, 2207042),
}


@pytest.mark.parametrize("where", ["container", "upload", "recent"])
@pytest.mark.parametrize("answer", SOMEBODY.values(), ids=SOMEBODY)
def test_a_403_that_does_not_blame_the_credential_stops_nothing(
    machine: Machine, video: bytes, network: FakeInstagram, where: str, answer: Any
) -> None:
    add(machine, video, "una", -1)
    network.faults[where] = lambda n: answer()

    refused(machine, 8, "PROVIDER_UNAVAILABLE", *TICK)

    assert (status(machine), network.calls[where]) == ("unknown", 1)


UNCLEAR = {
    "no body": lambda: httpx.Response(401, text="x"),
    "no code": lambda: httpx.Response(401, json={"error": {"message": "x"}}),
    "another code": lambda: error(401, 2500),
    "passing": lambda: error(401, 190, is_transient=True),
}


@pytest.mark.parametrize("answer", UNCLEAR.values(), ids=UNCLEAR)
def test_a_rejected_order_that_is_not_a_clear_no_is_a_doubt_and_stops_the_account(
    machine: Machine, video: bytes, network: FakeInstagram, answer: Any
) -> None:
    add(machine, video, "una", -1)
    network.faults["publish"] = lambda n: answer()

    document = refused(machine, 9, "PUBLICATION_UNKNOWN", *TICK)

    assert document["data"]["publication"]["status"] == "publishing"
    assert status(machine) == "invalid"
    hint = document["error"]["hint"]
    assert "mcc publish reconcile" in hint and "mcc doctor --online" in hint


@pytest.mark.parametrize("order", [TICK, (*DOCTOR, "--execute")])
def test_the_rejection_is_told_also_when_the_account_cannot_be_stopped(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    order: tuple[str, ...],
) -> None:
    def fail(*args: object) -> None:
        raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no se puede escribir", "x")

    add(machine, video, "una", -1)
    monkeypatch.setattr(Accounts, "set_credential_status", fail)
    network.faults["accounts"] = lambda n: error(401, 190)

    document = refused(machine, 8, "AUTH_REJECTED", *order)

    hint = document["error"]["hint"]
    assert "No se ha podido parar la cuenta: no se puede escribir" in hint
    assert document["data"]["changed"] is (order == TICK)


def test_an_unreadable_account_does_not_hide_the_rejection(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)

    def answer(number: int) -> httpx.Response:
        (machine.store / "accounts" / "insta" / "account.yaml").write_text("a: [")
        return error(401, 190)

    network.faults["upload"] = answer
    document = refused(machine, 8, "AUTH_REJECTED", *TICK)
    assert document["data"]["publication"]["status"] == "failed"


def test_a_history_that_cannot_be_written_does_not_hide_that_it_stopped(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = note_change

    def note(project_id: str, change: ProjectChange) -> Any:
        if change.type.startswith("account."):
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no se puede escribir", "x")
        return real(project_id, change)

    add(machine, video, "una", -1)
    monkeypatch.setattr(wiring, "note_change", note)
    network.faults["upload"] = lambda n: error(401, 190)

    found = refused(machine, 8, "AUTH_REJECTED", *TICK)["error"]

    assert status(machine) == "invalid"
    assert "No se ha podido" not in found["hint"]
    assert found["details"]["warnings"] == ["EVENT_NOT_RECORDED"]


def test_the_rejection_of_the_old_credential_does_not_stop_the_new_one(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)

    def answer(number: int) -> httpx.Response:
        new = {"credential_ref": "NUEVA", "credential_status": "valid"}
        sending.account_file(machine, lambda a: a.update(new))
        return error(401, 190)

    network.faults["upload"] = answer
    hint = refused(machine, 8, "AUTH_REJECTED", *TICK)["error"]["hint"]
    assert (status(machine), "ya usa otra credencial" in hint) == ("valid", True)


def test_the_credential_of_another_network_is_never_sent(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    order = ("account", "create", "canal", "--platform", "youtube", "--handle", "@uno")
    machine.ok(*order, "--timezone", "Europe/Madrid", "--credential-ref", "INSTAGRAM_MAIN")

    doctor = ("doctor", "--online", "--account", "canal")
    refused(machine, 3, "PUBLICATION_INVALID", *doctor)
    refused(machine, 3, "PUBLICATION_INVALID", *doctor, "--execute")

    assert (network.requests, status(machine, "canal")) == ([], "unknown")


def test_another_account_goes_on(machine: Machine, video: bytes, network: FakeInstagram) -> None:
    add(machine, video, "una", -1)
    permissions.account(machine, "ajena")
    path = machine.store / "accounts" / "ajena" / "account.yaml"
    sending.edit_yaml(path, lambda a: a.update(credential_status="invalid"))

    machine.ok(*TICK)

    assert (status(machine), status(machine, "ajena")) == ("unknown", "invalid")


def test_a_rejection_while_reconciling_also_stops_it(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = add(machine, video, "una", -1)
    network.faults["publish"] = lambda n: lost()
    machine.run(*TICK)
    network.faults["recent"] = lambda n: error(401, 190)

    refused(machine, 8, "AUTH_REJECTED", *schedules.order("reconcile", video_id, "--execute"))

    assert status(machine) == "invalid"


def test_the_doctor_starts_it_again_and_does_not_turn_it_on(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    sending.account_file(machine, lambda a: a.update(credential_status="invalid"))
    settings(machine, enabled=False)
    before = tree(machine.store)

    data = machine.ok(*DOCTOR)["data"]
    assert (data["changed"], data["plan"]) == (False, {"reads": "assigned_accounts"})
    assert (network.requests, tree(machine.store)) == ([], before)

    document = machine.ok(*DOCTOR, "--execute")
    assert dict(network.calls) == {"accounts": 1}
    assert (document["data"]["changed"], document["meta"]["executed"]) == (True, True)
    assert (status(machine), document["data"]["enabled"]) == ("valid", False)
    assert machine.ok(*DOCTOR, "--execute")["data"]["changed"] is False
    settings(machine, enabled=True)
    machine.ok(*TICK)


def test_the_doctor_stops_it_only_for_a_rejection(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    network.faults["accounts"] = lambda n: lost()
    refused(machine, 8, "PROVIDER_UNAVAILABLE", *DOCTOR, "--execute")
    assert status(machine) == "unknown"
    network.faults["accounts"] = lambda n: error(401, 190)
    document = refused(machine, 8, "AUTH_REJECTED", *DOCTOR, "--execute")
    assert document["data"]["credential_status"] == status(machine) == "invalid"
    network.faults.clear()
    sending.account_file(machine, lambda a: a.update(handle="@nadie"))
    refused(machine, 4, "ACCOUNT_NOT_FOUND", *DOCTOR, "--execute")
    assert status(machine) == "invalid"


def test_the_doctor_asks_from_the_machine_that_sends(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    settings(machine, runner="cloud")
    refused(machine, 5, "NOT_THE_RUNNER", *DOCTOR, "--execute")
    refused(machine, 4, "ACCOUNT_NOT_FOUND", "doctor", "--online", "--account", "otra")
    for wrong in (
        ("doctor", "--account", "insta"),
        ("doctor", "--execute"),
        (*DOCTOR, "--integration", "elevenlabs"),
    ):
        refused(machine, 2, "USAGE_ERROR", *wrong)
    assert network.requests == []
