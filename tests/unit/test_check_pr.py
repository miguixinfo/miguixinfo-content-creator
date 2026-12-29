"""E01-REQ-10: every pull request cites its story and has a Conventional Commit title."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import check_pr

ROOT = Path(__file__).resolve().parents[2]
STORY = (
    "docs/initiative-content-creator/tickets/epic-repo-foundation/tickets/"
    "story-pr-policy-and-releases.md"
)
TITLE = "feat(ci): exige la historia en cada PR"
ATTRIBUTION = "<!-- generado por un agente -->\nRequested by alguien\n\n"


def payload(
    title: str = TITLE,
    body: str | None = f"{ATTRIBUTION}## Historia\n\n`{STORY}`\n",
    branch: str = "feat/7-pr-policy",
    author: str = "miguixinfo",
) -> dict[str, Any]:
    return {
        "action": "opened",
        "pull_request": {
            "title": title,
            "body": body,
            "head": {"ref": branch},
            "user": {"login": author},
        },
    }


def test_a_pull_request_with_its_story_passes() -> None:
    assert check_pr.problems(payload(), ROOT) == []


@pytest.mark.parametrize("body", [None, "", f"{ATTRIBUTION}## Historia\n\nNinguna.\n"])
def test_a_body_without_story_fails_with_instructions(body: str | None) -> None:
    [problem] = check_pr.problems(payload(body=body), ROOT)

    assert "historia" in problem
    assert "story-" in problem


@pytest.mark.parametrize("prefix", ["chore", "docs"])
def test_small_changes_need_a_story_too(prefix: str) -> None:
    event = payload(title=f"{prefix}: ajuste", body="Sin historia: es pequeño")

    assert len(check_pr.problems(event, ROOT)) == 1


@pytest.mark.parametrize("kind", ["story", "spike", "bug"])
def test_a_story_spike_or_bug_that_exists_is_accepted(tmp_path: Path, kind: str) -> None:
    path = f"docs/initiative-x/tickets/epic-y/tickets/{kind}-algo.md"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("x", "utf-8")

    assert (
        check_pr.problems(payload(body=f"Ver https://github.com/o/r/blob/m/{path}"), tmp_path) == []
    )


def test_a_story_that_does_not_exist_is_named() -> None:
    missing = "docs/initiative-content-creator/tickets/epic-x/tickets/story-fantasma.md"

    [problem] = check_pr.problems(payload(body=f"{STORY}\n{missing}"), ROOT)

    assert missing in problem


@pytest.mark.parametrize(
    "body",
    [
        f"<!-- {STORY} -->",
        "docs/initiative-content-creator/tickets/<épica>/tickets/story-<nombre>.md",
        f"mis{STORY}",
        f"{STORY}x",
        "story-pr-policy-and-releases.md",
    ],
)
def test_text_that_only_looks_like_a_story_does_not_count(body: str) -> None:
    assert len(check_pr.problems(payload(body=body), ROOT)) == 1


@pytest.mark.parametrize("title", ["cambios varios", "", 'Revert "feat: x"', "feat: x\ny"])
def test_a_title_out_of_convention_fails_with_an_example(title: str) -> None:
    [problem] = check_pr.problems(payload(title=title), ROOT)

    assert "Conventional Commits" in problem
    assert "feat(cli):" in problem


@pytest.mark.parametrize(
    ("title", "branch", "author"),
    [
        (
            "chore(main): release 0.2.0",
            "release-please--branches--main--components--miguixinfo-content-creator",
            "github-actions[bot]",
        ),
        (
            "chore(deps): bump actions/checkout from 5 to 6",
            "dependabot/github_actions/actions/checkout-6",
            "dependabot[bot]",
        ),
    ],
)
def test_release_and_dependency_robots_need_no_story(title: str, branch: str, author: str) -> None:
    event = payload(title=title, body="notas", branch=branch, author=author)

    assert check_pr.problems(event, ROOT) == []


@pytest.mark.parametrize(
    ("branch", "author"),
    [
        ("release-please--branches--main", "miguixinfo"),
        ("release-please--branches--main", "dependabot[bot]"),
        ("dependabot/uv/pydantic-3", "miguixinfo"),
        ("dependabot/uv/pydantic-3", "github-actions[bot]"),
        ("feat/7-algo", "github-actions[bot]"),
        ("feat/7-algo", "dependabot[bot]"),
    ],
)
def test_the_exception_needs_both_the_branch_and_its_robot(branch: str, author: str) -> None:
    event = payload(body="notas", branch=branch, author=author)

    assert len(check_pr.problems(event, ROOT)) == 1


def test_a_robot_title_is_checked_too() -> None:
    event = payload(title="Bump x", branch="dependabot/uv/x", author="dependabot[bot]")

    assert len(check_pr.problems(event, ROOT)) == 1


def run(tmp_path: Path, name: str, content: str | None) -> subprocess.CompletedProcess[str]:
    event = tmp_path / "event.json"
    if content is not None:
        event.write_text(content, "utf-8")
    return subprocess.run(
        [sys.executable, "-m", "scripts.check_pr"],
        cwd=ROOT,
        env={**os.environ, "GITHUB_EVENT_NAME": name, "GITHUB_EVENT_PATH": str(event)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_job_passes_a_good_pull_request(tmp_path: Path) -> None:
    assert run(tmp_path, "pull_request", json.dumps(payload())).returncode == 0


@pytest.mark.parametrize("event", ["push", "workflow_dispatch"])
def test_an_event_without_pull_request_has_nothing_to_check(tmp_path: Path, event: str) -> None:
    done = run(tmp_path, event, None)

    assert done.returncode == 0
    assert "nada que revisar" in done.stdout


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("pull_request", None),
        ("pull_request", "{"),
        ("pull_request", "{}"),
        ("pull_request", "[]"),
        ("", "{}"),
        ("pull_request_target", json.dumps(payload())),
    ],
)
def test_what_cannot_be_checked_fails(tmp_path: Path, name: str, content: str | None) -> None:
    done = run(tmp_path, name, content)

    assert done.returncode == 1
    assert "pr-policy:" in done.stderr


def test_the_text_of_the_pull_request_is_never_executed_or_echoed(tmp_path: Path) -> None:
    hostile = "$(touch pwned) `id` ::set-output name=a::b"

    done = run(tmp_path, "pull_request", json.dumps(payload(title=hostile, body=hostile)))

    assert done.returncode == 1
    assert "pwned" not in done.stdout + done.stderr
    assert not (ROOT / "pwned").exists()


def ci() -> dict[Any, Any]:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    loaded: dict[Any, Any] = yaml.safe_load(text)
    return loaded


def test_editing_the_pull_request_runs_the_check_again() -> None:
    # YAML 1.1 reads the key `on` as True.
    triggers = ci()[True]

    assert set(triggers["pull_request"]["types"]) == {
        "opened",
        "edited",
        "synchronize",
        "reopened",
    }


def test_a_merge_does_not_run_everything_again_on_main() -> None:
    # BUG-01 of bug-ci-cost.md. YAML 1.1 reads the key `on` as True.
    triggers = ci()[True]

    assert "push" not in triggers
    assert "workflow_dispatch" in triggers
    assert "schedule" not in triggers


def test_the_policy_job_runs_the_script_and_gate_requires_it() -> None:
    jobs = ci()["jobs"]
    job = jobs["pr-policy"]
    checkout, policy, protected = job["steps"]

    assert "if" not in job
    assert checkout == {"uses": "actions/checkout@v5", "with": {"fetch-depth": 2}}
    assert policy == {"run": "python3 -m scripts.check_pr"}
    assert protected == {"run": "python3 -m scripts.protected_paths_guard"}
    assert "pr-policy" in jobs["gate"]["needs"]


def test_no_workflow_interpolates_the_text_of_a_pull_request() -> None:
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")

        assert "pull_request.title" not in text
        assert "pull_request.body" not in text


def test_the_template_asks_for_the_story_and_fails_until_it_is_filled() -> None:
    template = (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")

    for section in ["Historia", "Qué cambia", "Cómo se ha verificado", "Checklist"]:
        assert f"## {section}\n" in template
    assert len(check_pr.problems(payload(body=template), ROOT)) == 1
    filled = template.replace("## Historia\n", f"## Historia\n\n{STORY}\n")
    assert check_pr.problems(payload(body=filled), ROOT) == []
