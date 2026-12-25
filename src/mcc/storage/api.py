"""Public facade of mcc.storage: what differs between a project and its cloud copy."""

from mcc.storage.domain.compare import (
    Base,
    Change,
    Comparison,
    Difference,
    Exclusion,
    Extends,
    FileState,
    Side,
    compare,
    starts_with,
)
from mcc.storage.domain.exclusions import (
    Reason,
    holds_secret,
    path_exclusion,
    scans_content,
    shown_path,
)

__all__ = [
    "Base",
    "Change",
    "Comparison",
    "Difference",
    "Exclusion",
    "Extends",
    "FileState",
    "Reason",
    "Side",
    "compare",
    "holds_secret",
    "path_exclusion",
    "scans_content",
    "shown_path",
    "starts_with",
]
