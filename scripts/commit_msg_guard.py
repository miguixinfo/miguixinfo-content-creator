"""Reject a commit message that does not follow Conventional Commits.

Usage, from the repository root: python -m scripts.commit_msg_guard MESSAGE_FILE
"""

import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

PATTERN = re.compile(
    r"(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([a-z0-9-]+\))?!?: \S.*"
)
EXAMPLE = "feat(cli): añade la orden de estado"


def subject(message: str) -> str:
    lines = (line.strip() for line in message.splitlines())
    return next((line for line in lines if line and not line.startswith("#")), "")


def merging() -> bool:
    done = subprocess.run(
        ["git", "rev-parse", "--quiet", "--verify", "MERGE_HEAD"], capture_output=True, check=False
    )
    return done.returncode == 0


def accepted(line: str) -> bool:
    # git writes these subjects itself.
    if line.startswith('Revert "') or (line.startswith("Merge ") and merging()):
        return True
    return PATTERN.fullmatch(line) is not None


def main(arguments: Sequence[str]) -> int:
    (path,) = arguments
    if accepted(subject(Path(path).read_text(encoding="utf-8", errors="replace"))):
        return 0
    print(
        f"commit-msg: el mensaje no sigue Conventional Commits. Ejemplo: {EXAMPLE}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
