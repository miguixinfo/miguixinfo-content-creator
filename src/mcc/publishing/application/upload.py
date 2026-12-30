"""Uploading a publication without making it public (E05-REQ-08, INV-7.2)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from mcc.publishing.application.credential import Rejected, Use, target_of
from mcc.publishing.application.draft import Order
from mcc.publishing.application.ports import Post, Publisher, Target, UploadFailed, post_of
from mcc.publishing.application.preflight import (
    EXPIRED,
    NOT_SCHEDULED,
    Examination,
    Preflight,
    refusal,
)
from mcc.shared.api import NOT_THE_RUNNER, CommandError, CommandResult
from mcc.workspace.api import AccountPublishing, Impediment

MAX_ATTEMPTS: Final = 5
WAIT_S: Final = 10.0
# No attempt starts later than this. With the limits of one, the whole upload ends before the
# 60 minutes after which an attempt counts as dead (E05-REQ-07.4).
LAST_START_S: Final = 1800.0
# A rehearsal makes nothing public, so these do not stop it (AD-13, E05-REQ-08.3).
_REHEARSED: Final = frozenset({Impediment.ACCOUNT_DISABLED.value, NOT_SCHEDULED, EXPIRED})


@dataclass(frozen=True)
class Uploading:
    publisher: Publisher
    sleep: Callable[[float], None]
    clock: Callable[[], float]

    def upload(
        self, target: Target, post: Post, content: bytes, still_allowed: Callable[[], None]
    ) -> tuple[str, int]:
        """The handle and how many attempts it took. `still_allowed` raises to stop: it is asked
        before every repetition, as a pause may have arrived (INV-8)."""
        attempt = 1
        last = self.clock() + LAST_START_S
        while True:
            try:
                return self.publisher.prepare(target, post, content), attempt
            except UploadFailed as failure:
                error = failure.error
                if not failure.again or attempt == MAX_ATTEMPTS or self.clock() > last:
                    # Uploading is safe to ask for again, but not on its own.
                    raise CommandError(
                        error.code,
                        error.message,
                        error.hint,
                        details={**(error.details or {}), "attempts": attempt},
                    ) from None
            self.sleep(WAIT_S)
            still_allowed()
            attempt += 1


@dataclass(frozen=True)
class Rehearsal:
    """`mcc publish preflight --upload`: the first phase alone. It writes nothing, unless
    the network rejects the credential: then the account stops."""

    checks: Preflight
    account: Callable[[str], AccountPublishing]
    # None if this machine does not declare one.
    host_role: Callable[[], str | None]
    # The bytes of a render, only if they are those of the hash: (project, video, render, sha256).
    content: Callable[[str, str, str, str], bytes]
    uploading: Uploading
    # Stops the account if the network rejected its credential.
    rejected: Rejected

    def rehearse(self, order: Order) -> CommandResult:
        """`order.dry_run` is the lack of `--execute`."""
        project_id, video_id, account_id = order.project_id, order.video_id, order.account_id
        found = self._allowed(project_id, video_id, account_id)
        publication = found.publication
        assert publication is not None  # a missing one is an impediment
        account = self.account(account_id)
        role = self.host_role()
        data: dict[str, Any] = found.document() | {
            "plan": {
                "uploads": publication["render_id"],
                "sha256": publication["sha256"],
                "runs_here": role == account.runner,
            },
            "upload": None,
        }
        if order.dry_run:
            text = "Se subiría sin publicarla. Repite con `--execute`."
            return CommandResult(data=data, text=text)
        if role != account.runner:
            raise CommandError(
                NOT_THE_RUNNER,
                f"En «{account_id}» solo sube la máquina `{account.runner}`.",
                "Repite la orden en ella, con `MCC_HOST_ROLE` declarado.",
                details={"runner": account.runner, "host_role": role},
                data=data,
            )
        content = self.content(
            project_id, video_id, publication["render_id"], publication["sha256"]
        )

        def still_allowed() -> None:
            self._allowed(project_id, video_id, account_id)

        target = target_of(account)
        try:
            handle, attempts = self.uploading.upload(
                target, post_of(publication), content, still_allowed
            )
        except CommandError as error:
            use = Use(target, account_id, project_id, order.actor, order.request_id)
            raise self.rejected(error, use) from None
        data["upload"] = {"remote_handle": handle, "attempts": attempts}
        return CommandResult(
            data=data, text="La red ha aceptado el archivo. No se ha publicado.", executed=True
        )

    def _allowed(self, project_id: str, video_id: str, account_id: str) -> Examination:
        found = self.checks.examine(project_id, video_id, account_id)
        stopping = [code for code, _ in found.impediments if code not in _REHEARSED]
        if stopping or found.violations:
            raise refusal(found, stopping, found.document() | {"plan": None, "upload": None})
        return found
