"""Pull request policy: a Conventional Commit title and a story that exists (E01-REQ-10).

Usage, from the repository root: python -m scripts.check_pr

The title and body are untrusted text. They are read from the event file (GITHUB_EVENT_PATH),
never passed through a shell and never printed. It runs with the runner's Python and the
standard library only.
"""

import json
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from scripts.commit_msg_guard import EXAMPLE, PATTERN

ROOT = Path(__file__).resolve().parents[1]
# No segment may start with a dot, so a cited path cannot leave docs/.
STORY = re.compile(
    r"(?<![\w.-])docs/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*(?:story|spike|bug)-[a-z0-9-]+\.md(?![\w-])"
)
# Hidden text, such as the hints of the template, does not count.
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# The only pull requests without story: branch prefix and the robot that must have opened it.
EXEMPT = (
    ("release-please--branches--main", "github-actions[bot]"),
    ("dependabot/", "dependabot[bot]"),
)


def story_problems(body: str, root: Path) -> list[str]:
    cited = sorted(set(STORY.findall(COMMENT.sub("", body))))
    if not cited:
        return [
            "la PR no cita su historia. Edita el texto y escribe en «## Historia» la ruta de su "
            "archivo, por ejemplo docs/initiative-content-creator/tickets/<épica>/tickets/"
            "story-<nombre>.md (o spike-<nombre>.md, bug-<nombre>.md)"
        ]
    return [
        f"la historia citada no existe: {path}" for path in cited if not (root / path).is_file()
    ]


def problems(event: Mapping[str, Any], root: Path) -> list[str]:
    pull = event["pull_request"]
    found = []
    if PATTERN.fullmatch(pull["title"]) is None:
        found.append(f"el título no sigue Conventional Commits. Ejemplo: {EXAMPLE}")
    branch, author = pull["head"]["ref"], pull["user"]["login"]
    if not any(branch.startswith(prefix) and author == robot for prefix, robot in EXEMPT):
        found += story_problems(pull["body"] or "", root)
    return found


def main() -> int:
    name = os.environ.get("GITHUB_EVENT_NAME", "")
    # A run by hand does not report `gate`, so it cannot replace the check of a pull request.
    if name in ("push", "workflow_dispatch"):
        print(f"pr-policy: en un {name} no hay PR, nada que revisar")
        return 0
    try:
        if name != "pull_request":
            raise ValueError(name)
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        found = problems(event, ROOT)
    except (OSError, ValueError, KeyError, TypeError):
        found = ["no se puede leer la PR del evento, así que no se da por buena"]
    for problem in found:
        print(f"pr-policy: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
