"""Run the media guard of CI over what is staged, before the commit exists.

The index is written as a temporary commit on top of HEAD, so the rules are exactly those of
`media_guard.py`. The dangling commit is never referenced.

Usage, from the repository root: python -m scripts.staged_media_guard
"""

import os
import sys

from scripts import media_guard


def staged_commit() -> tuple[str, str]:
    """(base, head): what is already committed and the commit that is about to be made."""
    for role in ("AUTHOR", "COMMITTER"):
        os.environ.setdefault(f"GIT_{role}_NAME", "staged")
        os.environ.setdefault(f"GIT_{role}_EMAIL", "staged@localhost.invalid")

    def commit(tree: str, *parents: str) -> str:
        arguments = [word for parent in parents for word in ("-p", parent)]
        return media_guard.git("commit-tree", tree, "-m", "staged", *arguments).decode().strip()

    tree = media_guard.git("write-tree").decode().strip()
    try:
        base = media_guard.resolve("HEAD")
    except media_guard.GuardError:
        # First commit of the repository: compare with an empty tree.
        empty = media_guard.git("hash-object", "-w", "-t", "tree", os.devnull).decode().strip()
        base = commit(empty)
    return base, commit(tree, base)


def main() -> int:
    try:
        base, head = staged_commit()
        _, rejected = media_guard.check(base, head)
    except media_guard.GuardError as error:
        print(f"media-guard: {error}", file=sys.stderr)
        return 1
    for message in rejected:
        message = message.replace(f"(commit {head[:12]})", "(preparado)")
        print(f"media-guard: {message}", file=sys.stderr)
    if rejected:
        print("media-guard: sácalo con `git restore --staged <archivo>`", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
