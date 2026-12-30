"""`mcc publish preflight --upload` and the Instagram adapter (story 5.4, part b)."""

import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcc.cli.api import create_app, execute
from mcc.integrations.api import ProxyInjected, resolve_credential
from mcc.publishing import wiring
from mcc.publishing.adapters.outbound.instagram import POLLS, Instagram
from mcc.publishing.adapters.outbound.render_bytes import read_checked
from mcc.publishing.application.ports import Post, Recent, Target, UploadFailed
from mcc.publishing.application.upload import WAIT_S, Uploading
from mcc.shared.api import CommandError
from tests.integration import test_permissions as permissions
from tests.integration import test_project_state as state
from tests.integration import test_publish_draft as drafts
from tests.integration import test_publish_schedule as schedules
from tests.integration import test_send_permission as sending
from tests.integration import test_video as videos
from tests.support.instagram import FakeInstagram, error, first, form, lost
from tests.support.video_files import make

Machine = state.Machine
machine = state.machine
tree = state.tree
CAPTION = "Hola ñ & #uno"


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return make(tmp_path_factory.mktemp("files") / "v.mp4", frames=20, fps=5).read_bytes()


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture(autouse=True)
def network(monkeypatch: pytest.MonkeyPatch, waits: list[float], machine: Machine) -> FakeInstagram:
    """Every test talks to the fake: whatever is not it has no transport to go through."""
    fake = FakeInstagram()
    resolve = resolve_credential
    monkeypatch.setattr(
        wiring, "_publisher", lambda: Instagram(resolve, waits.append, fake.transport())
    )
    monkeypatch.setattr(wiring, "_sleep", waits.append)
    monkeypatch.setattr("mcc.studio.wiring.passed_control", lambda *a: True)
    monkeypatch.setenv("MCC_HOST_ROLE", "local")
    monkeypatch.setenv("MCC_CREDENTIALS_MODE", "proxy")
    return fake


def rehearse(video_id: str, *extra: str) -> list[str]:
    return schedules.order("preflight", video_id, "--upload", *extra)


def failed(m: Machine, video_id: str, exit_code: int, code: str) -> dict[str, Any]:
    document = drafts.refused(m, exit_code, code, rehearse(video_id, "--execute"))
    text = json.dumps(document)
    assert "secreto" not in text and "facebook" not in text
    details: dict[str, Any] = document["error"]["details"]
    return details


def test_a_rehearsal_uploads_the_approved_bytes_and_publishes_nothing(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video, CAPTION)
    machine.ok(*drafts.draft(video_id, "--caption", CAPTION, "--cover-at", "1.5"))
    sending.account_file(machine, lambda a: a["publishing"].update(enabled=False))
    before = tree(machine.store)

    document = machine.ok(*rehearse(video_id, "--execute"))
    data = document["data"]

    assert tree(machine.store) == before
    assert document["meta"]["executed"] is True
    assert data["plan"]["sha256"] == hashlib.sha256(video).hexdigest()
    assert data["upload"] == {"remote_handle": "1001", "attempts": 1}
    assert {i["code"] for i in data["impediments"]} == {"account_disabled", "not_scheduled"}
    assert data["ready"] is False
    assert dict(network.calls) == {"accounts": 1, "container": 1, "upload": 1, "status": 2}
    assert form(network.sent("container")[0]) == {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": CAPTION,
        "share_to_feed": "true",
        "is_ai_generated": "true",
        "thumb_offset": "1500",
    }
    upload = network.sent("upload")[0]
    assert upload.url.path.endswith("/1001")
    assert upload.content == video
    assert (upload.headers["offset"], upload.headers["file_size"]) == ("0", str(len(video)))
    # A slow answer is waited for: giving up would upload it all again.
    assert upload.extensions["timeout"]["read"] == 600
    assert network.sent("status")[0].extensions["timeout"]["read"] == 60


def test_without_execute_it_only_tells_what_it_would_upload(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id = schedules.ready(machine, video)

    data = machine.ok(*rehearse(video_id))["data"]

    assert data["plan"]["sha256"] == hashlib.sha256(video).hexdigest()
    assert (data["plan"]["runs_here"], data["upload"], network.requests) == (True, None, [])
    monkeypatch.delenv("MCC_HOST_ROLE")
    assert machine.ok(*rehearse(video_id))["data"]["plan"]["runs_here"] is False
    failed(machine, video_id, 5, "NOT_THE_RUNNER")
    drafts.refused(machine, 2, "USAGE_ERROR", schedules.order("preflight", video_id, "--execute"))
    assert network.requests == []


@pytest.mark.parametrize("how", ["store", "project", "credential", "limits"])
def test_what_would_stop_more_than_publishing_stops_the_rehearsal(
    machine: Machine, video: bytes, network: FakeInstagram, how: str
) -> None:
    video_id = schedules.ready(machine, video)
    code, exit_code = "INVALID_TRANSITION", 5
    if how == "store":
        (machine.store / "PAUSE").write_text("")
    elif how == "project":
        machine.ok("project", "pause", "uno")
    elif how == "credential":
        sending.account_file(machine, lambda a: a.update(credential_status="invalid"))
    else:
        drafts.put(machine, caption="#a " * 31)
        code, exit_code = "PUBLICATION_INVALID", 3

    failed(machine, video_id, exit_code, code)

    assert network.requests == []


FAULTS = {
    "lost": lost,
    "500": lambda: httpx.Response(500, text="secreto"),
    "refused": lambda: error(400, 100),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_a_failed_upload_is_repeated_up_to_five_times(
    machine: Machine, video: bytes, network: FakeInstagram, waits: list[float], fault: str
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults["upload"] = first(4, FAULTS[fault])
    assert machine.ok(*rehearse(video_id, "--execute"))["data"]["upload"]["attempts"] == 5
    assert (network.calls["upload"], network.calls["container"]) == (5, 5)
    assert waits.count(WAIT_S) == 4

    network.calls.clear()
    network.faults["upload"] = first(5, FAULTS[fault])
    details = failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")

    assert (details["attempts"], network.calls["upload"]) == (5, 5)
    assert network.calls["publish"] == 0


@pytest.mark.parametrize("kind", ["accounts", "container", "upload", "status"])
@pytest.mark.parametrize(
    "answer",
    [
        (401, 190, 463),
        (400, 190, None),
        (403, 200, None),
        (400, 200, 5258005),
        (400, 10, None),
        (400, 299, None),
    ],
    ids=["401", "token", "403", "blocked", "permission", "last permission"],
)
def test_a_rejected_credential_or_a_blocked_application_stops_at_once(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    kind: str,
    answer: tuple[int, int, int | None],
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults[kind] = lambda number: error(*answer)

    exit_code, document = machine.run(*rehearse(video_id, "--execute"))

    assert (exit_code, document["error"]["code"]) == (8, "AUTH_REJECTED")
    account = machine.ok("account", "show", "insta")["data"]["account"]
    assert account["credential_status"] == "invalid"
    assert network.calls[kind] == 1
    details = {"status": answer[0], "code": answer[1], "subcode": answer[2], "attempts": 1}
    assert document["error"]["details"] == details
    assert document["error"]["retryable"] is False
    hint = document["error"]["hint"]
    assert ("revisar su aplicación" in hint) is (answer[2] == 5258005)
    assert "secreto" not in json.dumps(document)


def test_what_the_container_refuses_is_not_repeated_and_what_passes_is(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults["container"] = lambda number: error(400, 100)
    assert failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")["attempts"] == 1
    network.calls.clear()
    network.faults["container"] = first(1, lambda: error(400, 2, is_transient=True))
    assert machine.ok(*rehearse(video_id, "--execute"))["data"]["upload"]["attempts"] == 2


def test_a_video_that_is_not_processed(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    network.statuses = ("ERROR",)
    assert failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")["attempts"] == 5
    network.calls.clear()
    network.calls.clear()
    network.statuses = ("EXPIRED",)
    assert failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")["attempts"] == 5
    network.calls.clear()
    # Still at work: more uploads would only be more calls.
    network.statuses = ("IN_PROGRESS",)
    assert failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")["attempts"] == 1
    assert (network.calls["status"], network.calls["upload"]) == (POLLS, 1)


def test_a_question_that_fails_is_asked_again_without_uploading(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults["status"] = first(1, lost)

    assert machine.ok(*rehearse(video_id, "--execute"))["data"]["upload"]["attempts"] == 1
    assert (network.calls["upload"], network.calls["status"]) == (1, 2)


def test_an_account_that_the_credential_does_not_reach(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    sending.account_file(machine, lambda a: a.update(handle="@nadie"))

    failed(machine, video_id, 4, "ACCOUNT_NOT_FOUND")

    assert dict(network.calls) == {"accounts": 1}


@pytest.mark.parametrize("identifier", [None, 7, "", "1/../2", "\u0661"])
def test_an_identifier_that_is_not_one_reaches_no_address(
    machine: Machine, video: bytes, network: FakeInstagram, identifier: object
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults["container"] = lambda number: httpx.Response(200, json={"id": identifier})

    failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")

    assert network.calls["upload"] == 0


def test_the_credential_goes_only_in_the_header_and_never_with_the_proxy(
    machine: Machine,
    video: bytes,
    network: FakeInstagram,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    video_id = schedules.ready(machine, video)
    machine.ok(*rehearse(video_id, "--execute"))
    assert all("authorization" not in r.headers for _, r in network.requests)
    network.requests.clear()
    key = permissions.SECRET
    monkeypatch.setenv("MCC_SECRET_INSTAGRAM_MAIN", key)
    caplog.set_level(1)
    # The rejection is the last one: it stops the account.
    for fault in (None, first(9, lost), lambda number: error(401, 190)):
        network.calls.clear()
        network.faults = {} if fault is None else {"upload": fault}
        machine.capsys.readouterr()
        code = execute(create_app(), rehearse(video_id, "--execute"))
        captured = machine.capsys.readouterr()
        assert code == (0 if fault is None else 8)
        assert key not in captured.out + captured.err + caplog.text

    schemes = {kind: r.headers["authorization"] for kind, r in network.requests}
    assert schemes["upload"] == f"OAuth {key}"
    assert schemes["container"] == schemes["status"] == f"Bearer {key}"
    assert all(key not in str(r.url) and key.encode() not in r.content for _, r in network.requests)
    assert all(key.encode() not in f.read_bytes() for f in machine.store.rglob("*") if f.is_file())


def test_no_redirect_is_followed(machine: Machine, video: bytes, network: FakeInstagram) -> None:
    video_id = schedules.ready(machine, video)
    away = {"location": "https://graph.facebook.com/v25.0/otra"}
    network.faults["accounts"] = lambda number: httpx.Response(302, headers=away)

    failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")

    assert dict(network.calls) == {"accounts": 1}


@pytest.mark.parametrize("kind", ["accounts", "container", "upload", "status"])
@pytest.mark.parametrize(("status", "code"), [(429, None), (400, 4), (403, 4), (400, 368)])
def test_a_limit_of_calls_stops_and_does_not_blame_the_credential(
    machine: Machine, video: bytes, network: FakeInstagram, kind: str, status: int, code: int
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults[kind] = lambda number: error(status, code, is_transient=True)

    document = drafts.refused(machine, 8, "PROVIDER_UNAVAILABLE", rehearse(video_id, "--execute"))

    assert network.calls[kind] == 1
    assert "Espera unas horas" in document["error"]["hint"]


def test_answers_that_say_nothing_are_not_taken_for_another_thing(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    network.faults["accounts"] = lambda number: httpx.Response(200, text="<html>")
    failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")
    network.faults = {"upload": first(1, lambda: httpx.Response(200, json={"success": False}))}
    network.calls.clear()
    assert machine.ok(*rehearse(video_id, "--execute"))["data"]["upload"]["attempts"] == 2
    network.faults = {"status": lambda number: httpx.Response(500)}
    network.calls.clear()
    document = drafts.refused(machine, 8, "PROVIDER_UNAVAILABLE", rehearse(video_id, "--execute"))
    assert "No se sabe" in document["error"]["message"]
    assert (document["error"]["details"]["status"], network.calls["upload"]) == (500, 1)
    network.faults = {"accounts": lambda number: httpx.Response(200, content=b" " * 2_000_000)}
    network.calls.clear()
    failed(machine, video_id, 8, "PROVIDER_UNAVAILABLE")


def test_a_pause_that_arrives_between_attempts_is_obeyed(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)

    def paused_and_failed(number: int) -> httpx.Response:
        (machine.store / "PAUSE").write_text("")
        return httpx.Response(500)

    network.faults["upload"] = paused_and_failed

    code, document = machine.run(*rehearse(video_id, "--execute"))

    assert (code, document["error"]["code"]) == (5, "INVALID_TRANSITION")
    assert network.calls["upload"] == 1


def test_no_attempt_starts_after_half_an_hour() -> None:
    class Failing:
        calls = 0

        def check(self, target: Target) -> None:
            raise AssertionError

        def prepare(self, target: Target, post: Post, content: bytes) -> str:
            self.calls += 1
            now[0] += 1000
            raise UploadFailed(CommandError("PROVIDER_UNAVAILABLE", "m", "h"), again=True)

        def find_recent(self, target: Target, limit: int) -> Recent:
            raise AssertionError

        def commit(self, target: Target, handle: str) -> str:
            raise AssertionError

        def was_published(self, target: Target, handle: str) -> bool:
            raise AssertionError

        def link(self, target: Target, post_id: str) -> str | None:
            raise AssertionError

    now = [0.0]
    publisher = Failing()
    uploading = Uploading(publisher, lambda seconds: None, lambda: now[0])
    with pytest.raises(CommandError):
        uploading.upload(Target("a", "A"), Post("c", True, None), b"", lambda: None)
    assert publisher.calls == 2


def test_an_expired_time_does_not_stop_it_and_a_real_video_is_not_labelled(
    machine: Machine, video: bytes, network: FakeInstagram
) -> None:
    video_id = schedules.ready(machine, video)
    machine.ok(*schedules.schedule(video_id))
    drafts.put(machine, scheduled_at=schedules.when(hours=-30))
    data = machine.ok(*rehearse(video_id, "--execute"))["data"]
    assert [i["code"] for i in data["impediments"]] == ["schedule_expired"]

    fake = FakeInstagram()
    instagram = Instagram(ProxyInjected, lambda seconds: None, fake.transport())
    instagram.prepare(Target("uno", "INSTAGRAM_MAIN"), Post("c", False, None), video)
    assert "is_ai_generated" not in form(fake.sent("container")[0])


def test_a_file_replaced_after_the_check_is_never_uploaded(
    machine: Machine, video: bytes, network: FakeInstagram, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_id = schedules.ready(machine, video)
    path = videos.manifest(machine).parent / "renders" / "v001.mp4"
    content = wiring._content

    def replaced_after(*args: str) -> bytes:
        found = content(*args)
        path.write_bytes(b"otro")
        return found

    monkeypatch.setattr(wiring, "_content", replaced_after)
    machine.ok(*rehearse(video_id, "--execute"))
    assert network.sent("upload")[0].content == video


def test_only_the_whole_approved_file_is_read(tmp_path: Path) -> None:
    file = tmp_path / "v.mp4"
    file.write_bytes(b"bytes")
    good = hashlib.sha256(b"bytes").hexdigest()
    link = tmp_path / "link.mp4"
    link.symlink_to(file)

    assert read_checked(str(file), good, 5) == b"bytes"
    for path, sha256, limit in (
        (file, "0" * 64, 5),
        (file, good, 3),
        (link, good, 5),
        (tmp_path, good, 5),
        (tmp_path / "none", good, 5),
    ):
        with pytest.raises(CommandError) as refused:
            read_checked(str(path), sha256, limit)
        assert refused.value.code == "RENDER_CHANGED"
