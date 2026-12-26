"""E01-REQ-04.15 to 04.22: `mcc skills lint` over skill trees built in a temporary folder."""

import json
import os
import subprocess
import sysconfig
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from tests.support.contracts import assert_contract

ROOT = Path(__file__).resolve().parents[2]
MCC = str(Path(sysconfig.get_path("scripts")) / "mcc")
VALID = "name: mcc-demo\ndescription: Enseña a usar la CLI.\n"


def add_skill(
    root: Path,
    name: str = "mcc-demo",
    header: str | None = None,
    body: str = "Texto.\n",
    link: bool = True,
) -> Path:
    folder = root / ".agents" / "skills" / name
    folder.mkdir(parents=True)
    if header is None:
        header = f"name: {name}\ndescription: Enseña a usar la CLI.\n"
    (folder / "SKILL.md").write_text(f"---\n{header}---\n{body}", encoding="utf-8")
    if link:
        links = root / ".claude" / "skills"
        links.mkdir(parents=True, exist_ok=True)
        (links / name).symlink_to(Path("../../.agents/skills") / name)
    return folder


@pytest.fixture
def lint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Any:
    def run() -> tuple[int, dict[str, Any]]:
        monkeypatch.chdir(tmp_path)
        code = execute(create_app(), ["skills", "lint"])
        document: dict[str, Any] = json.loads(capsys.readouterr().out)
        assert_contract(document, code)
        assert document["command"] == "skills lint"
        return code, document

    return run


def problems(document: dict[str, Any]) -> list[tuple[str, str]]:
    return [(p["skill"], p["field"]) for p in document["error"]["details"]["problems"]]


def assert_fails(result: tuple[int, dict[str, Any]], field: str, skill: str = "mcc-demo") -> str:
    code, document = result
    assert code == 3
    assert document["error"]["code"] == "SKILL_INVALID"
    assert problems(document) == [(skill, field)]
    assert skill in document["error"]["message"]
    assert field in document["error"]["message"]
    base = ".claude" if field == "link" else ".agents"
    assert document["error"]["details"]["path"].startswith(f"{base}/skills/{skill}")
    [problem] = document["error"]["details"]["problems"]
    return str(problem["message"])


def test_a_correct_skill_passes_and_is_listed(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path)

    code, document = lint()

    assert code == 0
    assert document["data"] == {"skills": ["mcc-demo"], "problems": []}


def test_without_skills_the_list_is_empty(lint: Any) -> None:
    code, document = lint()

    assert code == 0
    assert document["data"] == {"skills": [], "problems": []}


def test_every_standard_field_is_accepted(tmp_path: Path, lint: Any) -> None:
    header = (
        VALID + "license: MIT\ncompatibility: Requiere uv\n"
        'metadata:\n  version: "1.0"\nallowed-tools: Read Bash(mcc:*)\n'
    )
    add_skill(tmp_path, header=header)

    assert lint()[0] == 0


@pytest.mark.parametrize(
    "name",
    ["mcc-otra", "mcc-Demo", "mcc--demo", "mcc-demo-", "mcc-de_mo", "mcc-démo"],
)
def test_a_bad_name_is_rejected(tmp_path: Path, lint: Any, name: str) -> None:
    folder = "mcc-demo" if name == "mcc-otra" else name
    add_skill(tmp_path, folder, header=f"name: {name}\ndescription: d\n")

    assert_fails(lint(), "name", folder)


def test_a_missing_name_is_rejected(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path, header="description: d\n")

    assert_fails(lint(), "name")


@pytest.mark.parametrize(("length", "code"), [(64, 0), (65, 3)])
def test_name_length_limit(tmp_path: Path, lint: Any, length: int, code: int) -> None:
    add_skill(tmp_path, "mcc-" + "a" * (length - 4))

    assert lint()[0] == code


@pytest.mark.parametrize(
    "description", ["", "description:\n", 'description: "  "\n', "description: 7\n"]
)
def test_a_missing_description_is_rejected(tmp_path: Path, lint: Any, description: str) -> None:
    add_skill(tmp_path, header=f"name: mcc-demo\n{description}")

    assert_fails(lint(), "description")


@pytest.mark.parametrize(("length", "code"), [(1024, 0), (1025, 3)])
def test_description_length_limit(tmp_path: Path, lint: Any, length: int, code: int) -> None:
    add_skill(tmp_path, header=f"name: mcc-demo\ndescription: {'d' * length}\n")

    assert lint()[0] == code


def test_a_field_outside_the_standard_is_named(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path, header=VALID + "model: opus\n")

    assert_fails(lint(), "model")


@pytest.mark.parametrize(
    ("line", "field"),
    [
        ("license: [a]\n", "license"),
        (f"compatibility: {'c' * 501}\n", "compatibility"),
        ('compatibility: ""\n', "compatibility"),
        ("metadata: texto\n", "metadata"),
        ("metadata:\n  version: 1\n", "metadata"),
        ("allowed-tools: [Read]\n", "allowed-tools"),
    ],
)
def test_optional_fields_follow_the_standard(
    tmp_path: Path, lint: Any, line: str, field: str
) -> None:
    add_skill(tmp_path, header=VALID + line)

    assert_fails(lint(), field)


@pytest.mark.parametrize(
    "content",
    [
        b"Sin cabecera\n",
        b"---\nname: mcc-demo\n",
        b"---\n: [\n---\n",
        b"---\n- a\n---\n",
        b"---\nname: 2026-13-45\n---\n",
        b"\xff\xfe",
    ],
)
def test_an_unreadable_header_is_rejected(tmp_path: Path, lint: Any, content: bytes) -> None:
    (add_skill(tmp_path) / "SKILL.md").write_bytes(content)

    assert_fails(lint(), "frontmatter")


def test_a_folder_without_skill_file_is_rejected(tmp_path: Path, lint: Any) -> None:
    (add_skill(tmp_path) / "SKILL.md").unlink()

    assert_fails(lint(), "SKILL.md")


@pytest.mark.parametrize(("lines", "code"), [(499, 0), (500, 3)])
def test_line_limit(tmp_path: Path, lint: Any, lines: int, code: int) -> None:
    add_skill(tmp_path, body="x\n" * (lines - 4))

    result = lint()

    assert result[0] == code
    if code:
        assert_fails(result, "lines")


ORDER = "ln -s ../../.agents/skills/mcc-demo .claude/skills/mcc-demo"


def test_a_missing_link_says_how_to_create_it(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path, link=False)

    assert ORDER in assert_fails(lint(), "link")


@pytest.mark.parametrize("wrong", ["other folder", "absolute", "real folder"])
def test_a_wrong_link_says_how_to_create_it(tmp_path: Path, lint: Any, wrong: str) -> None:
    folder = add_skill(tmp_path, link=False)
    link = tmp_path / ".claude" / "skills" / "mcc-demo"
    link.parent.mkdir(parents=True)
    if wrong == "real folder":
        link.mkdir()
    else:
        link.symlink_to(folder if wrong == "absolute" else Path("../../.agents/skills"))

    assert ORDER in assert_fails(lint(), "link")


@pytest.mark.parametrize(
    ("body", "cited"),
    [
        ("Lee `references/no.md`.\n", "references/no.md"),
        ("Ejecuta scripts/no.py.\n", "scripts/no.py"),
        ("Mira [la guía](guia.md#uso).\n", "guia.md"),
        ("Usa `mcc inventada`.\n", "mcc inventada"),
        ("Usa `uv run mcc skills borrar --all`.\n", "mcc skills borrar"),
        ("```bash\nmcc --human inventada\n```\n", "mcc inventada"),
    ],
)
def test_a_broken_citation_is_named(tmp_path: Path, lint: Any, body: str, cited: str) -> None:
    add_skill(tmp_path, body=body)

    assert f"«{cited}»" in assert_fails(lint(), "reference")


def test_citations_that_exist_pass(tmp_path: Path, lint: Any) -> None:
    body = (
        "Lee [la guía](references/guia.md#uso) y `scripts/repo.py`, la [web](https://a.b/scripts/x)\n"
        "o [aquí](#uso). La CLI mcc tiene órdenes; `mcc-demo` es esta skill.\n"
        "`mcc --version`, `mcc <orden>`, `mcc schema`, `uv run mcc skills lint`.\n"
        "```\nmcc doctor --profile core\nmcc schema export --dir x\n```\n"
    )
    folder = add_skill(tmp_path, body=body)
    (folder / "references").mkdir()
    (folder / "references" / "guia.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "repo.py").touch()

    assert lint()[0] == 0


def test_every_failure_is_reported_at_once(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path, "mcc-b", header="name: mcc-b\n", link=False)
    add_skill(tmp_path, "mcc-a", header="name: mcc-a\n")
    add_skill(tmp_path, "mcc-c")

    code, document = lint()

    assert code == 3
    assert problems(document) == [
        ("mcc-a", "description"),
        ("mcc-b", "description"),
        ("mcc-b", "link"),
    ]
    assert document["data"]["skills"] == ["mcc-a", "mcc-b", "mcc-c"]


def test_skills_of_others_are_ignored(tmp_path: Path, lint: Any) -> None:
    add_skill(tmp_path, "bmad-ajena", header="name: Otra\nown-field: x\n", link=False)
    # Its rules are still not ours; since E09-REQ-10 it only has to be pinned.
    entry = {"source": "a/b", "commit": "0" * 40, "computedHash": "c"}
    lock = {"skills": {"bmad-ajena": entry}}
    (tmp_path / "skills-lock.json").write_text(json.dumps(lock), encoding="utf-8")

    code, document = lint()

    assert code == 0
    assert document["data"]["skills"] == []


def command(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [MCC, *args],
        cwd=cwd,
        env=os.environ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_the_repository_passes_from_any_of_its_folders() -> None:
    result = command(ROOT / "docs", "skills", "lint")
    document = json.loads(result.stdout)

    assert result.returncode == 0, result.stdout
    assert all(name.startswith("mcc-") for name in document["data"]["skills"])


def test_human_output_lists_each_failure(tmp_path: Path) -> None:
    add_skill(tmp_path, link=False)

    result = command(tmp_path, "--human", "skills", "lint")

    assert result.returncode == 3
    assert "mcc-demo (link): " in result.stdout
    assert ORDER in result.stdout


@pytest.mark.parametrize(("link", "status"), [(True, "ok"), (False, "warning")])
def test_doctor_checks_the_skill_links(tmp_path: Path, link: bool, status: str) -> None:
    add_skill(tmp_path, link=link)

    document = json.loads(command(tmp_path, "doctor").stdout)

    [check] = [c for c in document["data"]["checks"] if c["name"] == "skill-links"]
    assert check["status"] == status
    assert check["required"] is False
    assert ("mcc-demo" in check["detail"]) is not link


def agents_entry(root: Path, kind: str) -> None:
    folder = root / ".agents" / "skills"
    folder.mkdir(parents=True)
    entry = folder / "mcc-demo"
    if kind == "file":
        entry.write_text("x\n", encoding="utf-8")
    elif kind == "dangling":
        entry.symlink_to("no-existe")
    else:
        outside = add_skill(root / "fuera", link=False)
        entry.symlink_to(outside)


@pytest.mark.parametrize("kind", ["file", "dangling", "outside"])
def test_an_entry_that_is_not_a_real_folder_is_rejected(
    tmp_path: Path, lint: Any, kind: str
) -> None:
    agents_entry(tmp_path, kind)

    assert "carpeta" in assert_fails(lint(), "entry")


@pytest.mark.parametrize("kind", ["folder", "dangling"])
def test_a_claude_entry_without_its_skill_is_rejected(tmp_path: Path, lint: Any, kind: str) -> None:
    link = tmp_path / ".claude" / "skills" / "mcc-demo"
    link.parent.mkdir(parents=True)
    if kind == "folder":
        link.mkdir()
    else:
        link.symlink_to(Path("../../.agents/skills/mcc-demo"))

    assert ".agents/skills/mcc-demo" in assert_fails(lint(), "link")


@pytest.mark.parametrize(
    ("body", "cited"),
    [
        ("- ```bash\n  mcc inventada\n  ```\n", "mcc inventada"),
        ("1. ~~~\n   mcc inventada\n   ~~~\n", "mcc inventada"),
        ("````md\n```\nmcc inventada\n```\n````\n", "mcc inventada"),
        ("```bash\nmcc inventada\n", "mcc inventada"),
        ("Usa `mcc skills borra_todo`.\n", "mcc skills borra_todo"),
        ("Usa `mcc Inventada`.\n", "mcc Inventada"),
        (
            "`python .agents/skills/mcc-demo/scripts/no.py`\n",
            ".agents/skills/mcc-demo/scripts/no.py",
        ),
        ("Ejecuta ./.claude/skills/mcc-demo/no.sh\n", ".claude/skills/mcc-demo/no.sh"),
        ("Lee assets/no.png.\n", "assets/no.png"),
        ("Genera el vídeo a partir de `assets/no.png`.\n", "assets/no.png"),
        ("Crea una copia de assets/no.png.\n", "assets/no.png"),
        ("Guarda el resultado. Lee assets/no.png.\n", "assets/no.png"),
        ("Genera scripts/no.py.\n", "scripts/no.py"),
        ("> Abre assets/no.png.\n", "assets/no.png"),
    ],
)
def test_a_hidden_broken_citation_is_named(
    tmp_path: Path, lint: Any, body: str, cited: str
) -> None:
    add_skill(tmp_path, body=body)

    assert f"«{cited}»" in assert_fails(lint(), "reference")


def test_a_link_out_of_the_repository_is_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (tmp_path / "secreto.txt").touch()
    add_skill(repo, body="[x](../../../../secreto.txt)\n")

    result = command(repo, "skills", "lint")

    assert result.returncode == 3, result.stdout
    assert "«../../../../secreto.txt»" in result.stdout


@pytest.mark.parametrize(
    "body",
    [
        "El script genera `assets/salida.png`.\n",
        "Escribe la salida en assets/salida.png.\n",
        "`ffmpeg -i x -o assets/salida.png`\n",
        "Las carpetas scripts/assets y references/scripts son opcionales.\n",
        "`mcc skills <orden>`, `mcc [opciones]`, `mcc ...`, `mcc $ORDEN`, `mcc skills…`\n",
        "`mcc skills lint|tee x`, `mcc skills && ls`, `mcc doctor; echo`.\n",
        "- ```bash\n  mcc doctor\n  ```\n",
    ],
)
def test_outputs_prose_and_placeholders_pass(tmp_path: Path, lint: Any, body: str) -> None:
    add_skill(tmp_path, body=body)

    code, document = lint()

    assert code == 0, document


@pytest.mark.parametrize(
    "header",
    [
        VALID + "metadata: " + "[" * 5000 + "]" * 5000 + "\n",
        VALID + "license: !!python/object/apply:os.getcwd []\n",
        VALID + "description: otra\n",
    ],
    ids=["deeply nested", "python tag", "duplicate key"],
)
def test_a_hostile_header_is_rejected(tmp_path: Path, lint: Any, header: str) -> None:
    add_skill(tmp_path, header=header)

    assert_fails(lint(), "frontmatter")
