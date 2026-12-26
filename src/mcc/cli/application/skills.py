"""Check the skills (E01-REQ-04.15 to 04.22, E09-REQ-10) and their links for `mcc doctor`."""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from typing import Protocol

from mcc.cli.domain.skills import (
    MAX_LINES,
    Installed,
    Skill,
    Stray,
    cited_files,
    header_problems,
    link_order,
    pin_problems,
    unknown_orders,
)
from mcc.shared.api import (
    SKILL_INVALID,
    CommandError,
    CommandResult,
    InstallHint,
    Probe,
    printable,
    shown,
)


class SkillRepository(Protocol):
    def skills(self) -> Sequence[Skill]:
        """The own skills, sorted by name."""
        ...

    def strays(self) -> Sequence[Stray]:
        """The `mcc-*` entries that no skill accounts for."""
        ...

    def installed(self) -> Installed:
        """The skills of others and the list that pins them."""
        ...

    def has_file(self, skill: str, target: str, repository: bool) -> bool:
        """`target` exists, inside the repository, seen from the skill folder or its root."""
        ...


@dataclass(frozen=True)
class Problem:
    skill: str
    field: str
    message: str
    path: str


def lint_skills(
    repository: SkillRepository, commands: Collection[tuple[str, ...]]
) -> CommandResult:
    skills = repository.skills()
    problems = [problem for skill in skills for problem in _problems(skill, repository, commands)]
    problems += [_stray_problem(stray) for stray in repository.strays()]
    # A name read from disk or from the list is not repeated if it has the shape of a key.
    problems += [
        Problem(_said(skill), field, _said(message), _said(path))
        for skill, field, path, message in pin_problems(repository.installed())
    ]
    problems.sort(key=lambda problem: problem.skill)
    data = {
        "skills": [skill.name for skill in skills],
        "problems": [asdict(problem) for problem in problems],
    }
    text = _text(len(skills), problems)
    if problems:
        named = ", ".join(f"{problem.skill} ({problem.field})" for problem in problems)
        raise CommandError(
            SKILL_INVALID,
            f"Hay skills no válidas: {named}.",
            "Corrige cada fallo y repite `mcc skills lint`.",
            details={"path": problems[0].path, "problems": data["problems"]},
            data=data,
            text=text,
        )
    return CommandResult(data=data, text=text)


def _said(text: str) -> str:
    """Names are shown: only a known shape of credential hides them, or none could be fixed."""
    return printable(shown(text))


def _stray_problem(stray: Stray) -> Problem:
    if stray.field == "entry":
        message = f"`{stray.path}` debe ser una carpeta real, no un archivo ni un enlace."
    else:
        message = (
            f"`{stray.path}` no tiene su carpeta `.agents/skills/{stray.name}`. "
            "Créala o borra esta entrada."
        )
    return Problem(stray.name, stray.field, message, stray.path)


def _problems(
    skill: Skill, repository: SkillRepository, commands: Collection[tuple[str, ...]]
) -> Iterator[Problem]:
    folder = f".agents/skills/{skill.name}"
    file = f"{folder}/SKILL.md"

    def problem(name: str, message: str, path: str = file) -> Problem:
        return Problem(skill.name, name, message, path)

    if skill.lines is None:
        yield problem("SKILL.md", "Falta el archivo SKILL.md.", folder)
    elif skill.header_error:
        yield problem("frontmatter", skill.header_error)
    for name, message in header_problems(skill):
        yield problem(name, message)
    if skill.lines is not None and skill.lines >= MAX_LINES:
        yield problem(
            "lines",
            f"SKILL.md tiene {skill.lines} líneas y debe tener menos de {MAX_LINES}.",
        )
    if not skill.linked:
        link = f".claude/skills/{skill.name}"
        yield problem(
            "link",
            f"Falta el enlace o apunta a otro sitio. Borra `{link}` si existe y ejecuta "
            f"`{link_order(skill.name)}`.",
            link,
        )
    for citation in cited_files(skill.body):
        if not repository.has_file(skill.name, citation.target, citation.repository):
            yield problem("reference", f"Cita un archivo que no existe: «{citation.target}».")
    for order in unknown_orders(skill.body, commands):
        yield problem("reference", f"Cita una orden que no existe: «{order}».")


def _text(count: int, problems: Sequence[Problem]) -> str:
    lines = [f"Skills propias revisadas: {count}."]
    lines += [f"  {p.skill} ({p.field}): {p.message}" for p in problems]
    return "\n".join(lines)


@dataclass(frozen=True)
class SkillLinksCheck:
    """Every own skill is visible to Claude Code."""

    repository: SkillRepository
    name: str = "skill-links"
    profile: str = "core"
    # The guarantee is `mcc skills lint` in CI.
    required: bool = False
    install: InstallHint = field(
        default_factory=lambda: InstallHint("uv run mcc skills lint", "uv run mcc skills lint")
    )

    def probe(self) -> Probe:
        skills = self.repository.skills()
        missing = [skill.name for skill in skills if not skill.linked]
        if missing:
            return Probe(False, f"sin enlace en .claude/skills: {', '.join(missing)}")
        return Probe(True, f"skills propias enlazadas: {len(skills)}")
