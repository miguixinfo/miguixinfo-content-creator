"""`mcc queue tick --execute` against a fake Instagram (story 5.4, part c)."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcc.integrations.api import resolve_credential
from mcc.publishing import wiring
from mcc.publishing.adapters.outbound.instagram import Instagram
from mcc.publishing.application.preflight import Examination, Preflight
from mcc.publishing.application.send import SETTLE_S
from mcc.shared.api import CommandError
from mcc.workspace.adapters.outbound.manifests import TextFolder
from mcc.workspace.api import Written
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_queue_plan as plans
from tests.integration import test_send_permission as sending
from tests.support.instagram import FakeInstagram, error, first, form, lost
from tests.support.video_files import make

Machine = state.Machine
machine = state.machine
tree = state.tree
add, change, settings = plans.add, plans.change, plans.settings
TICK = ("queue", "tick", "--account", "insta", "--execute")
LINK = "https://www.instagram.com/reel/P9001/"


@dataclass
class Clock:
    """Time only passes when somebody sleeps; `during` runs in the long wait."""

    now: datetime = plans.NOON
    seconds: float = 0.0
    waits: list[float] = field(default_factory=list)
    during: Callable[[], None] = lambda: None

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.seconds += seconds
        self.now += timedelta(seconds=seconds)
        if seconds > 20:
            self.during()


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return make(tmp_path_factory.mktemp("files") / "v.mp4", frames=20, fps=5).read_bytes()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture(autouse=True)
def network(monkeypatch: pytest.MonkeyPatch, clock: Clock, machine: Machine) -> FakeInstagram:
    """Every test talks to the fake: whatever is not it has no transport to go through."""
    fake = FakeInstagram()
    resolve = resolve_credential
    monkeypatch.setattr(
        wiring, "_publisher", lambda: Instagram(resolve, clock.sleep, fake.transport())
    )
    monkeypatch.setattr(wiring, "_sleep", clock.sleep)
    monkeypatch.setattr(wiring, "_clock", lambda: clock.seconds)
    monkeypatch.setattr(wiring, "_now", lambda: clock.now)
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)
    monkeypatch.setenv("MCC_HOST_ROLE", "local")
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")
    return fake


def stored(m: Machine, slug: str = "una", project_id: str = "uno") -> dict[str, Any]:
    found: dict[str, Any] = json.loads(schedules.path_in(m, project_id, slug).read_text())
    return found


def failed(m: Machine, exit_code: int, code: str) -> dict[str, Any]:
    result, document = m.run(*TICK)
    assert (result, document["error"]["code"]) == (exit_code, code), document
    text = json.dumps(document)
    assert "secreto" not in text and "graph.facebook" not in text
    return document


def ended(m: Machine, status: str, outcome: str, slug: str = "una") -> dict[str, Any]:
    publication = stored(m, slug)
    assert (publication["status"], publication["attempts"][-1]["outcome"]) == (status, outcome)
    attempt: dict[str, Any] = publication["attempts"][-1]
    return attempt


def types(m: Machine) -> list[str]:
    return [e["type"] for e in m.events() if e["type"].startswith("publication.")]


def test_one_goes_out_with_everything_written_down(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock
) -> None:
    add(machine, video, "una", -1)
    started = clock.now

    document = machine.ok(*TICK)

    publication = stored(machine)
    attempt = publication["attempts"][0]
    assert (publication["status"], publication["post_id"]) == ("published", "9001")
    assert publication["url"] == LINK
    assert publication["published_at"] == clock.now.isoformat()
    assert attempt["started_at"] == started.isoformat()
    assert (attempt["remote_handle"], attempt["outcome"]) == ("1001", "published")
    assert datetime.fromisoformat(attempt["commit_started_at"]) - started >= timedelta(
        seconds=SETTLE_S
    )
    data = document["data"]
    assert (data["changed"], document["meta"]["executed"]) == (True, True)
    assert (data["publication"]["status"], data["publication"]["url"]) == ("published", LINK)
    assert form(network.sent("publish")[0]) == {"creation_id": "1001"}
    once = ("accounts", "container", "upload", "recent", "publish", "link")
    assert dict(network.calls) == dict.fromkeys(once, 1) | {"status": 2}
    assert [kind for kind, _ in network.requests][-3:] == ["recent", "publish", "link"]
    assert types(machine)[-2:] == ["publication.sending", "publication.published"]
    assert network.sent("upload")[0].content == video
    assert all("authorization" not in r.headers for _, r in network.requests)


def test_each_run_sends_one_the_oldest_first_and_writes_only_in_its_project(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    add(machine, video + b"\0", "antigua", -3, "dos")
    change(machine, "antigua", "dos", caption="Otro texto")
    add(machine, video + b"\0\0", "tercera", -0.5)
    settings(machine, max_per_day=2)
    other = tree(machine.store / "projects" / "uno")

    assert machine.ok(*TICK)["data"]["publication"]["project_id"] == "dos"
    assert tree(machine.store / "projects" / "uno") == other
    assert stored(machine, "antigua", "dos")["status"] == "published"
    assert machine.ok(*TICK)["data"]["publication"]["project_id"] == "uno"
    # The limit counts those of both projects.
    before = tree(machine.store)
    last = machine.ok(*TICK)["data"]
    assert (last["changed"], tree(machine.store)) == (False, before)
    assert [i["code"] for i in last["plan"]["impediments"]] == ["daily_limit_reached"]
    assert network.calls["publish"] == 2


def test_with_nothing_due_it_ends_well_without_a_call(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", 1)

    data = machine.ok(*TICK)["data"]

    assert (data["changed"], data["plan"]["publication"], network.requests) == (False, None, [])


@pytest.mark.parametrize(
    ("how", "exit_code", "code"),
    [
        ("runner", 5, "NOT_THE_RUNNER"),
        ("disabled", 6, "AUTHORIZATION_REQUIRED"),
        ("store", 5, "INVALID_TRANSITION"),
        ("project", 5, "INVALID_TRANSITION"),
        ("file", 5, "RENDER_CHANGED"),
    ],
)
def test_what_stops_it_stops_before_the_network_and_before_writing(
    machine: Machine, video: bytes, network: FakeInstagram, how: str, exit_code: int, code: str
) -> None:
    add(machine, video, "una", -1)
    if how == "runner":
        settings(machine, runner="cloud")
    elif how == "disabled":
        settings(machine, enabled=False)
    elif how == "store":
        (machine.store / "PAUSE").write_text("")
    elif how == "project":
        machine.ok("project", "pause", "uno")
    elif how == "file":
        render(machine).write_bytes(video + b"x")
    before = tree(machine.store)

    failed(machine, exit_code, code)

    assert (network.requests, tree(machine.store)) == ([], before)


def render(m: Machine, slug: str = "una") -> Path:
    found = list(schedules.path_in(m, "uno", slug).parents[1].rglob("v001.mp4"))
    assert len(found) == 1
    return found[0]


UNCLEAR: dict[str, Callable[[], httpx.Response]] = {
    "lost": lost,
    "500": lambda: error(500, 1),
    "transient": lambda: error(400, 9007, is_transient=True),
    "its own failure": lambda: error(400, 2),
    "limited": lambda: error(403, 4, 2207051),
    "429": lambda: error(429, 100),
    "408": lambda: error(408, 100),
    "limit of the account": lambda: error(400, 80002),
    "limit of the application": lambda: error(403, 341),
    "passing": lambda: error(400, 24, 2207008),
    "unheard of": lambda: error(400, 123456),
    "without a code": lambda: httpx.Response(400, json={"error": {"message": "secreto"}}),
    "not of Meta": lambda: httpx.Response(403, text="secreto"),
    "without an id": lambda: httpx.Response(200, json={}),
    "redirected": lambda: httpx.Response(302, headers={"location": "https://x.test/secreto"}),
}


@pytest.mark.parametrize("how", UNCLEAR)
def test_an_unclear_answer_leaves_it_in_doubt_and_never_sends_it_again(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, how: str
) -> None:
    add(machine, video, "una", -1)
    network.faults["publish"] = lambda n: UNCLEAR[how]()

    document = failed(machine, 9, "PUBLICATION_UNKNOWN")

    attempt = ended(machine, "publishing", "unknown")
    assert attempt["commit_started_at"] is not None
    assert "PUBLICATION_UNKNOWN" in attempt["error"]
    assert document["data"]["publication"]["status"] == "publishing"
    assert (network.calls["publish"], types(machine)[-1]) == (1, "publication.unknown")
    # Neither now nor another day.
    before = tree(machine.store)
    for _ in range(2):
        assert machine.ok(*TICK)["data"]["changed"] is False
        clock.now += timedelta(days=1)
    assert (network.calls["publish"], tree(machine.store)) == (1, before)


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        ((400, 9007, 2207027), "PROVIDER_UNAVAILABLE"),
        ((400, 100, None), "PROVIDER_UNAVAILABLE"),
        ((401, 190, None), "AUTH_REJECTED"),
        ((403, 200, None), "AUTH_REJECTED"),
        ((400, 1, 5258005), "AUTH_REJECTED"),
    ],
)
def test_a_clear_refusal_is_known_not_to_have_gone_out(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    fault: tuple[int, int, int | None],
    code: str,
) -> None:
    add(machine, video, "una", -1)
    network.faults["publish"] = lambda n: error(*fault)

    failed(machine, 8, code)

    assert str(fault[1]) in ended(machine, "failed", "rejected")["error"]
    assert network.calls["publish"] == 1
    # It does not count in the limit, and nothing sends it by itself.
    if code == "AUTH_REJECTED":  # which stops the account (story 5.5)
        sending.account_file(machine, lambda a: a.update(credential_status="valid"))
    data = machine.ok(*TICK)["data"]
    assert (data["account"]["sent_today"], data["plan"]["publication"]) == (0, None)


def test_the_link_may_be_missing(machine: Machine, video: bytes, network: FakeInstagram) -> None:
    add(machine, video, "una", -1)
    network.faults["link"] = lambda n: lost()

    machine.ok(*TICK)

    publication = stored(machine)
    assert (publication["status"], publication["url"]) == ("published", None)


def test_four_failed_uploads_are_repeated_and_a_fifth_one_ends_it(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    network.faults["upload"] = first(4, lost)
    machine.ok(*TICK)
    assert (stored(machine)["status"], network.calls["upload"]) == ("published", 5)

    add(machine, video + b"\0", "otra", -1)
    change(machine, "otra", caption="Otro texto")
    settings(machine, max_per_day=2)
    network.faults["upload"] = lambda n: lost()
    failed(machine, 8, "PROVIDER_UNAVAILABLE")
    ended(machine, "failed", "rejected", "otra")
    assert (network.calls["upload"], network.calls["publish"]) == (10, 1)


@pytest.mark.parametrize("fault", [(401, 190, None), (403, 10, None), (400, 200, 5258005)])
def test_a_rejected_credential_is_not_insisted_on(
    machine: Machine, video: bytes, network: FakeInstagram, fault: tuple[int, int, int | None]
) -> None:
    add(machine, video, "una", -1)
    network.faults["upload"] = lambda n: error(*fault)

    failed(machine, 8, "AUTH_REJECTED")

    ended(machine, "failed", "rejected")
    assert (network.calls["upload"], network.calls["publish"]) == (1, 0)


AUTHORIZE = ("project", "authorize", "uno", "insta")


@pytest.mark.parametrize("when", ["upload", "wait"])
@pytest.mark.parametrize("how", ["store", "project", "disabled", "revoked", "history"])
def test_what_changes_while_it_uploads_or_waits_stops_the_order(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, how: str, when: str
) -> None:
    add(machine, video, "una", -1)
    machine.ok(*AUTHORIZE, "--mode", "per_video", "--source", "a")
    done: list[bool] = []

    def act() -> None:
        if done:
            return
        if how == "store":
            (machine.store / "PAUSE").write_text("")
        elif how == "project":
            assert machine.start("project", "pause", "uno").wait(60) == 0
        elif how == "disabled":
            assert machine.start("publish", "disable", "--account", "insta").wait(60) == 0
        elif how == "revoked":
            assert machine.start(*AUTHORIZE, "--revoke", "--source", "b").wait(60) == 0
        else:
            # Another machine won the manifest: only the event tells.
            event = sending.line("authorization.revoked", "insta", sending.later())
            sending.record(machine, event)
        done.append(True)

    if when == "wait":
        clock.during = act
    else:

        def during(number: int) -> None:
            act()

        network.faults["upload"] = during

    if how in ("revoked", "history", "disabled"):
        failed(machine, 6, "AUTHORIZATION_REQUIRED")
    else:
        failed(machine, 5, "INVALID_TRANSITION")

    assert done == [True]
    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize(
    ("how", "exit_code", "code"),
    [("pause", 5, "INVALID_TRANSITION"), ("disable", 6, "AUTHORIZATION_REQUIRED")],
)
def test_a_pause_or_a_switch_off_in_the_last_moment_stops_the_order(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
    exit_code: int,
    code: str,
) -> None:
    add(machine, video, "una", -1)
    write = TextFolder.write

    def pausing(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        written = write(self, name, content, previous)
        if json.loads(content)["attempts"][-1]["commit_started_at"] is None or done:
            return written
        done.append(how)
        if how == "pause":
            (machine.store / "PAUSE").write_text("")
        else:
            assert machine.start("publish", "disable", "--account", "insta").wait(60) == 0
        return written

    done: list[str] = []
    monkeypatch.setattr(TextFolder, "write", pausing)

    failed(machine, exit_code, code)

    assert ended(machine, "failed", "rejected")["commit_started_at"] is not None
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("landed", [False, True])
def test_without_the_time_of_the_order_written_there_is_no_order(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    landed: bool,
) -> None:
    add(machine, video, "una", -1)
    write = TextFolder.write

    def failing(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        last = json.loads(content)["attempts"][-1]
        if last["commit_started_at"] is not None and last["outcome"] == "pending":
            if landed:
                write(self, name, content, previous)
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no", "no")
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", failing)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE")

    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("when", ["upload", "wait"])
def test_an_attempt_that_another_machine_rewrote_is_left_alone(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, when: str
) -> None:
    add(machine, video, "una", -1)
    path = schedules.path_in(machine, "uno", "una")
    theirs: list[bytes] = []

    def rewrite(number: int = 0) -> None:
        document = json.loads(path.read_text())
        document["attempts"][-1] |= {"attempt_id": "otro", "host_id": "otra"}
        path.write_text(json.dumps(document))
        theirs.append(path.read_bytes())

    if when == "wait":
        clock.during = rewrite
    else:
        network.faults["upload"] = rewrite

    failed(machine, 5, "REVISION_CONFLICT")

    assert path.read_bytes() == theirs[-1]
    assert network.calls["publish"] == 0


def test_the_bytes_that_were_checked_are_the_ones_that_go(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    file = render(machine)

    def replace(number: int) -> None:
        file.write_bytes(b"otro")

    network.faults["accounts"] = replace

    # The new file also stops the order: it is not the approved one.
    failed(machine, 5, "RENDER_CHANGED")

    assert network.sent("upload")[0].content == video
    assert network.calls["publish"] == 0


def test_what_the_account_already_has_is_left_in_doubt(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)
    change(machine, "una", caption="Más  allá\n#uno")
    # The same text, with its accent and its spaces in another form.
    network.captions = ["Otra", "Ma\u0301s allá #uno "]

    failed(machine, 9, "PUBLICATION_UNKNOWN")

    attempt = ended(machine, "publishing", "unknown")
    assert (attempt["commit_started_at"], network.calls["publish"]) == (None, 0)
    assert "501" in attempt["error"]
    assert machine.ok(*TICK)["data"]["changed"] is False


@pytest.mark.parametrize(
    "answer", [lost, lambda: httpx.Response(200, json={"data": ["x"]})], ids=["lost", "odd"]
)
def test_if_the_account_cannot_be_asked_there_is_no_order(
    machine: Machine, video: bytes, network: FakeInstagram, answer: Callable[[], httpx.Response]
) -> None:
    add(machine, video, "una", -1)
    network.faults["recent"] = lambda n: answer()

    failed(machine, 8, "PROVIDER_UNAVAILABLE")

    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("minutes", [0, 59])
@pytest.mark.parametrize("ordered", [False, True])
def test_an_open_attempt_stops_every_other_send(
    machine: Machine, video: bytes, network: FakeInstagram, minutes: int, ordered: bool
) -> None:
    add(machine, video, "una", -1)
    add(machine, video + b"\0", "otra", -2)
    settings(machine, max_per_day=5)
    started = (plans.NOON - timedelta(minutes=minutes)).isoformat()
    attempt = plans.ATTEMPT | {"outcome": "pending", "started_at": started}
    attempt["commit_started_at"] = started if ordered else None
    change(machine, "otra", status="publishing", attempts=[attempt])
    before = tree(machine.store)

    failed(machine, 5, "SEND_IN_PROGRESS")

    assert (network.requests, tree(machine.store)) == ([], before)
    plan = machine.ok(*TICK[:-1])["data"]["plan"]
    assert "send_in_progress" in [i["code"] for i in plan["impediments"]]


def test_it_never_gives_the_order_when_the_attempt_is_almost_dead(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock
) -> None:
    add(machine, video, "una", -1)

    def asleep() -> None:
        clock.now += timedelta(minutes=56)

    clock.during = asleep

    failed(machine, 5, "INVALID_TRANSITION")

    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


def test_published_but_not_written_down_is_told_and_not_repeated(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(machine, video, "una", -1)
    write = TextFolder.write

    def failing(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        if json.loads(content)["status"] == "published":
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no", "no")
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", failing)

    document = failed(machine, 9, "PUBLICATION_UNKNOWN")

    assert document["error"]["details"] == {"post_id": "9001"}
    ended(machine, "publishing", "pending")
    failed(machine, 5, "SEND_IN_PROGRESS")
    assert network.calls["publish"] == 1


def test_a_key_of_its_own_is_sent_and_never_shown(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(machine, video, "una", -1)
    key = permissions.SECRET
    monkeypatch.setenv("MCC_SECRET_INSTAGRAM_MAIN", key)

    document = machine.ok(*TICK)

    assert network.sent("publish")[0].headers["authorization"] == f"Bearer {key}"
    assert key not in json.dumps(document)
    assert all(key.encode() not in f.read_bytes() for f in machine.store.rglob("*") if f.is_file())


def other(m: Machine, content: bytes, **changes: Any) -> None:
    """Another publication of the account, already as somebody else left it."""
    add(m, content + b"\0", "otra", -0.5)
    change(m, "otra", caption="Otro texto", **changes)


@pytest.mark.parametrize(
    ("minutes", "attempt_id", "ordered", "goes"),
    [(-1, "z", False, False), (1, "a", False, True), (1, "a", True, False), (0, "0", False, False)],
    ids=["earlier", "later", "later but ordered", "at once"],
)
def test_of_two_sends_at_once_the_first_one_goes_on(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    clock: Clock,
    minutes: int,
    attempt_id: str,
    ordered: bool,
    goes: bool,
) -> None:
    add(machine, video, "una", -1)
    other(machine, video)
    started = (clock.now + timedelta(minutes=minutes)).isoformat()
    theirs = plans.ATTEMPT | {
        "attempt_id": attempt_id,
        "started_at": started,
        "commit_started_at": started if ordered else None,
        "outcome": "pending",
    }

    clock.during = lambda: change(machine, "otra", status="publishing", attempts=[theirs])

    if goes:
        machine.ok(*TICK)
    else:
        failed(machine, 5, "SEND_IN_PROGRESS")
        ended(machine, "failed", "rejected")
    assert network.calls["publish"] == int(goes)


@pytest.mark.parametrize("limit", [1, 2])
def test_the_limit_is_looked_at_again_before_the_order(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, limit: int
) -> None:
    add(machine, video, "una", -1)
    other(machine, video)
    settings(machine, max_per_day=limit)
    sent = {"status": "published", "post_id": "1", "published_at": clock.now.isoformat()}
    clock.during = lambda: change(machine, "otra", **sent)

    if limit == 2:
        machine.ok(*TICK)
    else:
        failed(machine, 5, "SEND_IN_PROGRESS")
    assert network.calls["publish"] == limit - 1


def test_nothing_is_written_between_the_attempt_and_the_order(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    clock: Clock,
) -> None:
    """What another machine wrote meanwhile, not seen here yet, would be covered (INV-7.3)."""
    add(machine, video, "una", -1)
    network.faults["upload"] = first(4, lost)
    write, at = TextFolder.write, []

    def noting(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        at.append(clock.seconds)
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", noting)
    machine.ok(*TICK)

    assert at[1] - at[0] >= SETTLE_S


def test_an_order_not_safe_on_the_disk_is_not_given(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(machine, video, "una", -1)
    write = TextFolder.write

    def unsafe(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        return Written(write(self, name, content, previous).changed, synced=False)

    monkeypatch.setattr(TextFolder, "write", unsafe)

    failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE")

    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("how", ["runner", "credential"])
def test_an_account_that_changes_meanwhile_stops_the_order(
    machine: Machine, video: bytes, network: FakeInstagram, clock: Clock, how: str
) -> None:
    add(machine, video, "una", -1)
    if how == "runner":
        clock.during = lambda: settings(machine, runner="cloud")
    else:
        clock.during = lambda: sending.account_file(
            machine, lambda a: a.update(credential_ref="OTRA")
        )

    failed(machine, 5, "NOT_THE_RUNNER" if how == "runner" else "REVISION_CONFLICT")

    ended(machine, "failed", "rejected")
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("times", [2, 3])
def test_a_change_elsewhere_in_the_project_is_looked_at_again(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    times: int,
) -> None:
    add(machine, video, "una", -1)
    left = [0]
    look = Preflight.examine

    def changing(self: Preflight, *args: Any) -> Examination:
        found = look(self, *args)
        if left[0]:
            left[0] -= 1
            return Examination((("state_changed", ""),), (), found.publication)
        return found

    monkeypatch.setattr(Preflight, "examine", changing)
    clock.during = lambda: left.__setitem__(0, times)

    if times == 2:
        machine.ok(*TICK)
    else:
        failed(machine, 5, "INVALID_TRANSITION")
    assert network.calls["publish"] == int(times == 2)


@pytest.mark.parametrize("landed", [False, True])
def test_a_first_write_that_fails_leaves_no_open_attempt(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    landed: bool,
) -> None:
    add(machine, video, "una", -1)
    before = stored(machine)
    write = TextFolder.write

    def failing(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        if json.loads(content)["status"] == "publishing":
            if landed:
                write(self, name, content, previous)
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no", "no")
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", failing)

    document = failed(machine, 3, "CONTENT_ROOT_NOT_WRITABLE")

    assert network.requests == []
    if landed:
        ended(machine, "failed", "rejected")
        assert document["data"]["publication"]["status"] == "failed"
    else:
        assert stored(machine) == before


def test_a_pause_stops_the_next_repetition_of_the_upload(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    add(machine, video, "una", -1)

    def pausing(number: int) -> httpx.Response:
        (machine.store / "PAUSE").write_text("")
        return lost()

    network.faults["upload"] = pausing

    failed(machine, 5, "INVALID_TRANSITION")

    assert network.calls["upload"] == 1


@pytest.mark.parametrize("landed", [False, True])
@pytest.mark.parametrize("status", ["failed", "published"])
def test_an_ending_that_fails_once_is_written_again(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    landed: bool,
) -> None:
    add(machine, video, "una", -1)
    write, failures = TextFolder.write, [1]

    def failing(self: TextFolder, name: str, content: bytes, previous: bytes | None) -> Written:
        if json.loads(content)["status"] == status and failures:
            failures.pop()
            if landed:
                write(self, name, content, previous)
            raise CommandError("CONTENT_ROOT_NOT_WRITABLE", "no", "no")
        return write(self, name, content, previous)

    monkeypatch.setattr(TextFolder, "write", failing)
    if status == "failed":
        network.faults["publish"] = lambda n: error(400, 100)
        document = failed(machine, 8, "PROVIDER_UNAVAILABLE")
    else:
        document = machine.ok(*TICK)

    assert not failures
    assert stored(machine)["status"] == document["data"]["publication"]["status"] == status
    assert (network.calls["publish"], types(machine)[-1]) == (1, f"publication.{status}")
