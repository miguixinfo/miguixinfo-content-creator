"""E01-REQ-11: one version for the monorepo, proposed and tagged by release-please."""

import json
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
NAME = "miguixinfo-content-creator"


def load_json(name: str) -> Any:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def load_yaml(name: str) -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load((ROOT / ".github" / name).read_text(encoding="utf-8"))
    return loaded


def project() -> dict[str, Any]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return dict(data["project"])


def test_the_manifest_the_package_and_the_lock_have_the_same_version() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    [locked] = [package for package in lock["package"] if package["name"] == NAME]

    assert project()["name"] == NAME
    assert load_json(".release-please-manifest.json") == {".": project()["version"]}
    assert locked["version"] == project()["version"]


def test_the_release_updates_the_package_and_the_lock() -> None:
    config = load_json("release-please-config.json")
    package = config["packages"]["."]

    assert list(config["packages"]) == ["."]
    # The python type rewrites `project.version` in pyproject.toml, but not uv.lock.
    assert package["release-type"] == "python"
    assert package["package-name"] == NAME
    assert package["changelog-path"] == "CHANGELOG.md"
    # `.value` is how the TOML parser of release-please exposes a string.
    assert package["extra-files"] == [
        {
            "type": "toml",
            "path": "uv.lock",
            "jsonpath": f"$.package[?(@.name.value=='{NAME}')].version",
        }
    ]
    assert config["include-v-in-tag"] is True
    assert config["include-component-in-tag"] is False


def test_the_release_workflow_runs_on_main_with_the_permissions_it_needs() -> None:
    workflow = load_yaml("workflows/release.yml")
    [job] = workflow["jobs"].values()
    [step] = job["steps"]

    # YAML 1.1 reads the key `on` as True.
    assert workflow[True] == {"push": {"branches": ["main"]}}
    assert workflow["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert step["uses"] == "googleapis/release-please-action@v5"
    assert step["with"] == {
        "config-file": "release-please-config.json",
        "manifest-file": ".release-please-manifest.json",
    }


def test_only_the_release_workflow_can_write() -> None:
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        if path.name != "release.yml":
            assert "write" not in path.read_text(encoding="utf-8"), path.name


def test_dependency_updates_have_conventional_titles() -> None:
    updates = load_yaml("dependabot.yml")["updates"]

    assert {update["package-ecosystem"] for update in updates} == {"github-actions", "uv"}
    for update in updates:
        assert update["commit-message"] == {"prefix": "chore", "include": "scope"}
