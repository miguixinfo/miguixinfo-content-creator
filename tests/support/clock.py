"""A clock for the waits that a test knows will run out."""

from types import SimpleNamespace

import pytest

from mcc.workspace.adapters.outbound import locks


def skip_lock_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    """For orders run in this process against a lock that the test itself holds: they wait and
    give up as always, on a clock that moves only when they sleep."""
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(locks, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
