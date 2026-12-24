"""The check of the reviewer for `mcc doctor`."""

from collections.abc import Callable
from dataclasses import dataclass

from mcc.shared.api import InstallHint, Probe


@dataclass(frozen=True)
class ReviewModelCheck:
    install: InstallHint
    check: Callable[[], Probe]
    name: str = "review-model"
    profile: str = "studio"
    # A machine that does not make voices works without it: it warns.
    required: bool = False

    def probe(self) -> Probe:
        return self.check()
