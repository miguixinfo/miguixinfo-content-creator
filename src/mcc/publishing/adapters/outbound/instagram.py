"""Instagram over plain HTTP (AD-10, AD-14). Uploads as the current system does.

The addresses are fixed: no setting may send the credential or a video elsewhere; a test gives
others when it builds the adapter. No redirect is followed, and no message repeats an address,
a header or what the network says, only its error numbers.
"""

import json
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

import httpx

from mcc.integrations.api import Credential, Secret
from mcc.publishing.application.ports import (
    CommitRejected,
    CommitUnknown,
    Figures,
    Post,
    Recent,
    Sent,
    Target,
    UploadFailed,
)
from mcc.shared.api import (
    ACCOUNT_NOT_FOUND,
    AUTH_REJECTED,
    PROVIDER_UNAVAILABLE,
    CommandError,
    SocketDeadline,
)

VERSION: Final = "v25.0"
GRAPH: Final = "https://graph.facebook.com"
UPLOAD: Final = "https://rupload.facebook.com"
TIMEOUT: Final = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)
DEADLINE_S: Final = 60.0
UPLOAD_DEADLINE_S: Final = 600.0
# It may take its time to answer a whole file: giving up sooner would upload it again.
UPLOAD_TIMEOUT: Final = httpx.Timeout(connect=10.0, read=UPLOAD_DEADLINE_S, write=60.0, pool=10.0)
MAX_RESPONSE_BYTES: Final = 1024 * 1024
# How often, and how many times, it asks whether the video was processed: few calls, as Meta
# blocked the application on 2026-12-23 after many.
POLL_S: Final = 20.0
POLLS: Final = 15
POLLING_S: Final = 300.0
APP_BLOCKED: Final = 5258005
# Error codes of Meta, from its public documentation, not all of them seen here.
_TOKEN_REJECTED: Final = (102, 190)
# Failures of Meta itself, and the limit of posts: a 403 with them does not blame the credential.
_NOT_OF_THE_CREDENTIAL: Final = (1, 2, 9)
_NO_SUCH_OBJECT: Final = 100
_LIMITED: Final = (4, 17, 32, 341, 368, 613)
# What says for sure that the order to publish was not obeyed: a bad parameter, a rejected
# credential, a missing permission and a video that is not ready.
_REFUSED: Final = (10, 100, *_TOKEN_REJECTED, 9007)
# What only the owner of the account sees needs this permission of the credential.
INSIGHTS_PERMISSION: Final = "instagram_manage_insights"
# Their names, and ours. `plays` and `impressions` were withdrawn: asking for them fails whole.
_PUBLIC: Final = {"like_count": "likes", "comments_count": "comments"}
_PRIVATE: Final = {
    "views": "views",
    "reach": "reach",
    "shares": "shares",
    "saved": "saves",
    "ig_reels_avg_watch_time": "avg_watch_s",
}
_LINK: Final = re.compile(r"https://www\.instagram\.com/[A-Za-z0-9_./-]{1,200}")


@dataclass(frozen=True)
class _Answer:
    status: int
    # Empty when the body is not a JSON object.
    body: dict[str, Any]


class Instagram:
    """The `Publisher` and the `Statistics` of Instagram."""

    def __init__(
        self,
        credential: Callable[[str], Credential],
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
        graph: str = GRAPH,
        upload: str = UPLOAD,
    ) -> None:
        self._credential = credential
        self._sleep = sleep
        self._transport = transport
        self._graph = f"{graph}/{VERSION}"
        self._upload = f"{upload}/ig-api-upload/{VERSION}"
        # The identifier of each account, so that one run asks for it once.
        self._users: dict[Target, str] = {}

    def check(self, target: Target) -> None:
        self._find_user(target, self._credential(target.credential_ref))

    def prepare(self, target: Target, post: Post, content: bytes) -> str:
        credential = self._credential(target.credential_ref)
        user = self._user(target, credential)
        container = self._container(user, post, credential)
        self._send_file(container, content, credential)
        self._wait(container, credential)
        return container

    def find_recent(self, target: Target, limit: int) -> Recent:
        credential = self._credential(target.credential_ref)
        fields = {"fields": "id,caption,permalink,timestamp", "limit": str(limit)}
        answer = self._ask(f"{self._user(target, credential)}/media", fields, credential)
        posts = answer.get("data")
        if not isinstance(posts, list) or not all(isinstance(post, dict) for post in posts):
            raise _not_understood()
        paging = answer.get("paging")
        more = isinstance(paging, dict) and bool(paging.get("next"))
        return Recent([_sent(post) for post in posts], more or len(posts) >= limit)

    def commit(self, target: Target, handle: str) -> str:
        try:
            credential = self._credential(target.credential_ref)
            user = self._user(target, credential)
        except UploadFailed as failure:
            raise CommitRejected(failure.error) from None
        except CommandError as error:
            raise CommitRejected(error) from None
        url = f"{self._graph}/{user}/media_publish"
        try:
            answer = self._request(
                "POST", url, credential, DEADLINE_S, data={"creation_id": handle}
            )
        except UploadFailed:
            raise CommitUnknown("Instagram no ha contestado a la orden de publicar.") from None
        try:
            post_id = _identifier(_accepted(answer, again=False))
        except UploadFailed as failure:
            if _said_no(answer):
                raise CommitRejected(failure.error) from None
            said = f"Instagram ha respondido {answer.status} a la orden de publicar"
            said = f"{said}, y no aclara si la ha cumplido."
            raise CommitUnknown(said, failure.error) from None
        return post_id

    def was_published(self, target: Target, handle: str) -> bool:
        if not (handle.isascii() and handle.isdigit()):
            return False
        credential = self._credential(target.credential_ref)
        try:
            status = self._ask(handle, {"fields": "status_code"}, credential)
        except UploadFailed as failure:
            # It no longer exists: they last 24 hours.
            if failure.error.details.get("code") == _NO_SUCH_OBJECT:
                return False
            raise
        return status.get("status_code") == "PUBLISHED"

    def link(self, target: Target, post_id: str) -> str | None:
        try:
            credential = self._credential(target.credential_ref)
            return _link(self._ask(post_id, {"fields": "permalink"}, credential))
        except (UploadFailed, CommandError):
            return None

    def followers(self, target: Target) -> int | None:
        account = self._account(target, self._credential(target.credential_ref), "followers_count")
        return _count(account.get("followers_count"))

    def figures(self, target: Target, post_id: str, *, private: bool) -> Figures:
        # It goes into an address.
        if not (post_id.isascii() and post_id.isdigit()):
            raise _not_understood()
        credential = self._credential(target.credential_ref)
        fields = ",".join(_PUBLIC)
        if private:
            wanted = f"{fields},insights.metric({','.join(_PRIVATE)})"
            try:
                return Figures(_figures(self._ask(post_id, {"fields": wanted}, credential)))
            except UploadFailed as failure:
                if not _lacks_permission(failure.error):
                    raise
        # The credential is good if it can read the rest; if not, this says so.
        try:
            public = _figures(self._ask(post_id, {"fields": fields}, credential))
        except UploadFailed as failure:
            if private:
                failure.lacks = INSIGHTS_PERMISSION
            raise
        return Figures(public, lacks=INSIGHTS_PERMISSION)

    def _user(self, target: Target, credential: Credential) -> str:
        """The credential reaches every account assigned to it: the handle says which."""
        if target not in self._users:
            self._users[target] = self._find_user(target, credential)
        return self._users[target]

    def _find_user(self, target: Target, credential: Credential) -> str:
        return _identifier(self._account(target, credential))

    def _account(self, target: Target, credential: Credential, *more: str) -> dict[str, Any]:
        fields = {"fields": ",".join(("id", "username", *more))}
        answer = self._ask("me/assigned_instagram_accounts", fields, credential)
        wanted = target.handle.removeprefix("@").casefold()
        accounts = answer.get("data")
        if not isinstance(accounts, list):
            raise _not_understood()
        for account in accounts:
            if isinstance(account, dict) and str(account.get("username")).casefold() == wanted:
                return account
        raise UploadFailed(
            CommandError(
                ACCOUNT_NOT_FOUND,
                "La credencial no tiene asignada la cuenta de Instagram.",
                "Revisa `handle` en `account.yaml`, o asigna la cuenta en el panel de Meta.",
            ),
            again=False,
        )

    def _container(self, user: str, post: Post, credential: Credential) -> str:
        fields = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": post.caption,
            "share_to_feed": "true",
        }
        if post.ai_label:
            fields["is_ai_generated"] = "true"
        if post.cover_at_s is not None:
            fields["thumb_offset"] = str(round(post.cover_at_s * 1000))
        answer = self._request(
            "POST", f"{self._graph}/{user}/media", credential, DEADLINE_S, data=fields
        )
        # What it refuses by itself it would refuse again.
        return _identifier(_accepted(answer, again=False))

    def _send_file(self, container: str, content: bytes, credential: Credential) -> None:
        headers = {
            "offset": "0",
            "file_size": str(len(content)),
            "content-type": "application/octet-stream",
        }
        url = f"{self._upload}/{container}"
        answer = self._request(
            "POST", url, credential, UPLOAD_DEADLINE_S, headers=headers, content=content
        )
        # It fails now and then with a 400 and no reason, and works when repeated.
        if _accepted(answer, again=True).get("success") is False:
            raise UploadFailed(_unavailable("Instagram no ha aceptado el archivo."), again=True)

    def _wait(self, container: str, credential: Credential) -> None:
        ends = time.monotonic() + POLLING_S
        lost: CommandError | None = None
        for _ in range(POLLS):
            self._sleep(POLL_S)
            if time.monotonic() > ends:
                break
            try:
                status = self._ask(container, {"fields": "status_code"}, credential)
            except UploadFailed as failure:
                if not failure.again:
                    raise
                # The question failed, not the upload.
                lost = failure.error
                continue
            lost = None
            code = status.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise UploadFailed(
                    _unavailable("Instagram no ha podido procesar el vídeo."), again=True
                )
        # Uploading once more what it is still working on would only add calls.
        said = "Instagram sigue procesando el vídeo."
        if lost is not None:
            said = f"No se sabe si Instagram ha procesado el vídeo. {lost.message}"
        raise UploadFailed(_unavailable(said, lost.details if lost else None), again=False)

    def _ask(self, path: str, params: dict[str, str], credential: Credential) -> dict[str, Any]:
        answer = self._request(
            "GET", f"{self._graph}/{path}", credential, DEADLINE_S, params=params
        )
        return _accepted(answer, again=False)

    def _request(
        self,
        method: str,
        url: str,
        credential: Credential,
        deadline_s: float,
        *,
        headers: dict[str, str] | None = None,
        **parts: Any,
    ) -> _Answer:
        sent = dict(headers or {})
        if isinstance(credential, Secret):
            scheme = "OAuth" if url.startswith(self._upload) else "Bearer"
            sent["authorization"] = f"{scheme} {credential.reveal()}"
        answer = None
        timeout = UPLOAD_TIMEOUT if deadline_s == UPLOAD_DEADLINE_S else TIMEOUT
        try:
            with (
                httpx.Client(transport=self._transport, timeout=timeout) as client,
                SocketDeadline(deadline_s) as deadline,
            ):
                message = client.build_request(method, url, headers=sent, **parts)
                message.extensions["trace"] = deadline.trace
                response = client.send(message, stream=True)
                try:
                    answer = _Answer(response.status_code, _body(response, deadline.ends))
                finally:
                    response.close()
        # What it says could hold the request: raised out here, without it.
        except Exception:
            answer = None
        if answer is None:
            raise UploadFailed(_unavailable("Instagram no ha respondido."), again=True)
        return answer


def _body(response: httpx.Response, ends: float) -> dict[str, Any]:
    content = bytearray()
    for chunk in response.iter_bytes():
        content += chunk
        if len(content) > MAX_RESPONSE_BYTES or time.monotonic() > ends:
            raise ValueError("the answer is too long")
    try:
        document = json.loads(content)
    except ValueError:
        return {}
    return document if isinstance(document, dict) else {}


def _identifier(document: dict[str, Any]) -> str:
    """It goes into an address: only digits."""
    value = document.get("id")
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return value
    raise _not_understood()


def _figures(post: dict[str, Any]) -> dict[str, int | float | None]:
    """By our names. Whatever does not come, or is not a figure, is None and never 0."""
    found = {ours: _count(post.get(theirs)) for theirs, ours in _PUBLIC.items()}
    insights = post.get("insights")
    listed = insights.get("data") if isinstance(insights, dict) else None
    given = {}
    for metric in listed if isinstance(listed, list) else []:
        if isinstance(metric, dict):
            values = metric.get("values")
            last = values[0] if isinstance(values, list) and values else None
            given[metric.get("name")] = last.get("value") if isinstance(last, dict) else None
    private: dict[str, int | float | None] = {
        ours: _count(given.get(theirs)) for theirs, ours in _PRIVATE.items()
    }
    watched = given.get("ig_reels_avg_watch_time")
    if isinstance(watched, float) and math.isfinite(watched) and watched >= 0:
        private["avg_watch_s"] = watched
    if private["avg_watch_s"] is not None:
        # It comes in thousandths.
        private["avg_watch_s"] = round(private["avg_watch_s"] / 1000, 1)
    return {**found, **private}


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _lacks_permission(error: CommandError) -> bool:
    code = _number(error.details.get("code"))
    if error.code != AUTH_REJECTED or error.details.get("subcode") == APP_BLOCKED:
        return False
    return code is not None and (code == 10 or 200 <= code <= 299)


def _sent(post: dict[str, Any]) -> Sent:
    caption = post.get("caption")
    text = caption if isinstance(caption, str) else ""
    return Sent(_identifier(post), _link(post), text, _moment(post.get("timestamp")))


def _moment(value: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return None if moment is None or moment.tzinfo is None else moment


def _link(post: dict[str, Any]) -> str | None:
    link = post.get("permalink")
    return link if isinstance(link, str) and _LINK.fullmatch(link) else None


def _said_no(answer: _Answer) -> bool:
    """Whether it is known that the order was refused: a 4xx with one of the errors that are a
    clear no. Any other is a doubt, as posts have come out after a limit or a passing error."""
    found = answer.body.get("error")
    error = found if isinstance(found, dict) else {}
    if not 400 <= answer.status < 500 or answer.status in (408, 429):
        return False
    if error.get("is_transient") is True:
        return False
    code = _number(error.get("code"))
    blocked = _number(error.get("error_subcode")) == APP_BLOCKED
    return blocked or (code is not None and (code in _REFUSED or 200 <= code <= 299))


def _is_limit(code: int | None) -> bool:
    return code is not None and (code in _LIMITED or 80000 <= code <= 80014)


def _not_understood() -> UploadFailed:
    error = _unavailable("Instagram ha respondido algo que no se entiende.")
    return UploadFailed(error, again=True)


def _accepted(answer: _Answer, *, again: bool) -> dict[str, Any]:
    """The answer, or why not. `again` is for a refusal that does not say that it is passing."""
    found = answer.body.get("error")
    error = found if isinstance(found, dict) else {}
    if answer.status == 200 and not error:
        return answer.body
    code, subcode = _number(error.get("code")), _number(error.get("error_subcode"))
    details: dict[str, Any] = {"status": answer.status, "code": code, "subcode": subcode}
    said = f"Instagram ha respondido {answer.status} (error {code}, subcódigo {subcode})."
    if subcode == APP_BLOCKED:
        raise _rejected(
            f"{said} Meta ha bloqueado la aplicación.",
            "Miguel tiene que revisar su aplicación en el panel de Meta. No repitas la orden, "
            "ni crees otra clave u otra aplicación.",
            details,
        )
    if answer.status == 429 or _is_limit(code):
        # Before the 403, which Meta also uses for its limits: the credential is good.
        limited = CommandError(
            PROVIDER_UNAVAILABLE,
            f"{said} Meta limita las llamadas de la aplicación.",
            "No se ha publicado nada. Espera unas horas antes de repetir la orden.",
            details=details,
        )
        raise UploadFailed(limited, again=False, halt=True)
    if answer.status == 401 or code in _TOKEN_REJECTED:
        raise _rejected(
            f"{said} Rechaza la credencial de la cuenta.",
            "Miguel tiene que renovarla; no repitas con la misma.",
            details,
        )
    forbidden = code == 10 or (code is not None and 200 <= code <= 299)
    if answer.status == 403 and code is not None and code not in _NOT_OF_THE_CREDENTIAL:
        # Without an error of Meta it may be somebody in between.
        forbidden = error.get("is_transient") is not True
    if forbidden:
        raise _rejected(
            f"{said} La credencial no tiene permiso para esto.",
            "Miguel tiene que revisar los permisos de la clave y la cuenta en el panel de Meta.",
            details,
        )
    passing = answer.status >= 500 or error.get("is_transient") is True
    # A 403 is never insisted on, whatever it says: Meta blocks who does (E05-REQ-08.1).
    repeat = (again or passing) and answer.status != 403
    raise UploadFailed(_unavailable(said, details), again=repeat, halt=answer.status == 403)


def _rejected(message: str, hint: str, details: dict[str, Any]) -> UploadFailed:
    error = CommandError(AUTH_REJECTED, message, hint, details=details)
    return UploadFailed(error, again=False, halt=True)


def _number(value: object) -> int | None:
    return value if type(value) is int else None


def _unavailable(message: str, details: dict[str, Any] | None = None) -> CommandError:
    return CommandError(PROVIDER_UNAVAILABLE, message, "No se ha publicado nada.", details=details)
