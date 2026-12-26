"""E09-REQ-10: `mcc skills lint` wants every third-party skill pinned to a commit."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]
ENTRY = {"source": "quien/que", "commit": "0123456789" * 4, "computedHash": "abc"}
# Built in pieces, so the scan of the repository does not take it for a key.
KEY = "sk_" + "Zq7Lm2Xv9Tb4" * 4

Run = Callable[[], tuple[int, dict[str, Any], str]]


def add(root: Path, name: str = "ajena", link: bool = True) -> None:
    (root / ".agents" / "skills" / name).mkdir(parents=True)
    if link:
        links = root / ".claude" / "skills"
        links.mkdir(parents=True, exist_ok=True)
        (links / name).symlink_to(Path("../../.agents/skills") / name)


def lock(root: Path, **entries: Any) -> None:
    content = {"version": 2, "skills": entries}
    (root / "skills-lock.json").write_text(json.dumps(content), "utf-8")


@pytest.fixture
def lint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Run:
    def run() -> tuple[int, dict[str, Any], str]:
        monkeypatch.chdir(tmp_path)
        code = execute(create_app(), ["skills", "lint"])
        out, err = capsys.readouterr()
        document = json.loads(out)
        assert_contract(document, code)
        return code, document, out + err

    return run


def assert_fails(lint: Run, skill: str, field: str, path: str = "skills-lock.json") -> None:
    code, document, _ = lint()
    assert code == 3, document
    assert document["error"]["code"] == "SKILL_INVALID"
    [problem] = document["data"]["problems"]
    assert (problem["skill"], problem["field"], problem["path"]) == (skill, field, path)
    assert skill in document["error"]["message"]
    assert field in document["error"]["message"]


def test_a_pinned_skill_passes(tmp_path: Path, lint: Run) -> None:
    add(tmp_path)
    lock(tmp_path, ajena=ENTRY)

    code, document, _ = lint()

    assert code == 0, document
    assert document["data"] == {"skills": [], "problems": []}


def test_a_new_skill_without_entry_fails_on_a_copy_of_the_repository(
    tmp_path: Path, lint: Run
) -> None:
    for folder in (".agents", ".claude/skills"):
        shutil.copytree(ROOT / folder, tmp_path / folder, symlinks=True)
    shutil.copy(ROOT / "skills-lock.json", tmp_path)
    assert lint()[0] == 0

    add(tmp_path, "nueva")

    assert_fails(lint, "nueva", "skills-lock.json", ".agents/skills/nueva")


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"commit": "main"}, "commit"),
        ({"commit": "0123456"}, "commit"),
        ({"commit": "g" * 40}, "commit"),
        ({"commit": "A" * 41}, "commit"),
        ({"commit": None}, "commit"),
        ({"source": None}, "source"),
        ({"source": "  "}, "source"),
        ({"computedHash": None}, "computedHash"),
    ],
)
def test_each_entry_says_origin_and_full_commit(
    tmp_path: Path, lint: Run, changes: dict[str, Any], field: str
) -> None:
    add(tmp_path)
    entry = {k: v for k, v in {**ENTRY, **changes}.items() if v is not None}
    lock(tmp_path, ajena=entry)

    assert_fails(lint, "ajena", field)


def test_an_entry_without_its_skill_fails(tmp_path: Path, lint: Run) -> None:
    lock(tmp_path, borrada=ENTRY)

    assert_fails(lint, "borrada", "skills-lock.json")


@pytest.mark.parametrize(
    "content",
    ["{", "[]", '{"skills": []}', '{"skills": {"ajena": 1, "ajena": 2}}', "[" * 100000],
)
def test_a_broken_list_fails(tmp_path: Path, lint: Run, content: str) -> None:
    (tmp_path / "skills-lock.json").write_text(content, "utf-8")

    assert_fails(lint, "skills-lock.json", "skills-lock.json")


def test_an_entry_that_is_not_an_object_fails(tmp_path: Path, lint: Run) -> None:
    add(tmp_path)
    lock(tmp_path, ajena="main")

    code, document, _ = lint()

    assert code == 3
    fields = [p["field"] for p in document["data"]["problems"]]
    assert fields == ["source", "commit", "computedHash"]


def test_a_linked_skill_folder_fails(tmp_path: Path, lint: Run) -> None:
    (tmp_path / "fuera").mkdir()
    (tmp_path / ".agents" / "skills").mkdir(parents=True)
    (tmp_path / ".agents" / "skills" / "ajena").symlink_to(tmp_path / "fuera")
    lock(tmp_path, ajena=ENTRY)

    assert_fails(lint, "ajena", "entry", ".agents/skills/ajena")


@pytest.mark.parametrize("kind", ["folder", "file", "other", "absolute", "outside", "dangling"])
def test_claude_holds_only_links_to_the_skills(tmp_path: Path, lint: Run, kind: str) -> None:
    add(tmp_path, link=False)
    add(tmp_path, "otra", link=False)
    (tmp_path / "fuera").mkdir()
    lock(tmp_path, ajena=ENTRY, otra=ENTRY)
    entry = tmp_path / ".claude" / "skills" / "ajena"
    entry.parent.mkdir(parents=True)
    if kind == "folder":
        entry.mkdir()
    elif kind == "file":
        entry.write_text("x")
    elif kind == "absolute":
        entry.symlink_to(tmp_path / ".agents/skills/ajena")
    else:
        targets = {"other": "../../.agents/skills/otra", "outside": "../../fuera"}
        entry.symlink_to(targets.get(kind, "../../.agents/skills/no"))

    assert_fails(lint, "ajena", "link", ".claude/skills/ajena")


def test_the_mac_folder_file_is_ignored(tmp_path: Path, lint: Run) -> None:
    add(tmp_path)
    lock(tmp_path, ajena=ENTRY)
    (tmp_path / ".agents/skills/.DS_Store").write_text("x")
    (tmp_path / ".claude/skills/.DS_Store").write_text("x")

    assert lint()[0] == 0


@pytest.mark.parametrize("folder", [".agents/skills", ".claude/skills"])
@pytest.mark.parametrize("name", [".DS_Store-evil", ".DS_Store"])
def test_a_folder_named_like_the_mac_file_is_not_ignored(
    tmp_path: Path, lint: Run, folder: str, name: str
) -> None:
    add(tmp_path)
    lock(tmp_path, ajena=ENTRY)
    (tmp_path / folder / name).mkdir()
    (tmp_path / folder / name / "SKILL.md").write_text("x")

    code, document, _ = lint()

    assert code == 3, document
    assert [p["skill"] for p in document["data"]["problems"]] == [name]


@pytest.mark.parametrize("folder", [".agents", ".agents/skills", ".claude", ".claude/skills"])
def test_no_folder_on_the_way_to_a_skill_is_a_link(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, lint: Run, folder: str
) -> None:
    add(tmp_path)
    lock(tmp_path, ajena=ENTRY)
    outside = tmp_path_factory.mktemp("fuera") / "movida"
    shutil.move(tmp_path / folder, outside)
    (tmp_path / folder).symlink_to(outside)

    code, document, _ = lint()

    assert code == 3, document
    found = [(p["field"], p["path"]) for p in document["data"]["problems"]]
    assert ("entry", folder) in found


@pytest.mark.parametrize("name", ["ajena", "mcc-propia"])
def test_a_link_that_goes_through_another_one_fails(tmp_path: Path, lint: Run, name: str) -> None:
    add(tmp_path, name, link=False)
    header = f"---\nname: {name}\ndescription: x\n---\n"
    (tmp_path / ".agents/skills" / name / "SKILL.md").write_text(header)
    lock(tmp_path, **({} if name.startswith("mcc-") else {name: ENTRY}))
    (tmp_path / "fuera").symlink_to(Path(".agents/skills") / name)
    (tmp_path / ".claude/skills").mkdir(parents=True)
    (tmp_path / ".claude/skills" / name).symlink_to(Path("../../fuera"))

    assert_fails(lint, name, "link", f".claude/skills/{name}")


def test_a_link_must_say_its_target_character_by_character(tmp_path: Path, lint: Run) -> None:
    add(tmp_path, link=False)
    lock(tmp_path, ajena=ENTRY)
    (tmp_path / ".claude/skills").mkdir(parents=True)
    (tmp_path / ".claude/skills/ajena").symlink_to("../../.agents/skills/./ajena")

    assert_fails(lint, "ajena", "link", ".claude/skills/ajena")


def test_a_long_name_is_said_in_the_message(tmp_path: Path, lint: Run) -> None:
    name = "imagegeneration002preview"
    add(tmp_path, name)
    lock(tmp_path)

    assert_fails(lint, name, "skills-lock.json", f".agents/skills/{name}")


def test_a_key_without_a_known_prefix_as_a_name_is_not_repeated(tmp_path: Path, lint: Run) -> None:
    name = "0123456789abcdef" * 2
    add(tmp_path, name)
    lock(tmp_path)

    code, _, output = lint()

    assert code == 3
    assert name not in output


def test_no_key_of_the_list_is_repeated(tmp_path: Path, lint: Run) -> None:
    lock(tmp_path, **{KEY: {"source": KEY, "commit": KEY}})

    code, _, output = lint()

    assert code == 3
    assert KEY not in output
