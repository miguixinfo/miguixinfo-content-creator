"""E02-REQ-01, E02-REQ-09 and INV-11: `mcc project` through the real command.

Every case runs `mcc` with a HOME and a store of its own inside `tmp_path`.
"""

import hashlib
import json
import os
import subprocess
import sysconfig
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from tests.support.contracts import assert_contract, load

MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
CREATE = ("project", "create", "viajes", "--kind", "footage", "--niche", "travel")


@pytest.fixture
def store(tmp_path: Path) -> Path:
    folder = tmp_path / "store"
    folder.mkdir()
    return folder


def mcc(store: Path, *args: str) -> subprocess.CompletedProcess[str]:
    home = store.parent / "home"
    home.mkdir(exist_ok=True)
    env = {
        name: value for name, value in os.environ.items() if not name.startswith(("MCC_", "XDG_"))
    }
    env |= {"HOME": str(home), "TMPDIR": str(home), "MCC_CONTENT_ROOT": str(store)}
    return subprocess.run(
        [MCC, *args],
        cwd=home,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def run(store: Path, *args: str) -> tuple[int, dict[str, Any]]:
    result = mcc(store, *args)
    document: dict[str, Any] = json.loads(result.stdout)
    assert_contract(document, result.returncode)
    return result.returncode, document


def create(store: Path, project_id: str, kind: str = "generated", *args: str) -> dict[str, Any]:
    exit_code, document = run(store, "project", "create", project_id, "--kind", kind, *args)
    assert exit_code == 0, document
    data: dict[str, Any] = document["data"]
    return data


def manifest(store: Path, project_id: str) -> Path:
    return store / "projects" / project_id / "project.yaml"


def snapshot(folder: Path) -> dict[str, str]:
    """Every path with the hash of its content."""
    return {
        path.relative_to(folder).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
        )
        for path in folder.rglob("*")
    }


def edit(path: Path, **changes: object) -> None:
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump(content | changes), encoding="utf-8")


def test_two_projects_get_their_folders_and_valid_manifests(store: Path) -> None:
    first = create(store, "viajes", "footage", "--name", "Viajes en moto", "--niche", "travel")
    create(store, "gravedad-opcional")

    assert first["changed"] is True
    identity = json.loads((store / "store.json").read_text(encoding="utf-8"))
    jsonschema.validate(identity, load("store.schema.json"))
    for project_id in ("viajes", "gravedad-opcional"):
        content = yaml.safe_load(manifest(store, project_id).read_text(encoding="utf-8"))
        jsonschema.validate(content, load("project.schema.json"))
        assert content["project_id"] == project_id
        assert content["status"] == "active"
        # A new project neither publishes nor spends.
        assert (content["accounts"], content["authorizations"], content["budgets"]) == ([], [], [])
    assert set(snapshot(store)) == {
        "store.json",
        "projects",
        "projects/viajes",
        "projects/viajes/project.yaml",
        "projects/gravedad-opcional",
        "projects/gravedad-opcional/project.yaml",
    }


def test_the_store_is_identified_once(store: Path) -> None:
    create(store, "uno")
    identity = (store / "store.json").read_bytes()

    create(store, "dos")

    assert (store / "store.json").read_bytes() == identity


def test_projects_are_listed_and_shown(store: Path) -> None:
    create(store, "viajes", "footage", "--name", "Viajes en moto")
    create(store, "astro")

    listed = run(store, "project", "list")[1]["data"]
    shown = run(store, "project", "show", "viajes")[1]["data"]

    assert [item["project_id"] for item in listed["items"]] == ["astro", "viajes"]
    assert listed["next_cursor"] is None
    assert shown["project"]["name"] == "Viajes en moto"
    assert shown["path"] == str(manifest(store.resolve(), "viajes").parent)


def test_an_empty_store_lists_nothing(store: Path) -> None:
    exit_code, document = run(store, "project", "list")

    assert exit_code == 0
    assert document["data"]["items"] == []
    assert snapshot(store) == {}


@pytest.mark.parametrize(
    ("kind", "location"), [("footage", "local_only"), ("generated", "any"), ("mixed", "any")]
)
def test_the_kind_decides_where_the_material_may_be(store: Path, kind: str, location: str) -> None:
    assert create(store, "uno", kind)["project"]["location"] == location


def test_repeating_an_order_changes_nothing(store: Path) -> None:
    run(store, *CREATE)
    before = snapshot(store)

    exit_code, document = run(store, *CREATE)

    assert exit_code == 0
    assert document["data"]["changed"] is False
    assert snapshot(store) == before


def test_later_changes_do_not_make_the_same_order_a_conflict(store: Path) -> None:
    run(store, *CREATE)
    edit(manifest(store, "viajes"), status="paused", excluded_topics=["politics"])

    exit_code, document = run(store, *CREATE)

    assert (exit_code, document["data"]["changed"]) == (0, False)
    assert document["data"]["project"]["status"] == "paused"


@pytest.mark.parametrize(
    ("option", "value", "field"),
    [
        ("--niche", "food", "niche"),
        ("--name", "Otro", "name"),
        ("--language", "en-US", "language"),
        ("--kind", "generated", "kind"),
    ],
)
def test_a_taken_identifier_is_a_conflict(store: Path, option: str, value: str, field: str) -> None:
    run(store, *CREATE)
    before = snapshot(store)

    exit_code, document = run(store, *CREATE, option, value)

    assert exit_code == 5
    assert document["error"]["code"] == "ALREADY_EXISTS"
    assert field in document["error"]["details"]["fields"]
    assert snapshot(store) == before


@pytest.mark.parametrize(
    "project_id", ["Mi Proyecto", "Viajes", "a_b", "a--b", "a-", "..", "a/b", "", "a" * 65]
)
def test_an_identifier_that_is_not_kebab_case(store: Path, project_id: str) -> None:
    exit_code, document = run(store, "project", "create", project_id, "--kind", "generated")

    assert exit_code == 3
    assert document["error"]["code"] == "INVALID_IDENTIFIER"
    assert "kebab-case" in document["error"]["message"] + document["error"]["hint"]
    assert snapshot(store) == {}


@pytest.mark.parametrize("command", ["show", "validate"])
def test_an_identifier_never_reaches_outside_the_projects(store: Path, command: str) -> None:
    exit_code, document = run(store, "project", command, "../..")

    assert (exit_code, document["error"]["code"]) == (3, "INVALID_IDENTIFIER")


@pytest.mark.parametrize("option", ["--name", "--niche", "--language"])
def test_a_blank_value_is_rejected_before_writing(store: Path, option: str) -> None:
    exit_code, document = run(store, *CREATE, option, "  ")

    assert exit_code == 3
    assert document["error"]["code"] == "MANIFEST_INVALID"
    assert document["error"]["details"]["field"] == option.removeprefix("--")
    assert snapshot(store) == {}


def test_an_unknown_kind_is_wrong_usage(store: Path) -> None:
    assert run(store, "project", "create", "uno", "--kind", "podcast")[0] == 2


def test_a_dry_run_shows_the_plan_and_writes_nothing(store: Path) -> None:
    exit_code, document = run(store, *CREATE, "--dry-run")

    assert exit_code == 0
    assert document["data"]["changed"] is False
    assert document["data"]["plan"]["creates"] == ["store.json", "projects/viajes/project.yaml"]
    assert document["data"]["project"]["location"] == "local_only"
    assert snapshot(store) == {}
    # Nor the host identifier in the state folder.
    assert list((store.parent / "home").rglob("host-id")) == []


def test_a_dry_run_reports_what_would_happen(store: Path) -> None:
    run(store, *CREATE)

    assert run(store, *CREATE, "--dry-run")[1]["data"]["plan"]["creates"] == []
    assert run(store, *CREATE, "--niche", "food", "--dry-run")[0] == 5


def test_an_invalid_field_is_named_and_left_as_it_is(store: Path) -> None:
    create(store, "viajes")
    create(store, "astro")
    edit(manifest(store, "viajes"), kind="podcast")
    before = snapshot(store)

    for args in (["validate"], ["validate", "viajes"], ["show", "viajes"], ["list"]):
        exit_code, document = run(store, "project", *args)

        assert exit_code == 3, args
        assert document["error"]["code"] == "MANIFEST_INVALID"
        assert document["error"]["details"]["path"] == str(manifest(store.resolve(), "viajes"))
        assert document["error"]["details"]["field"] == "kind"
    assert snapshot(store) == before


def test_the_list_still_holds_the_valid_projects(store: Path) -> None:
    create(store, "viajes")
    create(store, "astro")
    edit(manifest(store, "viajes"), status=3)

    data = run(store, "project", "list")[1]["data"]

    assert [item["project_id"] for item in data["items"]] == ["astro"]


def test_validate_reports_every_file(store: Path) -> None:
    create(store, "viajes")
    create(store, "astro")

    exit_code, document = run(store, "project", "validate")
    assert exit_code == 0
    assert document["data"]["problems"] == []
    assert len(document["data"]["items"]) == 3

    edit(manifest(store, "viajes"), name="")
    edit(manifest(store, "astro"), sync={"backend": "rclone", "remote": None, "include_raw": "no"})
    problems = run(store, "project", "validate")[1]["data"]["problems"]

    assert [problem["field"] for problem in problems] == ["sync.include_raw", "name"]


@pytest.mark.parametrize(
    ("content", "field"),
    [
        ("name: [\n", None),
        ("- a\n", None),
        ("", None),
        ("name: x\n", "schema_version"),
        ("schema_version: true\n", "schema_version"),
    ],
)
def test_a_file_that_is_not_a_manifest(store: Path, content: str, field: str | None) -> None:
    create(store, "uno")
    manifest(store, "uno").write_text(content, encoding="utf-8")

    exit_code, document = run(store, "project", "validate", "uno")

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert document["error"]["details"].get("field") == field
    assert manifest(store, "uno").read_text(encoding="utf-8") == content


def test_a_value_json_cannot_hold_is_invalid(store: Path) -> None:
    create(store, "uno")
    path = manifest(store, "uno")
    path.write_text(path.read_text(encoding="utf-8") + "mine: .nan\n", encoding="utf-8")

    assert run(store, "project", "show", "uno")[1]["error"]["code"] == "MANIFEST_INVALID"


def test_an_unquoted_date_is_read_as_text(store: Path) -> None:
    create(store, "uno")
    path = manifest(store, "uno")
    path.write_text(path.read_text(encoding="utf-8") + "since: 2026-12-24\n", encoding="utf-8")

    exit_code, document = run(store, "project", "show", "uno")

    assert exit_code == 0
    assert document["data"]["project"]["since"] == "2026-12-24"


def test_a_folder_named_differently_from_its_project(store: Path) -> None:
    create(store, "uno")
    edit(manifest(store, "uno"), project_id="dos")

    error = run(store, "project", "validate")[1]["error"]

    assert error["details"]["field"] == "project_id"


@pytest.mark.parametrize("relative", ["store.json", "projects/uno/project.yaml"])
def test_a_newer_schema_is_rejected(store: Path, relative: str) -> None:
    create(store, "uno")
    path = store / relative
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(content | {"schema_version": 2, "new": 1}), encoding="utf-8")
    before = snapshot(store)

    for args in (["validate"], ["create", "uno", "--kind", "generated"]):
        exit_code, document = run(store, "project", *args)

        assert (exit_code, document["error"]["code"]) == (3, "SCHEMA_TOO_NEW")
        assert document["error"]["details"]["path"] == str(store.resolve() / relative)
    assert snapshot(store) == before


def test_a_broken_store_manifest_stops_a_creation(store: Path) -> None:
    (store / "store.json").write_text("{}", encoding="utf-8")

    exit_code, document = run(store, *CREATE)

    assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID")
    assert set(snapshot(store)) == {"store.json"}


@pytest.mark.parametrize("command", [["show", "nada"], ["validate", "nada"]])
def test_a_project_that_does_not_exist(store: Path, command: list[str]) -> None:
    exit_code, document = run(store, "project", *command)

    assert (exit_code, document["error"]["code"]) == (4, "PROJECT_NOT_FOUND")


def test_an_abandoned_temporary_file_is_not_a_project(store: Path) -> None:
    folder = store / "projects" / "uno"
    folder.mkdir(parents=True)
    (folder / ".project.yaml.dead.tmp").write_text("half", encoding="utf-8")

    assert run(store, "project", "list")[1]["data"]["items"] == []
    assert create(store, "uno")["changed"] is True


def test_a_project_folder_linked_to_another_is_never_written(store: Path) -> None:
    create(store, "uno")
    (store / "projects" / "dos").symlink_to(store / "projects" / "uno")
    before = snapshot(store / "projects" / "uno")

    exit_code, document = run(store, "project", "create", "dos", "--kind", "generated")

    assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT")
    assert snapshot(store / "projects" / "uno") == before


def test_a_projects_folder_that_cannot_be_written(store: Path) -> None:
    (store / "projects").write_text("x", encoding="utf-8")

    exit_code, document = run(store, *CREATE)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE")


@pytest.mark.parametrize(
    "args",
    [
        ["create", "dos", "--kind", "generated"],
        ["list"],
        ["show", "uno"],
        ["validate"],
    ],
)
def test_every_order_answers_with_the_envelope_and_text(store: Path, args: list[str]) -> None:
    create(store, "uno")

    exit_code, document = run(store, "project", *args)
    human = mcc(store, "project", *args, "--human")

    assert exit_code == 0
    assert document["command"] == f"project {args[0]}"
    assert human.returncode == 0
    assert "uno" in human.stdout or "dos" in human.stdout


@pytest.mark.parametrize(
    "args",
    [
        ["create", "uno", "--kind", "generated"],
        ["create", "uno", "--kind", "generated", "--dry-run"],
        ["list"],
        ["show", "uno"],
        ["validate"],
    ],
)
def test_no_order_skips_the_guard(tmp_path: Path, args: list[str]) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)

    exit_code, document = run(repo, "project", *args)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_IN_GIT")
    assert set(snapshot(repo)) == {".git"}


def test_a_linked_store_is_used_through_its_resolved_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "store"
    link.symlink_to(real)

    create(link, "uno")
    shown = run(link, "project", "show", "uno")[1]["data"]

    assert manifest(real, "uno").is_file()
    assert (real / "store.json").is_file()
    assert shown["path"] == str(manifest(real.resolve(), "uno").parent)


@pytest.mark.parametrize("name", ["a\x85b", "a\u2028b", "a\u2029b", "a\r\nb\tc"])
def test_an_awkward_name_is_kept_exactly(store: Path, name: str) -> None:
    order = ("project", "create", "uno", "--kind", "mixed", "--name", name)
    assert run(store, *order)[1]["data"]["changed"] is True

    exit_code, document = run(store, *order)

    assert (exit_code, document["data"]["changed"]) == (0, False)
    assert document["data"]["project"]["name"] == name


@pytest.mark.parametrize("extra", [[], ["--dry-run"]])
@pytest.mark.parametrize("blocker", ["projects", "projects/viajes"])
def test_a_refused_creation_writes_nothing(store: Path, blocker: str, extra: list[str]) -> None:
    (store / blocker).parent.mkdir(exist_ok=True)
    (store / blocker).write_text("x", encoding="utf-8")
    before = snapshot(store)

    exit_code, document = run(store, *CREATE, *extra)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE")
    assert snapshot(store) == before


@pytest.mark.parametrize("extra", [[], ["--dry-run"]])
def test_a_projects_folder_without_write_permission(store: Path, extra: list[str]) -> None:
    (store / "projects").mkdir(mode=0o555)

    exit_code, document = run(store, *CREATE, *extra)

    assert (exit_code, document["error"]["code"]) == (3, "CONTENT_ROOT_NOT_WRITABLE")
    assert set(snapshot(store)) == {"projects"}


def make_fifo(path: Path) -> None:
    path.unlink()
    os.mkfifo(path)


def make_folder(path: Path) -> None:
    path.unlink()
    path.mkdir()


def append(path: Path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def make_huge(path: Path) -> None:
    append(path, "# " + "x" * 1_048_576 + "\n")


def make_many_aliases(path: Path) -> None:
    append(path, f"base: &base x\ncopies: [{', '.join(['*base'] * 11)}]\n")


def make_alias_bomb(path: Path) -> None:
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x]"]
    lines += [f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]" for i in range(1, 9)]
    append(path, "\n".join(lines) + "\n")


def make_bad_tag(path: Path) -> None:
    append(path, "a: !!bool nope\n")


def make_bad_timestamp(path: Path) -> None:
    append(path, "a: !!timestamp nope\n")


@pytest.mark.parametrize(
    "spoil",
    [
        make_fifo,
        make_folder,
        make_huge,
        make_many_aliases,
        make_alias_bomb,
        make_bad_tag,
        make_bad_timestamp,
    ],
)
def test_a_hostile_manifest_is_reported_and_the_rest_listed(
    store: Path, spoil: Callable[[Path], None]
) -> None:
    create(store, "uno")
    create(store, "dos")
    spoil(manifest(store, "uno"))

    for command in ("list", "validate"):
        exit_code, document = run(store, "project", command)

        assert (exit_code, document["error"]["code"]) == (3, "MANIFEST_INVALID"), command
        assert document["error"]["details"]["path"] == str(manifest(store.resolve(), "uno"))
        items = document["data"]["items"]
        assert "dos" in json.dumps(items)


def test_a_few_aliases_are_accepted(store: Path) -> None:
    create(store, "uno")
    append(manifest(store, "uno"), "base: &base [a]\ncopy: *base\n")

    exit_code, document = run(store, "project", "show", "uno")

    assert (exit_code, document["data"]["project"]["copy"]) == (0, ["a"])


@pytest.mark.parametrize(
    ("changes", "code"),
    [({"schema_version": 9}, "SCHEMA_TOO_NEW"), ({"revision": 0}, "MANIFEST_INVALID")],
)
def test_every_order_rejects_the_same_store(
    store: Path, changes: dict[str, int], code: str
) -> None:
    create(store, "uno")
    path = store / "store.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(content | changes), encoding="utf-8")

    for args in (["list"], ["show", "uno"], ["validate"], ["create", "dos", "--kind", "mixed"]):
        exit_code, document = run(store, "project", *args)

        assert (exit_code, document["error"]["code"]) == (3, code), args
        assert document["error"]["details"]["path"] == str(store.resolve() / "store.json")


def test_a_linked_projects_folder_is_rejected_by_every_order(store: Path) -> None:
    create(store, "uno")
    outside = store.parent / "outside"
    (store / "projects").rename(outside)
    (store / "projects").symlink_to(outside)
    before = snapshot(outside)

    for args in (["list"], ["show", "uno"], ["validate"], ["create", "dos", "--kind", "mixed"]):
        exit_code, document = run(store, "project", *args)

        assert (exit_code, document["error"]["code"]) == (3, "PATH_OUTSIDE_PROJECT"), args
    assert snapshot(outside) == before
